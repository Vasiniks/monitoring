"""The dashboard: the all-time number with the ring and its legend, the activity squares, the
model charts, and live, quotas and the devices in the side column; and its details, an overlay.

Every section is drawn by its own module into the rectangle ``layout.dashboard_layout`` gives
it. Rows no section takes stay open, and the water shows there.

With other devices linked the dashboard is device first: the title rule names the scope
(``all time · all 3 devices``), a strip under the number splits it by device, the day the
calendar has selected says how it splits, the live sessions stand under their device, the quota
bars tell this machine's part from the rest, and the devices have their ring. With this device
alone none of that is there: no strip, no groups, one tone; the water keeps the strip's rows.

It arrives in a set order (``Motion``): the rules draw themselves, the number counts up and
the strip fills in step with it, the ring sweeps round, the calendar floods, the model rows
rise, and the side column's rows fade in and grow. Still, everything is at its end.

Ported from mockups/v4/r6-fish/index.html: drawHero (lines 832-839), drawPie's claims and what
it writes in the hole (966-991), series and STEPS (530-539), drawSide and drawDashboard
(1196-1209); and from mockups/v4/r7-motion/index.html: drawHero and drawStrip (1054-1082),
drawPie's timing (1235-1260), drawSide (1526-1529) and drillOverlay (1541-1591).
"""

from __future__ import annotations

from datetime import datetime

from rich.cells import cell_len

from ...query import RANGE_SECONDS, fmt_approx, fmt_cost, fmt_metric, fmt_tokens, short_project
from ..calendar import draw_calendar
from ..cells import Buffer, rule, truncate
from ..hero import draw_device_strip, draw_odometer, hero_size, hero_text
from ..layout import Rect, dashboard_layout, main_span
from ..model import ViewModel, quota_names
from ..modelchart import draw_model_charts, short_model
from ..motion import REST, Motion, unfold
from ..palette import HARNESS, C, harness_color, mix
from ..ring import LEGEND_ROWS, R1, Item, draw_legend, draw_ring, pct_str
from ..side import device_tones, draw_device_panel, draw_live, draw_quotas
from ..state import UiState

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# With one harness picked, its models are steps of that one hue, toward fg0 or bg0; position tells
# them apart first, the step is a second cue.
_STEPS = (None, ("fg0", 0.36), ("bg0", 0.36), ("bg0", 0.6), ("fg0", 0.62))
# The side column in the mockup: live on its first row, quotas 16 rows down, the devices 34 rows down.
_QUOTAS_AT, _SYNC_AT = 16, 34
_SIDE_GAP = 2           # empty rows between two sections of the side column when the mockup's places are taken
STRIP_W = 74            # the device strip under the number: as wide as the widest number, 48.71B
CHIP_SECONDS = 3.0      # how long a device shows what a pull just brought, in place of its total
DETAILS_W, DETAILS_DIM = 124, 0.66      # the details: the box's width, and how far it sinks what is under it
_DETAILS_TABLE = 74     # where the table by device starts in the box; narrower than this plus a table, it is left out
_RANGE_WORDS = {"24h": "last 24 hours", "7d": "last 7 days", "30d": "last 30 days", "90d": "last 90 days",
                "all": "all time"}


def _amount(v) -> float:
    try:
        v = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 and v != float("inf") else 0.0


def ring_slices(items: list[tuple[str, float]]) -> list[Item]:
    """The ring's slices from ``(harness, amount)``: ``(name, amount, colour)``, at most five.

    A slice keeps its place whatever its size: the five harnesses of the palette in its
    order, then any other by size, in text colour. The legend has five rows, so with more
    than five the four largest stay and the rest become one last slice, ``other``.
    """
    amounts: dict[str, float] = {}
    for name, value in items:
        if _amount(value):
            amounts[str(name)] = amounts.get(str(name), 0.0) + _amount(value)
    order = [h for h in HARNESS if h in amounts] + sorted((h for h in amounts if h not in HARNESS),
                                                         key=lambda h: (-amounts[h], h))
    rest = 0.0
    if len(order) > LEGEND_ROWS:
        keep = set(sorted(order, key=lambda h: (-amounts[h], order.index(h)))[:LEGEND_ROWS - 1])
        rest = sum(amounts[h] for h in order if h not in keep)
        order = [h for h in order if h in keep]
    out: list[Item] = [(h, amounts[h], harness_color(h)) for h in order]
    if rest:
        out.append(("other", rest, C["fg1"]))
    return out


