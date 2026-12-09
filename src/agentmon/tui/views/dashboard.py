"""The dashboard: the all-time number with the ring and its legend, the activity squares, the
model charts, and live, quotas and sync in the side column.

Every section is drawn by its own module into the rectangle ``layout.dashboard_layout`` gives
it. Rows no section takes stay open, and the water shows there.

Ported from mockups/v4/r6-fish/index.html: drawHero (lines 832-839), drawPie's claims and what
it writes in the hole (966-991), series and STEPS (530-539), drawSide and drawDashboard
(1196-1209).
"""

from __future__ import annotations

from datetime import datetime

from ...query import fmt_metric
from ..calendar import draw_calendar
from ..cells import Buffer, rule
from ..hero import draw_hero, hero_size, hero_text
from ..layout import Rect, dashboard_layout, main_span
from ..model import ViewModel
from ..modelchart import draw_model_charts
from ..palette import HARNESS, C, harness_color, mix
from ..ring import LEGEND_ROWS, R1, Item, draw_legend, draw_ring, pct_str
from ..side import draw_live, draw_quotas, draw_sync
from ..state import UiState

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# With one harness picked, its models are steps of that one hue, toward fg0 or bg0; position tells
# them apart first, the step is a second cue.
_STEPS = (None, ("fg0", 0.36), ("bg0", 0.36), ("bg0", 0.6), ("fg0", 0.62))
# The side column in the mockup: live on its first row, quotas 16 rows down, sync 34 rows down.
_QUOTAS_AT, _SYNC_AT = 16, 34
_SIDE_GAP = 2           # empty rows between two sections of the side column when the mockup's places are taken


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

def _hero(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, font: str, flash, status: str) -> None:
    x, y, w, h = rect
    lx, width = main_span(buf.cols)
    note = [status] if status else []
    if st.device != "all":
        note.append("on " + _device_name(vm, st.device))
    note.append(_since(vm.alltime.get("first")))
    rule(buf, lx, y, width, "all time", " · ".join(note))
    text = hero_text(vm.alltime.get("tokens"))
    if font != "lines" and (hero_size(text, font)[0] > w or h < 2 + hero_size(text, font)[1]):
        font = "lines"                                  # the blocks do not fit beside the ring, or in the rows
    used = draw_hero(buf, x, y + 2, text, font, flash if font != "lines" else None)
    buf.claim(x - 1, y + 2, used + 2, hero_size(text, font)[1])     # the water passes behind the whole block


def _ring(buf: Buffer, L: dict, vm: ViewModel, gs: str) -> None:
    x, y, w, h = L["ring"]
    items = ring_slices(vm.ring_items)
    total = sum(it[1] for it in items)
    top = max(items, key=lambda it: it[1]) if items else None
    center = (pct_str(top[1] / total), top[0]) if top else ("", "")
    draw_ring(buf, x, y, w, h, items, gs, center, radius=R1)
    # the ring keeps its column down to the next section: nothing swims through the hole, and a fish in
    # a harness colour never ends up against a slice of the same colour
    below = min((L[name][1] for name in ("calendar", "models", "tank") if L[name]), default=y + h)
    buf.claim(x - 1, y, w + 2, max(h, below - y))
    if L["legend"] and items:
        lx, ly, lw, _ = L["legend"]
        draw_legend(buf, lx, ly, lw, items, total)
        buf.claim(lx - 1, ly, lw + 2, min(len(items), LEGEND_ROWS) * 2 - 1)


def _models(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, grow: float) -> None:
    x, y, w, h = rect
    rows, bins = vm.models.get("rows") or [], vm.models.get("bins") or []
    if st.harness != "all":
        rows = model_steps(rows, st.harness)
    draw_model_charts(buf, x, y, w, rows, bins, (h - 2) // 3, True, grow, unit=unit_words(st, bins),
                      fmt=lambda v: fmt_metric(st.metric, v), now=vm.now)


def _measure(draw, w: int, *args, **kw) -> int:
    """The rows a side section takes when nothing caps it."""
    return draw(Buffer(w, 200), 0, 0, w, *args, **kw)


def _side(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """Live, quotas and sync, one under the other, where the mockup has them if they fit there.

    Too tall for that, the lower sections move down, then up to leave no more than the gap
    between two. In a column too short for all three, live comes first, then the quotas, then
    sync, each listing what its rows have room for.
    """
    x, y, w, h = rect
    x, w, top, bottom = x + 2, w - 4, y + 1, y + h
    live = live_shown(vm, st)
    last = None if live or not vm.sessions else vm.sessions[0].get("title")
    selected = st.device if st.device != "all" else None
    sections = (
        (draw_live, (live,), {"harness": st.harness, "last": last, "now": vm.now}),
        (draw_quotas, (vm.quotas,), {"harness": st.harness, "now": vm.now}),
        (draw_sync, (vm.devices, vm.demo), {"selected": selected}),
    )
    need = [_measure(draw, w, *args, **kw) for draw, args, kw in sections]
    if sum(need) + 2 <= bottom - top:                   # all three fit, with a row between them at least
        gap = _SIDE_GAP if sum(need) + 2 * _SIDE_GAP <= bottom - top else 1
        at = [top, 0, 0]
        at[1] = min(max(top + _QUOTAS_AT, at[0] + need[0] + gap), bottom - need[2] - gap - need[1])
        at[2] = min(max(top + _SYNC_AT, at[1] + need[1] + gap), bottom - need[2])
        for (draw, args, kw), sy in zip(sections, at):
            draw(buf, x, sy, w, *args, **kw)
        return
    sy = top
    for draw, args, kw in sections:
        used = draw(buf, x, sy, w, *args, max_rows=bottom - sy, **kw)
        sy += used + 1 if used else 0


def draw_dashboard(buf: Buffer, vm: ViewModel, st: UiState, gs: str, hero_font: str, *,
                   flash: list[float] | None = None, grow: float = 1.0, status: str = "") -> None:
    """Draw the dashboard's sections between the filter bar and the key bar.

    ``flash`` and ``grow`` are the two things that move (``hero.DigitFlash``,
    ``modelchart.TodayGrow``); ``status`` is a short note for the title rule, such as a scan
    that failed.
    """
    L = dashboard_layout(buf.cols, buf.rows)
    if L["hero"]:
        _hero(buf, L["hero"], vm, st, hero_font, flash, status)
    if L["ring"]:
        _ring(buf, L, vm, gs)
    if L["calendar"]:
        x, y, w, _ = L["calendar"]
        draw_calendar(buf, x, y, w, vm.daily, st.harness, gs, st.day, fmt=lambda v: fmt_metric(st.metric, v))
    if L["models"]:
        _models(buf, L["models"], vm, st, grow)
    if L["side"]:
        _side(buf, L["side"], vm, st)