def model_steps(rows: list[dict], harness: str) -> list[dict]:
    """The chart rows with a stepped hue each, for when one harness is picked and all rows share its colour."""
    hue = harness_color(harness)
    out = []
    for i, row in enumerate(rows):
        step = _STEPS[i % len(_STEPS)]
        out.append({**row, "color": mix(hue, C[step[0]], step[1]) if step else hue})
    return out


def _since(ts: float | None) -> str:
    if not ts:
        return "no usage yet"
    d = datetime.fromtimestamp(ts)
    return f"since {d.day} {_MONTHS[d.month - 1]} {d.year}"


def _device_name(vm: ViewModel, ident: str) -> str:
    return next((str(d.get("name") or ident) for d in vm.devices if d.get("id") == ident), ident or "this device")


def linked(vm: ViewModel) -> bool:
    """Other devices are linked: there is something to tell this machine from."""
    return len(vm.devices) > 1


def scope_tones(vm: ViewModel, st: UiState) -> list[str]:
    """A tone per device, in their order; with one device in scope the others are dark."""
    lit = next((i for i, d in enumerate(vm.devices) if d.get("id") == st.device), None) if st.device != "all" else None
    return device_tones(len(vm.devices), lit)


def pull_chips(vm: ViewModel) -> tuple[dict[str, str], set[str]]:
    """What the pulls of the last ``CHIP_SECONDS`` brought, by device id (``+340K``), and the ids
    of every device one of them landed from."""
    chips, fresh = {}, set()
    for ev in vm.pull_log:
        if 0 <= vm.now - ev.at < CHIP_SECONDS:
            fresh.add(ev.device_id)
            if ev.token_delta > 0:
                chips[ev.device_id] = "+" + fmt_tokens(ev.token_delta)
    return chips, fresh


def account_colours(accounts: list[dict]) -> dict[str, str]:
    """A colour per account, by its key: its harness's, and for the second and third account of a
    harness that hue stepped, as the models of one harness are."""
    out, seen = {}, {}
    for a in accounts:
        h = str(a.get("harness") or "")
        i = seen[h] = seen.get(h, -1) + 1
        step = _STEPS[i % len(_STEPS)]
        hue = harness_color(h)
        out[a["key"]] = mix(hue, C[step[0]], step[1]) if step else hue
    return out


def live_names(vm: ViewModel) -> dict[str, str]:
    """What a live session calls its account, by the account's key: its short name, for the
    accounts of a harness that has several. An only account says no more than its harness."""
    names = quota_names(vm.accounts)
    count: dict[str, int] = {}
    for a in vm.accounts:
        count[a.get("harness")] = count.get(a.get("harness"), 0) + 1
    return {a["key"]: names[a["key"]] for a in vm.accounts if count[a.get("harness")] > 1}


def quota_rows(vm: ViewModel, device: str = "") -> list[dict]:
    """The quota windows for the device-first section, split for ``device``: the id of the device
    in scope, ``""`` for this machine.

    Each has its account's ``short`` name and ``colour``, and ``on``: true for an account the
    device used in the range, false for one it did not while another device did, and ``None``
    for one that no linked device used in the range, which is on no device. ``here_frac`` is the
    device's part of the window, as the accounts tab reads it (``tabs.account_windows``): this
    machine's as the view model has it, another device's from the window's shares ``by_device``
    (none of it where the device is not among them), and only where this machine's is known
    too. 0.0 is a window none of which came from the device, whether the account has tokens in
    the range, on any linked device, or not: its bar is all elsewhere. It is ``None`` only
    where the view model has no split: there the bar is account-wide."""
    names = quota_names(vm.accounts)
    key_of = {name: key for key, name in names.items()}
    colours = account_colours(vm.accounts)
    here = {m.account for m in vm.matrix if m.device_id == device and m.tokens > 0}
    away = {m.account for m in vm.matrix if m.device_id != device and m.tokens > 0}
    out = []
    for q in vm.quotas:
        key = key_of.get(q.get("account"))
        part = q.get("here_frac")
        if device:
            by = q.get("by_device")
            part = by.get(device, 0.0) if isinstance(by, dict) and isinstance(part, (int, float)) else None
        out.append({**q, "short": q.get("account"), "colour": colours.get(key, C["fg2"]),
                    "on": True if key in here else False if key in away else None, "here_frac": part})
    return out


def unit_words(st: UiState, bins) -> str:
    """What the model charts count, for their rule: ``tokens per day``, ``cost per hour``."""
    hourly = bins[1] - bins[0] < 43200 if len(bins) > 1 else st.view == "hourly"
    return f"{st.metric} per {'hour' if hourly else 'day'}"


def live_shown(vm: ViewModel, st: UiState, *, any_device: bool = False) -> list[dict]:
    """The live sessions that pass the harness filter and, unless ``any_device``, the device filter."""
    return [s for s in vm.live
            if (st.harness == "all" or s.get("harness") == st.harness)
            and (any_device or st.device == "all" or (s.get("device") or "") == st.device)]


# ── sections ──

def _hero(buf: Buffer, L: dict, vm: ViewModel, st: UiState, font: str, flash, status: str, motion: Motion) -> None:
    x, y, w, h = L["hero"]
    lx, width = main_span(buf.cols)
    note = [status] if status else []
    title, scope = "all time", None
    if linked(vm):                                      # the rule names the scope
        if st.device == "all":
            scope = [(f"all {len(vm.devices)} devices", C["fg0"], False)]
        else:
            mine = any(d.get("id") == st.device and d.get("is_self") for d in vm.devices)
            scope = [(_device_name(vm, st.device), C["accent"], True), (" · this machine" if mine else "", C["fg1"], False)]
        title += " · " + "".join(seg[0] for seg in scope)
    elif st.device != "all":
        note.append("on " + _device_name(vm, st.device))
    note.append(_since(vm.alltime.get("first")))
    if vm.alltime.get("estimated"):
        note.append(f"incl. ≈{fmt_tokens(vm.alltime['estimated'])} estimated")
    rule(buf, lx, y, width, title, " · ".join(note))
    if scope and cell_len(title) <= width - 6:          # the whole title is there: its scope in its own colours
        sx = lx + 3 + len("all time · ")
        for text, ink, bold in scope:
            sx = buf.put(sx, y, text, ink, bold=bold)
    buf.wipe(lx, y, width, 1, motion.rule())

    tokens = vm.alltime.get("tokens")
    text = hero_text(tokens)
    if font != "lines" and (hero_size(text, font)[0] > w or h < 2 + hero_size(text, font)[1]):
        font = "lines"                                  # the blocks do not fit beside the ring, or in the rows
    used, frac = draw_odometer(buf, x, y + 2, tokens, font, flash if font != "lines" else None, motion,
                               approx=bool(_amount(vm.alltime.get("estimated"))))
    height = hero_size(text, font)[1]
    buf.claim(x - 1, y + 2, used + 2, height)           # the water passes behind the whole block
    if not linked(vm):
        return
    # the strip, in the rows the water has under the number: two of them, a row off the number where there are four
    below = min((L[name][1] for name in ("calendar", "models", "tank") if L[name]), default=buf.rows - 1)
    free = below - (y + 2 + height)
    if free >= 2 and w >= 24:
        _strip(buf, x, y + 2 + height + (1 if free >= 4 else 0), min(STRIP_W, w), vm, st,
               frac if st.device == "all" else 1.0, motion)


def _strip(buf: Buffer, x: int, y: int, w: int, vm: ViewModel, st: UiState, frac: float, motion: Motion) -> None:
    """The devices under the number: a segment each, this machine first, their all-time tokens."""
    chips, _ = pull_chips(vm)
    tones = scope_tones(vm, st)
    parts = []
    for i, (d, tone) in enumerate(zip(vm.devices, tones)):
        ident = str(d.get("id") or "")
        sel = st.device == ident
        off = st.device != "all" and not sel
        amount = _amount((d.get("totals") or {}).get("all"))
        name = (truncate(d.get("name") or ident or "this device", 12), C["accent"] if sel else C["fg2"] if off else C["fg0"], not off)
        total = (" " + chips[ident], C["fg0"], True) if ident in chips else (" " + ("≈" if d.get("estimated_all") else "") + fmt_tokens(amount), C["fg2"] if off else C["fg1"])
        labels = [[name, total], [name]]
        if d.get("is_self") and not i:
            labels.insert(0, [name, (" · this machine", C["fg2"]), total])
        glow = 1.0 - motion.pull(ident)
        parts.append({"id": ident, "amount": amount, "labels": labels,
                      "colour": tone if off or glow <= 0 else mix(tone, C["fg0"], glow)})
    draw_device_strip(buf, x, y, w, parts, frac)


def _ring(buf: Buffer, L: dict, vm: ViewModel, gs: str, motion: Motion) -> None:
    x, y, w, h = L["ring"]
    items = ring_slices(vm.ring_items)
    total = sum(it[1] for it in items)
    top = max(items, key=lambda it: it[1]) if items else None
    center = (pct_str(motion.roll("ring", top[1] / total, 420, 420)), top[0]) if top else ("", "")
    said = draw_ring(buf, x, y, w, h, items, gs, center, radius=R1, progress=motion.entrance(160, 560))
    p = motion.entrance(420, 300)
    for sx, sy, n in said:                              # what the hole says, and only that: a cell of the ring
        buf.fade(sx, sy, n, 1, p)                       # beside the words is the sweep's (as ``tabs._tab_ring``)
    # the ring keeps its column down to the next section: nothing swims through the hole, and a fish in
    # a harness colour never ends up against a slice of the same colour
    below = min((L[name][1] for name in ("calendar", "models", "tank") if L[name]), default=y + h)
    buf.claim(x - 1, y, w + 2, max(h, below - y))
    if L["legend"] and items:
        lx, ly, lw, _ = L["legend"]
        draw_legend(buf, lx, ly, lw, items, total)
        for i in range(min(len(items), LEGEND_ROWS)):
            buf.fade(lx, ly + i * 2, lw, 1, motion.entrance(240 + i * 60, 300))
        buf.claim(lx - 1, ly, lw + 2, min(len(items), LEGEND_ROWS) * 2 - 1)


def _day_split(vm: ViewModel, st: UiState) -> list[tuple[str, float]] | None:
    """The selected day by device, for the calendar's rule: when all devices are in scope, there
    are several, and the day is one the split is known for."""
    if st.day is None or st.device != "all" or not linked(vm) or st.metric != "tokens":
        return None
    by = vm.device_daily.get(st.day)
    if not by:
        return None
    return [(str(d.get("name") or d.get("id") or ""), by.get(d.get("id") or "", 0)) for d in vm.devices]


def _models(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, grow: float, motion: Motion) -> None:
    x, y, w, h = rect
    rows, bins = vm.models.get("rows") or [], vm.models.get("bins") or []
    if st.harness != "all":
        rows = model_steps(rows, st.harness)
    draw_model_charts(buf, x, y, w, rows, bins, (h - 2) // 3, True, grow, unit=unit_words(st, bins),
                      fmt=lambda v: fmt_metric(st.metric, v), now=vm.now, motion=motion)


def _measure(draw, w: int, *args, **kw) -> int:
    """The rows a side section takes when nothing caps it, at rest."""
    return draw(Buffer(w, 200), 0, 0, w, *args, **kw)


def _newest(sessions: list[dict]) -> dict:
    """The session last active, on whichever device: the list may be grouped by device, so its first is not it."""
    return max(sessions, key=lambda s: s.get("updated") or s.get("started") or 0.0)


_MEASURED: list = [None, None, None]    # the side column last measured: what of, at which sizes, and the rows found


def _needs(vm: ViewModel, st: UiState, w: int, sections) -> list[int]:
    """The rows each side section takes when nothing caps it. Measuring is drawing, so the answer is
    kept for as long as it is asked of the same data: a frame of the same view model, and every
    frame of an animation, draws the column once, not twice. What the rows depend on is the lists
    themselves and the two filters that choose from them; a new view model has new lists."""
    of = (vm, vm.live, vm.quotas, vm.devices, vm.matrix, vm.accounts, vm.sessions)
    sizes = (w, st.harness, st.device, vm.demo, *map(len, of[1:]))
    kept = _MEASURED[0]
    if kept is None or _MEASURED[1] != sizes or any(a is not b for a, b in zip(kept, of)):
        _MEASURED[:] = of, sizes, [_measure(draw, w, *args, **kw) for draw, args, kw in sections]
    return _MEASURED[2]


def _side(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, gs: str, motion: Motion) -> None:
    """Live, quotas and the devices, one under the other, where the mockup has them if they fit there.

    Too tall for that, the lower sections move down, then up to leave no more than the gap
    between two. In a column too short for all three, live comes first, then the quotas, then
    the devices, each listing what its rows have room for.
    """
    x, y, w, h = rect
    x, w, top, bottom = x + 2, w - 4, y + 1, y + h
    several = linked(vm)
    live = live_shown(vm, st)
    last = None if live or not vm.sessions else _newest(vm.sessions).get("title")
    selected = st.device if st.device != "all" else None
    scope = selected or ""                              # the device the quota bars are split for: the one in scope
    chips, fresh = pull_chips(vm)
    sections = (
        (draw_live, (live,), {"harness": st.harness, "last": last, "now": vm.now, "accounts": live_names(vm),
                              "devices": vm.devices if several else None, "chips": chips,
                              "device": _device_name(vm, st.device) if several and selected is not None else None}),
        (draw_quotas, (quota_rows(vm, scope) if several else vm.quotas,),
         {"harness": st.harness, "now": vm.now, "this": not scope,
          "here": _device_name(vm, scope) if several else None}),
        (draw_device_panel, (vm.devices, vm.demo, gs),
         {"selected": selected, "pulling": st.pulling, "fresh": fresh, "chips": chips}),
    )
    need = _needs(vm, st, w, sections)
    if sum(need) + 2 <= bottom - top:                   # all three fit, with a row between them at least
        gap = _SIDE_GAP if sum(need) + 2 * _SIDE_GAP <= bottom - top else 1
        at = [top, 0, 0]
        at[1] = min(max(top + _QUOTAS_AT, at[0] + need[0] + gap), bottom - need[2] - gap - need[1])
        at[2] = min(max(top + _SYNC_AT, at[1] + need[1] + gap), bottom - need[2])
        for (draw, args, kw), sy in zip(sections, at):
            draw(buf, x, sy, w, *args, motion=motion, **kw)
        return
    sy = top
    for draw, args, kw in sections:
        used = draw(buf, x, sy, w, *args, max_rows=bottom - sy, motion=motion, **kw)
        sy += used + 1 if used else 0


def draw_dashboard(buf: Buffer, vm: ViewModel, st: UiState, gs: str, hero_font: str, *,
                   flash: list[float] | None = None, grow: float = 1.0, status: str = "",
                   motion: Motion = REST) -> None:
    """Draw the dashboard's sections between the filter bar and the key bar.

    ``flash`` and ``grow`` are the two things that move with the data (``hero.DigitFlash``,
    ``modelchart.TodayGrow``); ``status`` is a short note for the title rule, such as a scan
    that failed. ``motion`` is the frame's time and the state's clocks: with it the sections
    arrive, in the order they are drawn here; left out, the frame is at rest.
    """
    L = dashboard_layout(buf.cols, buf.rows)
    if L["hero"]:
        _hero(buf, L, vm, st, hero_font, flash, status, motion)
    if L["ring"]:
        _ring(buf, L, vm, gs, motion)
    if L["calendar"]:
        x, y, w, _ = L["calendar"]
        draw_calendar(buf, x, y, w, vm.daily, st.harness, gs, st.day, fmt=lambda v: fmt_metric(st.metric, v),
                      split=_day_split(vm, st), motion=motion,
                      estimated=vm.estimated_daily if st.metric == "tokens" else None)   # an estimate is of tokens
    if L["models"]:
        _models(buf, L["models"], vm, st, grow, motion)
    if L["side"]:
        _side(buf, L["side"], vm, st, gs, motion)


# ── the details ──

def _box(buf: Buffer, x: int, y: int, w: int, h: int, bg: str) -> None:
    """A plain box in the rule colour, as the other overlays have."""
    ink = C["rule"]
    buf.fill(x, y, w, h, bg)
    for i in range(x + 1, x + w - 1):
        buf.set(i, y, "─", ink, bg)
        buf.set(i, y + h - 1, "─", ink, bg)
    for j in range(y + 1, y + h - 1):
        buf.set(x, j, "│", ink, bg)
        buf.set(x + w - 1, j, "│", ink, bg)
    for cx, cy, ch in ((x, y, "╭"), (x + w - 1, y, "╮"), (x, y + h - 1, "╰"), (x + w - 1, y + h - 1, "╯")):
        buf.set(cx, cy, ch, ink, bg)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _facts(vm: ViewModel, st: UiState) -> list[tuple[str, str, str] | None]:
    """The left column of the details: ``(what, how much, a note)`` per row, ``None`` for an empty row."""
    scope = [m for m in vm.matrix if st.device == "all" or m.device_id == st.device]
    tokens = sum(m.tokens for m in scope)
    est = sum(m.estimated for m in scope)               # what of them is estimated: the figure then starts with ≈
    cost = sum(a.get("cost") or 0 for a in vm.accounts)
    if st.range in RANGE_SECONDS:
        days = RANGE_SECONDS[st.range] / 86400
    else:
        days = max(1.0, (vm.now - (vm.alltime.get("first") or vm.now)) / 86400)
    mine = [d for d in vm.devices if st.device == "all" or d.get("id") == st.device]
    today = sum(_amount((d.get("totals") or {}).get("today")) for d in mine)
    est_today = sum(_amount((d.get("estimates") or {}).get("today")) for d in mine)
    sessions = len(vm.sessions) if vm.sessions_matched is None else vm.sessions_matched
    out: list[tuple[str, str, str] | None] = [
        ("tokens", fmt_approx(tokens, est), _RANGE_WORDS.get(st.range, st.range)),
        ("cost", fmt_cost(cost), "an estimate at list prices"),
        ("sessions", f"{sessions:,}", ""),
        ("per day", fmt_approx(tokens / days, est), ""),
        None,
        ("today", fmt_approx(today, est_today), ""),
        None,
    ]
    models = [r for r in vm.models.get("rows") or [] if (r.get("tokens") or 0) > 0]
    if models:
        top = max(models, key=lambda r: r.get("tokens") or 0)
        out.append(("top model", fmt_approx(top.get("tokens"), top.get("estimated")),
                    short_model(top.get("model")) + " · " + fmt_cost(top.get("cost"))))
    if vm.projects:
        top = max(vm.projects, key=lambda r: r.get("tokens") or 0)
        out.append(("top project", fmt_tokens(top.get("tokens")), short_project(top.get("key"))))
    return out


def _details_table(vm: ViewModel) -> list[tuple[dict, list[dict]]]:
    """The devices with usage in the range and, under each, its accounts, the largest first."""
    out = []
    for d in vm.devices:
        rows = sorted((m for m in vm.matrix if m.device_id == (d.get("id") or "") and m.tokens > 0),
                      key=lambda m: -m.tokens)
        if rows:
            out.append((d, rows))
    return out


def draw_details(buf: Buffer, vm: ViewModel, st: UiState, p: float = 1.0) -> None:
    """The dashboard's details, over it: the range in figures and, in a second column, by device, then account.

    On the left, for the scope (all devices, or the one in scope): tokens, cost, sessions and
    tokens per day in the range, today's tokens, the top model and the top project. A figure that
    includes estimated tokens (days imported from a stats file) starts with ``≈``, here and in the table. On the
    right every device with usage in the range, this machine first, its tokens and its share
    of them all; under each its accounts, with harness and plan, tokens and share of the
    device. The accounts of a device add up to its line. With one device in scope the others
    are dimmed, not hidden. Only what is counted is shown: no session's text, no path.

    ``p`` is how far it has unfolded (``Motion.overlay()``): as help does, from its middle row,
    with the veil deepening. The dashboard stays under the veil, the water shows through, and
    a click anywhere answers ``details:close``. In a narrow terminal the table goes and the
    figures stay; in a short one the table lists the devices and accounts it has rows for.
    """
    cols, rows = buf.cols, buf.rows
    if cols < 1 or rows < 1:
        return
    buf.hold_open()
    buf.dim(C["bg0"], DETAILS_DIM * min(1.0, max(0.0, p)))
    buf.hit(0, 0, cols, rows, "details:close")
    w = min(DETAILS_W, cols - 4)
    if w < 40 or rows < 9:
        return
    facts = _facts(vm, st)
    table = _details_table(vm) if w >= _DETAILS_TABLE + 40 else []
    table_rows = sum(1 + len(accounts) for _, accounts in table) + max(0, len(table) - 1)
    counts = [_plural(len(vm.devices), "device"), _plural(len(vm.accounts), "account"),
              _plural(len(vm.models.get("rows") or []), "model"), _plural(len(vm.projects), "project")]
    prose = [f"More per device on {counts[0]}, per account on {counts[1]},",
             f"per model on {counts[2]} and per project on {counts[3]}.", "",
             "Costs are estimates at list prices."]
    full = 4 + len(facts) + 1 + len(prose) + 2          # the header, the figures, an empty row, the words, the foot
    h = min(rows - 2, max(full, 4 + table_rows + 2))
    worded = h >= full
    x, y, bg = (cols - w) // 2, max(1, min(11, (rows - h) // 2)), C["bg1"]
    top, open_ = unfold(y, h, p)
    _box(buf, x, top, w, open_, bg)
    if open_ >= h:
        buf.put(x + 2, y, f" {_RANGE_WORDS.get(st.range, st.range)} · details ", C["fg1"], bg)
        if w >= 60:
            buf.put_right(x + w - 3, y, " enter / esc close ", C["fg2"], bg)
    with buf.clip_rows(top + 1, top + open_ - 1):
        _details_text(buf, vm, st, x, y, w, h, bg, facts, table, prose if worded else [])


def _details_text(buf: Buffer, vm: ViewModel, st: UiState, x: int, y: int, w: int, h: int, bg: str,
                  facts: list, table: list, prose: list[str]) -> None:
    """What the details box at (x, y) holds between its borders."""
    several = linked(vm)
    if st.device == "all":
        scope = f"all {len(vm.devices)} devices" if several else _device_name(vm, "")
    else:
        scope = _device_name(vm, st.device)
    left_w = (_DETAILS_TABLE - 8 if table else w - 8)
    buf.put(x + 4, y + 2, scope, C["fg2"], bg, maxw=left_w)
    ry, last = y + 4, y + h - 2
    for fact in facts:
        if ry >= last:
            break
        if fact is not None:
            what, amount, note = fact
            buf.put(x + 4, ry, what, C["fg1"] if what.startswith("top") or what == "today" else C["fg2"], bg)
            buf.put_right(x + 26, ry, amount, C["fg0"], bg, True, maxw=22 - cell_len(what) - 1)
            if note and left_w > 28:
                buf.put(x + 30, ry, note, C["fg2"], bg, maxw=left_w - 26)
        ry += 1
    ry += 1
    for line in prose:
        if ry >= last:
            break
        buf.put(x + 4, ry, line, C["fg2"], bg, maxw=left_w)
        ry += 1
    if not table:
        return

    # by device, then account: the rows of a device add up to its line, the devices to the tokens on the left
    tx, tw = x + _DETAILS_TABLE, w - _DETAILS_TABLE - 4
    for j in range(y + 2, y + h - 2):
        buf.set(tx - 3, j, "│", C["rule"], bg)
    head = "by device, then account"
    buf.put(tx, y + 2, head if cell_len(head) <= tw - 22 else "by device", C["fg2"], bg, maxw=tw - 22)
    buf.put_right(tx + tw - 7, y + 2, _RANGE_WORDS.get(st.range, st.range), C["fg2"], bg)
    buf.put_right(tx + tw - 1, y + 2, "share", C["fg2"], bg)
    whole = sum(m.tokens for _, rows in table for m in rows) or 1
    tones = dict(zip((d.get("id") or "" for d in vm.devices), device_tones(len(vm.devices))))
    colours = account_colours(vm.accounts)
    accounts = {a["key"]: a for a in vm.accounts}
    names = quota_names(vm.accounts)
    ry = y + 4
    keeps = [len(rows) for _, rows in table]            # the accounts listed per device: all, where there are rows for them

    def need() -> int:
        return sum(1 + k + (1 if k < len(rows) else 0) for k, (_, rows) in zip(keeps, table)) + len(table) - 1

    while need() > last - ry and any(keeps):            # short of rows: the longest list loses its last, and says so
        keeps[max(range(len(keeps)), key=lambda i: keeps[i])] -= 1
    for (d, rows), keep in zip(table, keeps):
        ident = d.get("id") or ""
        sel = st.device == ident
        off = st.device != "all" and not sel
        total = sum(m.tokens for m in rows)
        est = sum(m.estimated for m in rows)
        if ry >= last:
            break
        buf.set(tx, ry, "█", tones.get(ident, C["fg2"]), bg)
        ex = buf.put(tx + 2, ry, truncate(d.get("name") or ident or "this device", 12),
                     C["accent"] if sel else C["fg2"] if off else C["fg0"], bg, not off)
        if d.get("is_self"):
            buf.put(ex, ry, " · this machine", C["fg2"], bg, maxw=max(0, tx + tw - 14 - ex))
        buf.put_right(tx + tw - 7, ry, fmt_approx(total, est), C["fg2"] if off else C["fg0"], bg, not off)
        buf.put_right(tx + tw - 1, ry, pct_str(total / whole), C["fg2"], bg)
        ry += 1
        for m in rows[:keep]:
            if ry >= last:
                break
            a = accounts.get(m.account) or {}
            buf.set(tx + 2, ry, "█", C["bg3"] if off else colours.get(m.account, harness_color(m.harness)), bg)
            name = names.get(m.account) or m.account.partition(":")[2] or m.account
            ex = buf.put(tx + 4, ry, name, C["fg2"] if off else C["fg1"], bg, maxw=min(12, tw - 20))
            sub = " · ".join(str(v) for v in (m.harness, a.get("plan")) if v)
            if tw >= 44:
                buf.put(max(ex + 2, tx + 18), ry, sub, C["fg2"], bg, maxw=max(0, tx + tw - 14 - max(ex + 2, tx + 18)))
            buf.put_right(tx + tw - 7, ry, fmt_approx(m.tokens, m.estimated), C["fg2"] if off else C["fg1"], bg)
            buf.put_right(tx + tw - 1, ry, pct_str(m.tokens / (total or 1)), C["fg2"], bg)
            ry += 1
        if keep < len(rows) and ry < last:
            buf.put(tx + 4, ry, f"and {len(rows) - keep} more", C["fg2"], bg)
            ry += 1
        ry += 1
