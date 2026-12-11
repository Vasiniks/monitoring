"""The tabs that list things, and the two overlays: sessions with a session's details, accounts,
devices, models, projects, help and the toast.

Each tab draws into the body: the rectangle between the filter bar and the key bar. Its rule is
on the body's first row. From 48 rows of body (a terminal of 52) a table leaves the last five
open, as the dashboard leaves its tank.

The sessions tab is a table, newest first, with the selected row on bg1. With details open the
table gets narrower and the details stand beside it; where the table would get too narrow, the
details take its place. A session of another device has no resume command here: its details
say where it can be resumed.

The accounts tab is a grid of sections, three across and two down at the mockup's size, fewer
in a smaller terminal. The selected account has its name in the accent. With more accounts
than sections, the grid shows the page the selected one is on.

The devices tab is a table of the devices and the tokens of thirty days stacked by device,
each device in a texture of its own. The models tab ranks the models and charts the first
five to one scale. The projects tab is a treemap of the ten largest projects and a table of
all of them, split by harness. On the three, the selected row is on bg1.

Help dims the whole screen by one even veil and lists every key. The toast is a small box at
the bottom right; the app takes it away again after a moment.

Click targets: ``row:N`` on a session's row, an account's section, a model's row and a
project's row, ``device:ID`` on a device's row, and ``help:close`` on the whole screen while
help is open.

Ported from mockups/v4/r6-fish/index.html: brailleBlit (lines 181-195), lbar (207-213),
drawSessionsTab and drawSessionDetail (1250-1317), drawAccountsTab (1320-1352), helpOverlay
(1996-2022), drawToast (2024-2029), and stackCol, stackRow, drawDevicesTab, drawModelsTab,
squarify and drawProjectsTab (249-275, 1353-1493). Not in the mockup: the selected row of the
devices, models and projects, the devices' states and their link, more than three devices, a session's models where it lists
made-up files, the selected account, the pages of the grid, the keys the mockup does not have,
and everything about smaller terminals.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from rich.cells import cell_len

from ...query import fmt_cost, fmt_metric, fmt_tokens, short_project
from ..cells import Buffer, rule, truncate
from ..layout import Rect
from ..model import ViewModel
from ..modelchart import _HOW_MANY as HOW_MANY
from ..modelchart import _short as short_day
from ..modelchart import draw_model_charts, short_model
from ..motion import unfold
from ..palette import C, harness_color
from ..side import _half_bar as half_bar
from ..side import quota_color, window_words
from ..state import UiState
from .dashboard import model_steps, unit_words

TANK_ROWS = 5           # the rows a table leaves open above the key bar
TANK_FROM = 48          # the body height from which it does: the mockup's 52 rows
DETAIL_W = 44           # the text column of a session's details
DETAIL_GAP = 4          # from the table to the details: two cells, the divider, one cell
DETAIL_ALONE_W = 60     # the widest the details get when they stand alone
BESIDE_MIN = 48         # the narrowest table that keeps the details beside it: from 100 columns
HELP_DIM = 0.66         # how far help sinks everything under it toward the ground
HELP_W = 84
MODEL_ROWS = 6          # the rows a session's details have for its models
DEVICE_TEXTURES = "█▒░▓▚"   # one a device, going round: the devices are told apart by texture, not colour
DEVICES_LINKED = "tailnet · pulled every 30 s · v filters by device"
DEVICES_ALONE = "not linked · run mntr link"
DEVICE_PLOT_MIN = 4     # the fewest rows the stacked days are drawn in
DAYS = 30               # the days the devices' chart covers
MODEL_CHARTS = 5        # the models that get a chart
TREEMAP_ROWS = 18       # the treemap's height at the mockup's size
TREEMAP_MOST = 10       # the projects it shows

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_BR_BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))     # a braille cell's dots, by row and column

Seg = tuple     # (text, fg) or (text, fg, bold)


# ── shared ──

def body_rows(h: int) -> int:
    """The rows a table takes of a body ``h`` rows high: all of them, or all but the tank."""
    return h - TANK_ROWS if h >= TANK_FROM else h


def device_name(vm: ViewModel, device: str | None) -> str:
    """The name of the device with this id; ``""`` is this device."""
    device = device or ""
    return next((str(d.get("name") or "") for d in vm.devices if d.get("id") == device), "") or device or "this device"


def braille_blit(buf: Buffer, x0: int, y0: int, w: int, h: int, fn: Callable[[int, int], str | None]) -> None:
    """Draw ``w`` x ``h`` cells of braille: ``fn(dx, dy)`` gives the colour of dot (dx, dy), or ``None``.

    The dots are a grid of ``2 * w`` by ``4 * h``. A cell takes the colour most of its dots
    have; a cell with no dot is left as it is.
    """
    for cy in range(h):
        for cx in range(w):
            bits = 0
            count: dict[str, int] = {}
            for r in range(4):
                for c in range(2):
                    col = fn(cx * 2 + c, cy * 4 + r)
                    if col:
                        bits |= _BR_BITS[r][c]
                        count[col] = count.get(col, 0) + 1
            if bits:
                buf.set(x0 + cx, y0 + cy, chr(0x2800 + bits), max(count, key=count.get))


def _round(v: float) -> int:
    """Round to the nearest whole number, a half going up (JavaScript's ``Math.round``)."""
    return int(v + 0.5) if v >= 0 else -int(-v + 0.5)


def _segs(buf: Buffer, x: int, y: int, segs: Sequence[Seg], bg: str | None = None, maxw: int | None = None) -> int:
    """Write the segments one after the other; with ``maxw`` the one that does not fit is cut and ends them."""
    room = 10 ** 6 if maxw is None else maxw
    for s in segs:
        if room <= 0:
            break
        text = truncate(s[0], room)
        x = buf.put(x, y, text, s[1], bg, bold=len(s) > 2 and bool(s[2]))
        room -= cell_len(text)
    return x


def _centered(buf: Buffer, xc: int, y: int, text: str, fg: str, maxw: int) -> None:
    text = truncate(text, maxw)
    buf.put(xc - cell_len(text) // 2, y, text, fg)


def _lbar(buf: Buffer, x: int, y: int, w: int, frac: float, fg: str) -> None:
    """A thin bar for a list: a heavy line with a half-cell tip, and no track."""
    total = min(w * 2, max(0, _round(frac * w * 2)))
    for i in range(w):
        v = min(2, max(0, total - i * 2))
        if v:
            buf.set(x + i, y, "━" if v == 2 else "╸", fg)


def _box(buf: Buffer, x: int, y: int, w: int, h: int, bg: str) -> None:
    """A plain box in the rule colour. For overlays only: the screens themselves use no boxes."""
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


def _ago(ts: float | None, now: float) -> str:
    """How long ago, as the tables write it: ``now``, ``12m ago``, ``3h ago``, ``5d ago``."""
    if not ts:
        return "–"
    minutes = max(0.0, now - ts) / 60
    if minutes < 1:
        return "now"
    if minutes < 60:
        return f"{_round(minutes)}m ago"
    if minutes < 1440:
        return f"{_round(minutes / 60)}h ago"
    return f"{_round(minutes / 1440)}d ago"


def _ran(seconds: float) -> str:
    """How long a session ran: ``42m``, ``1h 05m``, ``3h``, ``2d 4h``."""
    minutes = _round(max(0.0, seconds) / 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, rest = divmod(minutes, 60)
    if hours >= 48:
        return f"{hours // 24}d {hours % 24}h"
    return f"{hours}h {rest:02d}m" if rest else f"{hours}h"


# ── sessions ──

def session_columns(x: int, w: int, beside: bool = False) -> dict[str, int]:
    """Where the columns of the sessions table go under a rule ``w`` wide that starts at ``x``.

    ``swatch``, ``harness``, ``title``, ``project``, ``device`` and ``bar`` are where a column
    starts; ``started`` and ``tokens`` are the cell a right-aligned column ends in; ``tw``,
    ``pw``, ``dw`` and ``bw`` are the widths of the title, the project, the device and the
    bar. A column that is not shown has 0 for its place and its width. ``beside`` is the
    table next to a session's details.

    At 176 and at 128 with ``beside`` these are the mockup's columns. A narrower table gives
    up, in order: width of the bar, the bar, the device, the project, the start, and last
    the harness's name, which leaves its swatch.
    """
    tight = w < 150
    g1, g2, slot, g3 = (3, 2, 22, 4) if tight else (4, 4, 24, 6)    # title-project, project-device, device and start, start-bar
    tokens = x + w - (6 if beside else 3)
    title = x + 16
    c = {"swatch": x + 3, "harness": x + 5, "title": title, "tokens": tokens,
         "tw": 0, "project": 0, "pw": 0, "device": 0, "dw": 0, "started": 0, "bar": 0, "bw": 0}

    def place(tw: int, project: bool, device: bool) -> None:
        at = title + tw
        if project:
            c["project"], c["pw"] = at + g1, 12
            at += g1 + 12
        if device:
            c["device"], c["dw"] = at + g2, slot - 9
        c["tw"] = tw

    flex = tokens - 11 - title - (g1 + 12 + g2 + slot + g3)         # the title and the bar share this
    if flex >= 38:
        tw = 40 + max(0, flex - 96) // 2 if flex >= 62 else flex - 22 if flex >= 52 else 30
        place(tw, True, True)
        c["started"] = c["device"] + slot
        c["bar"], c["bw"] = c["started"] + g3, flex - tw
        return c
    end = tokens - 9                                                # no bar: the start ends here
    for project, device in ((True, True), (True, False), (False, False)):
        tw = end - title - (g1 + 12 if project else 0) - (g2 + slot if device else g2 + 8)
        if tw >= 16:
            place(tw, project, device)
            c["started"] = end
            return c
    tw = tokens - 8 - title
    if tw < 12:                                                     # the title takes the name's place
        c["title"], c["harness"], tw = c["harness"], 0, tw + 11
    c["tw"] = max(0, tw)
    return c


def session_title(s: dict) -> str:
    """What a session is called in the list: its title, or its id."""
    return str(s.get("title") or s.get("sid") or "untitled")


def sessions_note(vm: ViewModel, st: UiState) -> str:
    """The right side of the sessions rule: ``48 · newest first``, or ``3 of 48 · newest first`` under a search or a chip."""
    listed = len(vm.sessions)
    matched = listed if vm.sessions_matched is None else vm.sessions_matched
    total = matched if vm.sessions_total is None else vm.sessions_total
    count = f"{matched:,} of {total:,}" if st.search or st.chips else f"{matched:,}"
    return f"{count} · " + ("newest first" if listed >= matched else f"newest {listed:,}")


def draw_sessions(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """The sessions the filters, the chips and the search let through, newest first, and the open details.

    A row is the harness (its colour on the swatch only), the title, the project, the device,
    when it started (``live`` while it runs), a bar of its tokens against the largest listed,
    and its tokens. The selected row is on bg1 with the accent at its left; the list scrolls
    to keep it in view. A click on a row answers ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    rows = vm.sessions
    n = len(rows)
    sel = min(max(0, st.sel), n - 1) if n else 0
    detail = vm.detail if st.detail is not None else None
    x, width = x0 + 2, w - 4
    beside = detail is not None and width - DETAIL_W - DETAIL_GAP >= BESIDE_MIN
    if detail is not None and not beside:
        draw_session_detail(buf, (x, y0, min(width, DETAIL_ALONE_W), h), detail, now=vm.now, divider=False)
        return
    if beside:
        width -= DETAIL_W + DETAIL_GAP
        draw_session_detail(buf, (x0 + w - 2 - DETAIL_W, y0, DETAIL_W, h - 1 if h >= TANK_FROM else h), detail,
                            now=vm.now)

    rule(buf, x, y0, width, "sessions", sessions_note(vm, st))
    last = y0 + body_rows(h) - 1                    # the table's last row
    hy, first = y0 + 2, y0 + 4
    if hy > last:
        return
    buf.claim(x - 1, hy, width + 2, last - hy + 1)  # a table: the water stays out of it
    c = session_columns(x, width, beside)
    dim = C["fg2"]
    if c["harness"]:
        buf.put(c["harness"], hy, "harness", dim)
    buf.put(c["title"], hy, "title", dim, maxw=c["tw"])
    if c["pw"]:
        buf.put(c["project"], hy, "project", dim)
    if c["dw"]:
        buf.put(c["device"], hy, "device", dim)
    if c["started"]:
        buf.put_right(c["started"], hy, "started", dim)
    buf.put_right(c["tokens"], hy, "tokens", dim)
    if not n:
        if first <= last:
            _centered(buf, x0 + w // 2, min(y0 + 17, (first + last) // 2), "no sessions match the filters", C["fg1"], width)
        return

    vis = last - first + 1
    top = max(0, min(sel - vis // 2, n - vis))
    most = max((s.get("tokens") or 0 for s in rows), default=0) or 1
    live = {s.get("uid") for s in vm.live}
    for k, s in enumerate(rows[top:top + max(0, vis)]):
        i, ry = top + k, first + k
        on = i == sel
        bg = C["bg1"] if on else None
        ink = C["fg0"] if on else C["fg1"]
        if on:
            buf.fill(x, ry, width, 1, C["bg1"])
            buf.set(x, ry, "▌", C["accent"], C["bg1"])
        harness = s.get("harness")
        buf.set(c["swatch"], ry, "█", harness_color(harness))
        if c["harness"]:
            buf.put(c["harness"], ry, str(harness or ""), C["fg1"], bg, maxw=10)
        buf.put(c["title"], ry, session_title(s), ink, bg, bold=on, maxw=c["tw"])
        if c["pw"]:
            buf.put(c["project"], ry, short_project(s.get("project")), dim, bg, maxw=c["pw"])
        if c["dw"]:
            buf.put(c["device"], ry, device_name(vm, s.get("device")), dim, bg, maxw=c["dw"])
        if c["started"]:
            if s.get("uid") in live:
                buf.put_right(c["started"], ry, "live", C["fg0"], bg, bold=True)
            else:
                buf.put_right(c["started"], ry, _ago(s.get("started") or s.get("updated"), vm.now), dim, bg)
        tokens = s.get("tokens") or 0
        if c["bw"]:
            _lbar(buf, c["bar"], ry, c["bw"], tokens / most, dim)
        buf.put_right(c["tokens"], ry, fmt_tokens(tokens), ink, bg, bold=on)
        buf.hit(x, ry, width, 1, f"row:{i}")


def _wrap(text: str, w: int, lines: int = 2) -> list[str]:
    """``text`` on at most ``lines`` lines of ``w`` cells, broken between words; the last one is cut with ``…``."""
    out: list[str] = []
    words = truncate(text, 10 ** 6).split()
    line = ""
    for i, word in enumerate(words):
        if line and cell_len(line) + 1 + cell_len(word) > w:
            if len(out) == lines - 1:
                return [*out, truncate(" ".join([line, *words[i:]]), w)]
            out.append(truncate(line, w))
            line = word
        else:
            line = f"{line} {word}" if line else word
    return [*out, truncate(line, w)]


def _timeline(timeline: Sequence, points: int) -> list[float]:
    """A session's tokens per hour as ``points`` heights from 0 to 1, drawn out evenly from its first hour to its last."""
    hours: dict[int, float] = {}
    for hour, tokens in timeline or ():
        try:
            hours[int(hour) // 3600] = hours.get(int(hour) // 3600, 0.0) + max(0.0, float(tokens or 0))
        except (TypeError, ValueError):
            continue
    if not hours or points < 1:
        return []
    first, last = min(hours), max(hours)
    vals = [hours.get(h, 0.0) for h in range(first, min(last, first + 24 * 400) + 1)]
    peak = max(vals) or 1.0
    out = []
    for dx in range(points):
        t = dx / max(1, points - 1) * (len(vals) - 1)
        i = int(t)
        v = vals[i] * (1 - (t - i)) + vals[min(len(vals) - 1, i + 1)] * (t - i)
        out.append(v / peak)
    return out


def draw_session_detail(buf: Buffer, rect: Rect, s: dict, *, now: float | None = None, divider: bool = True) -> None:
    """One session's details in the text column ``rect``: what it is, its tokens, its activity, its models, its resume command.

    ``s`` is the view model's ``detail``: a session with its ``models``, its ``timeline``, and
    ``device_name``, ``account_label`` and ``live`` (set while it runs). ``divider`` draws the
    line two cells left of the column, for when a table stands beside it.

    A session of this device shows its resume command, which ``y`` copies. One of another
    device shows where it can be resumed, and nothing of what stays on that device. A column
    too short for everything gives up, in order: the activity, models from the last, the
    tokens.
    """
    x, y, w, h = rect
    if w < 12 or h < 1:
        return
    now = time.time() if now is None else now
    if divider:
        for j in range(y, y + h):
            buf.set(x - 2, j, "│", C["rule"])
    buf.claim(x - 1, y, w + 2, h)
    harness = s.get("harness")
    live = bool(s.get("live"))
    peer = bool(s.get("device"))
    where = str(s.get("device_name") or s.get("device") or "this device")

    models = [m for m in s.get("models") or [] if isinstance(m, dict)]
    activity, tokens = True, True
    model_rows = min(max(1, len(models)), MODEL_ROWS)

    def need() -> int:
        return 7 + (4 if tokens else 0) + (8 if activity else 0) + (3 + model_rows if model_rows else 0) + 5

    while need() > h:
        if activity:
            activity = False
        elif model_rows > 1:
            model_rows -= 1
        elif model_rows:
            model_rows = 0
        elif tokens:
            tokens = False
        else:
            break
    listed = len(models) if len(models) <= model_rows else max(1, model_rows - 1) if model_rows else 0
    more = len(models) - listed if model_rows > 1 else 0            # the last row counts the models left out
    bottom = y + h

    for i, line in enumerate(_wrap(session_title(s), w)[:h]):
        buf.put(x, y + i, line, C["fg0"], bold=True)
    if y + 3 < bottom:
        buf.set(x, y + 3, "█", harness_color(harness))
        account = str(s.get("account_label") or "")
        _segs(buf, x + 2, y + 3, [(str(harness or ""), C["fg1"]), (f" · {account}" if account else "", C["fg1"])],
              maxw=w - 2)
    if y + 4 < bottom:
        project = short_project(s.get("project")) if s.get("project") else ""
        buf.put(x, y + 4, " · ".join(p for p in (project, str(s.get("branch") or ""), where) if p), C["fg2"], maxw=w)
    if y + 5 < bottom:
        started, updated = s.get("started") or s.get("updated"), s.get("updated") or s.get("started")
        ran = ((now if live else updated) - started) if started and updated else 0
        _segs(buf, x, y + 5, [(f"started {_ago(started, now)} · ran {_ran(ran)} · ", C["fg2"]),
                              ("live" if live else "done", C["fg0"] if live else C["fg1"], live)], maxw=w)
    at = y + 7

    if tokens and at + 2 < bottom:
        cost = s.get("cost") or 0
        note = ("est. " if s.get("cost_source") == "estimated" else "") + fmt_cost(cost) if cost else None
        rule(buf, x, at, w, "tokens", note)
        _segs(buf, x, at + 2, [(fmt_tokens(s.get("tokens")), C["fg0"], True), (" tokens", C["fg2"])], maxw=w)
        at += 4

    if activity and at + 6 < bottom:
        rule(buf, x, at, w, "activity")
        levels = _timeline(s.get("timeline") or (), w * 2)
        if levels:
            hue = harness_color(harness)
            heights = [v * 15 for v in levels]

            def dot(dx: int, dy: int) -> str | None:
                up = 15 - dy
                lo, hi = sorted((heights[dx], heights[dx - 1] if dx else heights[dx]))
                return hue if lo - 0.8 < up < hi + 0.8 else None    # the line, joined up where it steps

            braille_blit(buf, x, at + 2, w, 4, dot)
        else:
            buf.put(x, at + 3, "no usage yet", C["fg2"], maxw=w)
        buf.put(x, at + 6, "start", C["fg2"])
        buf.put_right(x + w - 1, at + 6, "now" if live else "end", C["fg2"])
        at += 8

    if model_rows and at + 2 < bottom:
        rule(buf, x, at, w, "models")
        ry = at + 2
        if not models:
            buf.put(x, ry, "no usage yet", C["fg2"], maxw=w)
        for m in models[:listed]:
            buf.put(x, ry, short_model(m.get("model")) or "–", C["fg1"], maxw=max(0, w - 20))
            buf.put_right(x + w - 10, ry, fmt_tokens(m.get("tokens")), C["fg0"])
            buf.put_right(x + w - 1, ry, fmt_cost(m.get("cost")), C["fg2"])
            ry += 1
        if more:
            buf.put(x, ry, f"and {more} more", C["fg2"], maxw=w)
        at += max(3 + model_rows, 9 if h >= 33 else 0)              # the mockup's place for the resume command

    if at + 2 >= bottom:
        return
    rule(buf, x, at, w, "resume")
    command = None if peer else s.get("resume")
    if command:
        buf.fill(x, at + 2, w, 1, C["bg1"])
        buf.put(x + 1, at + 2, f"$ {command}", C["fg1"], C["bg1"], maxw=w - 2)
    else:                                           # another device's session is resumed there, and never from here
        buf.put(x, at + 2, f"resume on {where}" if peer else "no resume command", C["fg2"], maxw=w)
    if at + 4 < bottom:
        keys: list[Seg] = [("y", C["fg0"], True), (" copy    ", C["fg2"])] if command else []
        _segs(buf, x, at + 4, [*keys, ("esc", C["fg0"], True), (" close", C["fg2"])], maxw=w)


# ── accounts ──

def accounts_grid(w: int, h: int, n: int) -> dict:
    """How the accounts tab lays ``n`` accounts out in a body of ``w`` by ``h``.

    ``cols`` and ``rows`` of sections, each ``cw`` wide and ``sh`` high, ``pitch`` rows and
    ``cw + gap`` cells apart from ``margin``; ``chart`` rows of chart, quota rows every
    ``step`` rows; ``note`` is the row (from the body's top) of the line that says which
    accounts are shown, or ``None`` when all are.

    At 180 by 48 this is the mockup: three across at columns 3, 63 and 123, two down, 24 rows
    apart. A lower body brings the two rows closer, then makes the sections shorter (no
    empty row around the quotas, a quota on every row, then fewer rows of chart), then shows
    one row of them.
    """
    margin, gap = 3, 6
    cols = 3 if w >= 160 else 2 if w >= 90 else 1
    cw = max(8, min((w - 2 * margin - gap * (cols - 1)) // cols, 72))

    def plan(height: int) -> tuple[int, int, int, bool]:
        """Rows of sections, a section's rows, the rows from one to the next, and whether they are the full ones."""
        if height >= 39:
            return 2, 19, min(24, height - 19), True
        if height >= 33:
            return 2, 16, max(17, height // 2), False
        if height >= 19:
            return 1, 19, 24, True
        return 1, min(16, max(1, height)), 17, False

    rows, sh, pitch, full = plan(h)
    note = None
    if n > cols * rows:                             # two rows go to the line that says so
        rows, sh, pitch, full = plan(h - 2)
        note = min(h - 1, (rows - 1) * pitch + sh + 1)
    return {"margin": margin, "gap": gap, "cols": cols, "rows": rows, "cw": cw, "sh": sh, "pitch": pitch,
            "chart": 5 if full else min(5, max(2, sh - 11)), "step": 2 if full else 1, "full": full, "note": note}


def _buckets(a: dict) -> list[tuple[str, float]]:
    """An account's quota windows as ``(name, percent used)``."""
    out = []
    for b in ((a.get("quota") or {}).get("buckets") or []):
        if isinstance(b, dict) and isinstance(b.get("remaining"), (int, float)) and b["remaining"] == b["remaining"]:
            out.append((window_words(b.get("name"))[1], min(999.0, max(0.0, (1 - b["remaining"]) * 100))))
    return out


def _account(buf: Buffer, x: int, y: int, g: dict, a: dict, on: bool, now: float, bottom: int) -> None:
    """One account's section at (x, y): its rule, its tokens of all time, thirty days of them, its quotas."""
    cw, full = g["cw"], g["full"]
    harness = a.get("harness")
    hue = harness_color(harness)
    label = str(a.get("label") or a.get("key") or "")
    plan = str(a.get("plan") or "").lower()
    rule(buf, x, y, cw, label, f"{harness} · {plan}" if plan else str(harness or ""))
    if on and cw >= 7:
        buf.put(x + 3, y, label, C["accent"], bold=True, maxw=cw - 6)
    buf.claim(x, y + 1, cw, max(0, min(g["sh"] - 1, bottom - y - 1)))

    limit = min(bottom, y + g["pitch"] - 1)         # quotas may run on under the section, up to a row before the next

    def free(row: int) -> bool:
        return row < limit

    if free(y + 2):
        buf.set(x, y + 2, "█", hue)
        buf.set(x + 1, y + 2, "█", hue)
        end = _segs(buf, x + 3, y + 2, [(fmt_tokens(a.get("alltime", a.get("tokens"))), C["fg0"], True),
                                        (" tokens, all time", C["fg2"])], maxw=cw - 3)
        email = str(a.get("email") or "")
        if email and email != label and x + cw - end - 2 >= 8:      # the address, once the account has another name
            buf.put_right(x + cw - 1, y + 2, email, C["fg2"], maxw=x + cw - end - 2)

    rows = g["chart"]
    top = y + 5
    ly = top + rows + (1 if full else 0)            # the row of the chart's two dates
    if free(ly):
        buf.put(x, y + 4, "tokens per day", C["fg2"], maxw=cw)
        daily = [max(0.0, float(v or 0)) for v in (a.get("daily") or [])]
        vals = (daily[:30] + [0.0] * 30)[:30]
        if len(daily) > 30:
            vals[29] += sum(daily[30:])             # the hour that has just begun belongs to the last day
        peak = max(max(vals), 1.0)
        dots = rows * 4
        levels = []
        for dx in range(cw * 2):
            t = dx / max(1, cw * 2 - 1) * 29
            i = int(t)
            v = vals[i] * (1 - (t - i)) + vals[min(29, i + 1)] * (t - i)
            levels.append(v / peak * (dots - 1))

        def dot(dx: int, dy: int) -> str | None:
            up = dots - 1 - dy
            return hue if abs(up - levels[dx]) < 0.7 or (up < levels[dx] and dx % 4 == 0 and dy % 2 == 0) else None

        braille_blit(buf, x, top, cw, rows, dot)
        since = datetime.fromtimestamp(now - 30 * 86400)
        buf.put(x, ly, f"{_MONTHS[since.month - 1]} {since.day:02d}", C["fg2"])
        buf.put_right(x + cw - 1, ly, "today", C["accent"])
        qy = ly + 2
    else:
        qy = y + 4
    if not free(qy):
        return
    buckets = _buckets(a)
    if full:
        buf.put(x, qy, "quotas", C["fg2"])
        qy += 2
    if not buckets:                                 # a plan has limits, reported or not; an API key has none
        if free(qy):
            buf.put(x, qy, "none reported" if plan not in ("", "api") else "none · billed per token", C["fg1"], maxw=cw)
        return
    step = g["step"]
    if qy + (len(buckets) - 1) * step >= limit:
        step = 1
    room = max(0, limit - qy)
    shown = buckets if len(buckets) <= room else buckets[:max(0, room - 1)]
    longest = max(cell_len(name) for name, _ in buckets)
    nw = 9 if longest <= 7 else max(9, min(longest + 2, cw - 16))
    for k, (name, used) in enumerate(shown):
        ry = qy + k * step
        buf.put(x, ry, name, C["fg1"], maxw=nw - 1)
        if cw - nw - 6 > 0:
            half_bar(buf, x + nw, ry, cw - nw - 6, used / 100, quota_color(used), C["bg2"])
        buf.put_right(x + cw - 1, ry, f"{_round(used)}%", C["fg1"])
    if len(shown) < len(buckets) and room:
        buf.put(x, qy + len(shown) * step, f"and {len(buckets) - len(shown)} more", C["fg2"], maxw=cw)


def draw_accounts(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """The accounts as a grid of sections, in the order ``tab_rows`` lists them: no cards, a rule over each.

    A section is the account's name with its harness and plan in the rule, its tokens of all
    time, a line of its tokens per day over thirty days, and its quota windows as bars. An
    account with no windows says ``none · billed per token``, or ``none reported`` when it is
    on a plan other than ``API``. An account that was given a name shows its address beside
    its tokens. Harness colour is on the swatch and the line. The selected account's name is
    in the accent; a click on a section answers ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    accounts = vm.accounts
    n = len(accounts)
    if not n:
        words = "no accounts for this harness" if st.harness != "all" else "no accounts yet"
        _centered(buf, x0 + w // 2, y0 + min(17, h // 2), words, C["fg1"], w - 4)
        return
    g = accounts_grid(w, h, n)
    per = g["cols"] * g["rows"]
    sel = min(max(0, st.sel), n - 1)
    start = sel // per * per
    bottom = y0 + h if g["note"] is None else y0 + g["note"] - 1
    for k, a in enumerate(accounts[start:start + per]):
        x = x0 + g["margin"] + (k % g["cols"]) * (g["cw"] + g["gap"])
        y = y0 + (k // g["cols"]) * g["pitch"]
        if y >= bottom:
            break
        _account(buf, x, y, g, a, start + k == sel, vm.now, bottom)
        buf.hit(x, y, g["cw"], min(g["sh"], bottom - y), f"row:{start + k}")
    if g["note"] is not None and g["note"] < h:
        last = min(n, start + per)
        shown = f"account {last}" if last == start + 1 else f"accounts {start + 1}–{last}"
        _segs(buf, x0 + g["margin"], y0 + g["note"], [(f"{shown} of {n} · ", C["fg2"]), ("↑ ↓", C["fg0"], True),
                                                     (" for the others", C["fg2"])], maxw=w - 2 * g["margin"])


# ── devices ──

def _select_row(buf: Buffer, x: int, y: int, w: int) -> None:
    """The selected row of a table: on bg1, with the accent at its left."""
    buf.fill(x, y, w, 1, C["bg1"])
    buf.set(x, y, "▌", C["accent"], C["bg1"])


def _window(n: int, vis: int, sel: int) -> int:
    """The first of the ``vis`` rows shown of ``n``, so that row ``sel`` is among them."""
    return max(0, min(sel - vis + 1, n - vis)) if sel >= vis else 0


def device_texture(i: int) -> str:
    """The texture of the ``i``-th device: the five go round."""
    return DEVICE_TEXTURES[i % len(DEVICE_TEXTURES)]


def _device_ink(st: UiState, ident: str) -> str:
    """Every device is fg1 and told apart by its texture; with a device filter on, the others sink to bg3."""
    return C["fg1"] if st.device in ("all", ident) else C["bg3"]


def _stack_col(buf: Buffer, x: int, yb: int, rows: int, parts: Sequence[tuple[float, str, str]]) -> None:
    """A stacked column up from row ``yb``: ``parts`` are ``(rows, texture, colour)``, the lowest first."""
    if sum(v for v, _, _ in parts) <= 0:
        return
    acc, prev = 0.0, 0
    for v, tex, colour in parts:
        acc += v
        b = min(rows, _round(acc))
        for r in range(prev, b):
            buf.set(x, yb - r, tex, colour)
        prev = max(prev, b)
    if prev == 0:                                       # too little for a row: a line on the floor
        buf.set(x, yb, "▁", max(parts, key=lambda p: p[0])[2])


def draw_devices(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """The devices as a table, then the tokens of the last thirty days stacked by device.

    A row is the device's texture, its name, its system, its state, how long ago it was last
    pulled, its tokens and a bar of them against the largest. No address and no path is ever
    written. ``unreachable`` is in warn, the other states in fg1. The selected row is on bg1;
    the device the filter is on has its name in the accent, and the others sink to bg3. The
    rule says how the devices are linked, or how to link them when this is the only one. A
    click on a row answers ``device:ID``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    devices = vm.devices
    n = len(devices)
    m = 2 if w >= 60 else 1
    x, width = x0 + m, w - 2 * m
    linked = any(d.get("id") for d in devices)
    rule(buf, x, y0, width, "devices", DEVICES_LINKED if linked else DEVICES_ALONE)
    last = y0 + body_rows(h) - 1
    hy, first = y0 + 2, y0 + 4
    if hy > last or not n:
        return

    # the table: two rows a device while that leaves the chart its room, else one
    wide = width >= 110
    pitch = 2 if first + 2 * n + 2 + DEVICE_PLOT_MIN <= last else 1
    vis = max(1, min(n, (last - first) // pitch + 1))
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)
    name_x = x + 5
    os_x = x + 20 if width >= 72 else 0
    state_x = x + 38 if os_x else x + 20
    right = x + width - 1
    tok_r = x + 88 if wide else right - 1
    last_r = x + 70 if wide else (tok_r - 9 if width >= 56 else 0)
    bar_x, bar_w = (x + 92, right - 4 - (x + 92)) if wide else (0, 0)
    state_w = (last_r - 9 if last_r else tok_r - 8) - state_x
    dim = C["fg2"]
    buf.put(name_x, hy, "device", dim)
    if os_x:
        buf.put(os_x, hy, "system", dim)
    if state_w >= 5:
        buf.put(state_x, hy, "state", dim)
    if last_r:
        buf.put_right(last_r, hy, "last pull", dim)
    buf.put_right(tok_r, hy, "tokens", dim)
    most = max((d.get("tokens") or 0 for d in devices), default=0) or 1
    running = {s.get("device") or "" for s in vm.live}
    for k, d in enumerate(devices[top:top + vis]):
        i, ry = top + k, first + k * pitch
        ident = d.get("id") or ""
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, x, ry, width)
        ink = _device_ink(st, ident)
        for c in range(2):
            buf.set(x + 2 + c, ry, device_texture(i), ink, bg)
        buf.put(name_x, ry, str(d.get("name") or ident or "this device"), C["accent"] if st.device == ident else C["fg0"],
                bg, bold=True, maxw=(os_x or state_x) - 1 - name_x)
        if os_x:
            buf.put(os_x, ry, str(d.get("os") or ""), dim, bg, maxw=state_x - 1 - os_x)
        state = str(d.get("state") or "unreachable")
        words = state + (" · running" if ident in running and state in ("this device", "synced") else "")
        if state_w >= 5:
            buf.put(state_x, ry, words, C["warn"] if state == "unreachable" else C["fg1"], bg, maxw=state_w)
        if last_r:
            ago = d.get("ago") or ("now" if not ident else _ago(d.get("last_pull"), vm.now))
            buf.put_right(last_r, ry, str(ago), dim, bg)
        buf.put_right(tok_r, ry, fmt_tokens(d.get("tokens") or 0), C["fg0"], bg, bold=True)
        if bar_w > 0:
            _lbar(buf, bar_x, ry, bar_w, (d.get("tokens") or 0) / most, ink)
        buf.hit(x, ry, width, 1, f"device:{ident}")
    table_end = first + (vis - 1) * pitch
    buf.claim(x - 1, hy, width + 2, table_end - hy + 1)

    # tokens per day, stacked by device
    py = max(y0 + 14, table_end + 2) if pitch == 2 else table_end + 2
    plot_top, base = py + 2, last - 2                   # under the plot: the axis, then its dates
    plot_h = base - plot_top + 1
    if plot_h < DEVICE_PLOT_MIN:
        return
    days = min(DAYS, max((len(d.get("daily") or ()) for d in devices), default=0))
    legend_w = 22 if width >= 120 else 0
    px, room = x + 2, width - 4 - legend_w
    slot = min(5, room // max(1, days))
    if days < 1 or slot < 1:
        return
    bar = slot - 1 if slot > 1 else 1
    rule(buf, x, py, width, "tokens per day by device", f"last {days} days")
    series = [list((d.get("daily") or ())[-days:]) for d in devices]
    totals = [sum(s[i] or 0 for s in series) for i in range(days)]
    scale = plot_h / (max(totals) * 1.04) if max(totals) > 0 else 0.0
    today = datetime.fromtimestamp(vm.now).date()
    for i in range(days):
        parts = [((s[i] or 0) * scale, device_texture(j), _device_ink(st, devices[j].get("id") or ""))
                 for j, s in enumerate(series)]
        bx = px + i * slot
        for c in range(bar):
            _stack_col(buf, bx + c, base, plot_h, parts)
        back = days - 1 - i
        if back % 14 == 0 and slot >= 3:
            label = "today" if not back else short_day(today - timedelta(days=back))
            _centered(buf, bx + bar // 2 + cell_len(label) % 2, base + 2, label, C["accent"] if not back else dim, room)
    for i in range(px, px + days * slot - (1 if slot > 1 else 0)):
        buf.set(i, base + 1, "─", C["rule"])
    if legend_w:
        lx = px + days * slot + 4
        for j, d in enumerate(reversed(devices)):       # as they are stacked: the top one first
            ly, i = plot_top + 1 + j * 2, n - 1 - j
            if ly > base:
                break
            ident = d.get("id") or ""
            for c in range(2):
                buf.set(lx + c, ly, device_texture(i), _device_ink(st, ident))
            buf.put(lx + 3, ly, str(d.get("name") or ident), C["accent"] if st.device == ident else C["fg1"],
                    bold=st.device == ident, maxw=x + width - lx - 3)
    buf.claim(x - 1, plot_top, width + 2, base + 2 - plot_top + 1)


# ── models ──

def draw_models(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """The models ranked, then one chart each for the first five, all to one scale.

    A row is its rank, the model, its harness (the colour on the swatch only), a bar of its
    value against the largest, its tokens and its cost at list prices. The charts cover the
    bins of the range, as the dashboard's do, and their rule says how many they are. The
    selected row is on bg1 and the list scrolls to keep it in view. A click on a row answers
    ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    rows, bins = vm.models.get("rows") or [], vm.models.get("bins") or []
    if st.harness != "all":
        rows = model_steps(rows, st.harness)
    n = len(rows)
    m = 2 if w >= 60 else 1
    x, width = x0 + m, w - 2 * m
    rule(buf, x, y0, width, "models", f"ranked by {st.metric} · cost at list prices")
    avail = body_rows(h)
    last = y0 + avail - 1
    hy, first = y0 + 2, y0 + 4
    if hy > last:
        return
    if not n:
        _centered(buf, x0 + w // 2, min(y0 + 7, last), "no model activity in range", C["fg1"], width)
        return

    charts = 0
    for k in range(min(MODEL_CHARTS, n), 0, -1):        # the charts go before the list gets too short
        if avail - 5 - (2 + 3 * k) >= min(n, 3) and width >= 60:
            charts = k
            break
    vis = max(1, min(n, avail - 5 - (2 + 3 * charts) if charts else last - first + 1))
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)

    right = x + width - 1
    cost_r = right - 4
    tok_r = cost_r - 16 if width >= 56 else cost_r
    model_x = x + 5
    harness_x = x + 26 if width >= 100 else 0
    bar_x = x + 40 if harness_x else 0
    bar_w = tok_r - 9 - bar_x if bar_x else 0
    model_w = (harness_x or tok_r - 8) - 1 - model_x
    dim = C["fg2"]
    buf.put(x + 2, hy, "#", dim)
    buf.put(model_x, hy, "model", dim)
    if harness_x:
        buf.put(harness_x, hy, "harness", dim)
    buf.put_right(tok_r, hy, "tokens", dim)
    if tok_r != cost_r:
        buf.put_right(cost_r, hy, "cost", dim)
    most = max((r.get("value") or 0 for r in rows), default=0) or 1
    for k, r in enumerate(rows[top:top + vis]):
        i, ry = top + k, first + k
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, x, ry, width)
        lead = i < 3
        colour = r.get("color") or harness_color(r.get("harness"))
        buf.put(x + 2, ry, str(i + 1), dim, bg, maxw=2)
        buf.put(model_x, ry, short_model(r.get("model")), C["fg0"] if lead or on else C["fg1"], bg, bold=lead,
                maxw=model_w)
        if harness_x:
            buf.set(harness_x, ry, "█", colour, bg)
            buf.put(harness_x + 2, ry, str(r.get("harness") or ""), dim, bg, maxw=bar_x - harness_x - 3)
        if bar_w > 0:
            _lbar(buf, bar_x, ry, bar_w, (r.get("value") or 0) / most, colour)
        buf.put_right(tok_r, ry, fmt_tokens(r.get("tokens") or 0), C["fg0"], bg)
        if tok_r != cost_r:
            buf.put_right(cost_r, ry, fmt_cost(r.get("cost") or 0), dim, bg)
        buf.hit(x, ry, width, 1, f"row:{i}")
    buf.claim(x - 1, hy, width + 2, first + vis - hy)
    if not charts:
        return

    cy = first + vis + 1
    if 15 + 2 + 3 * charts <= avail:                    # where the mockup has them, when the list ends above
        cy = max(cy, y0 + 15)
    shown = rows[:charts]
    draw_model_charts(buf, x, cy, width, shown, bins, charts, False, unit=unit_words(st, bins),
                      fmt=lambda v: fmt_metric(st.metric, v), now=vm.now)
    hourly = len(bins) > 1 and bins[1] - bins[0] < 43200
    note = [f"{len(bins)} {'hour' if hourly else 'day'}{'' if len(bins) == 1 else 's'}"]
    if charts > 1:
        note.append("one scale for " + HOW_MANY.get(charts, f"all {charts}"))
    rule(buf, x, cy, width, f"{unit_words(st, bins)} · top {charts}", " · ".join(note))


# ── projects ──

def squarify(values: Sequence[float], x: float, y: float, w: float,
             h: float) -> list[tuple[int, float, float, float, float]]:
    """A squarified treemap of ``values`` in the rectangle: ``(index, x, y, w, h)`` each, areas as the values.

    The values are taken in their order, which should be the largest first. One that is not
    above zero gets no rectangle.
    """
    rest = [(i, float(v)) for i, v in enumerate(values) if v and v > 0]
    total = sum(v for _, v in rest)
    if not rest or w <= 0 or h <= 0:
        return []
    scale = w * h / total
    out: list[tuple[int, float, float, float, float]] = []

    def worst(row: list[tuple[int, float]], short: float) -> float:
        side = sum(v * scale for _, v in row) / short
        return max(max(side / (v * scale / side), (v * scale / side) / side) for _, v in row)

    while rest:
        short = max(min(w, h), 1e-9)
        row, i = [rest[0]], 1
        while i < len(rest) and worst([*row, rest[i]], short) <= worst(row, short):
            row.append(rest[i])
            i += 1
        side = sum(v * scale for _, v in row) / short
        if w >= h:                                      # a column at the left, as wide as the row is deep
            yy = y
            for k, v in row:
                out.append((k, x, yy, side, v * scale / side))
                yy += v * scale / side
            x, w = x + side, w - side
        else:
            xx = x
            for k, v in row:
                out.append((k, xx, y, v * scale / side, side))
                xx += v * scale / side
            y, h = y + side, h - side
        rest = rest[len(row):]
    return out


def project_trend(trend: Sequence[float] | None) -> str:
    """The last seven days against the seven before, from fourteen days of tokens: ``▲ 12%``, ``▼ 5%``.

    Nothing when there are not fourteen days, or no tokens in either week; ``▲ new`` when
    only the last week has any.
    """
    if not trend or len(trend) < 14:
        return ""
    before, after = sum(trend[-14:-7]), sum(trend[-7:])
    if before <= 0:
        return "▲ new" if after > 0 else ""
    change = (after - before) / before
    return f"{'▲' if change >= 0 else '▼'} {_round(abs(change) * 100)}%"


def _treemap(buf: Buffer, ax: int, ay: int, aw: int, ah: int, projects: list[dict]) -> None:
    """The projects as cells of one neutral tone, in half rows: the name, the share, the trend.

    A cell shows what it has room for: the name alone, then the share, then the trend. A
    name too long is cut; a number that does not fit is left out, and a cell too small for
    any text has none.
    """
    total = sum(p.get("tokens") or 0 for p in projects) or 1
    tone = C["bg2"]
    for k, rx, ry, rw, rh in squarify([p.get("tokens") or 0 for p in projects], 0, 0, aw, ah * 2):
        p = projects[k]
        x, x1 = ax + _round(rx), ax + _round(rx + rw) - 2
        h0, h1 = _round(ry), _round(ry + rh) - 1        # half rows h0 .. h1 - 1: the gap is half a row
        w = x1 - x + 1
        if w < 2 or h1 - h0 < 1:
            continue
        for cy in range(h0 // 2, (h1 + 1) // 2):
            up, low = h0 <= cy * 2 < h1, h0 <= cy * 2 + 1 < h1
            if up and low:
                buf.fill(x, ay + cy, w, 1, tone)
            elif up or low:
                for i in range(w):
                    buf.set(x + i, ay + cy, "▀" if up else "▄", tone)
        ty = ay + (h0 + 1) // 2                         # the first whole row
        rows = (h1 - (h0 + h0 % 2)) // 2
        room = w - 2
        if rows < 1 or room < 4:
            continue
        buf.put(x + 1, ty + (1 if rows >= 3 else 0), truncate(short_project(p.get("key")), room), C["fg0"], tone, bold=True)
        share = f"{_round((p.get('tokens') or 0) / total * 100)}%"
        if rows >= 3 and cell_len(share) <= room:
            buf.put(x + 1, ty + 2, share, C["fg1"], tone)
        trend = project_trend(p.get("trend"))
        if rows >= 4 and trend and cell_len(trend) <= room:
            buf.put(x + 1, ty + 3, trend, C["fg2"], tone)


def _split_row(buf: Buffer, x: int, y: int, w: int, parts: Sequence[tuple[float, str]]) -> None:
    """A bar of ``parts`` (a fraction of ``w`` and a colour each), one after the other."""
    acc, prev = 0.0, 0
    for v, colour in parts:
        acc += v * w
        b = min(w, _round(acc))
        for i in range(prev, b):
            buf.set(x + i, y, "█", colour)
        prev = max(prev, b)
    if prev == 0 and parts and w > 0:                   # too little for a cell
        buf.set(x, y, "▏", max(parts, key=lambda p: p[0])[1])


def draw_projects(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState) -> None:
    """A treemap of the ten largest projects, then every project with its tokens split by harness.

    In the treemap the area is the tokens, in one neutral tone; the trend is a word and not
    a colour. A row of the table is the project, its tokens by harness as one bar against the
    largest project, its tokens, its cost and when it was last active. Only the last part of
    a project's path is written. The selected row is on bg1 and the list scrolls to keep it
    in view. A click on a row answers ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    projects = [p for p in vm.projects if (p.get("tokens") or 0) > 0]
    n = len(vm.projects)
    m = 2 if w >= 60 else 1
    x, width = x0 + m, w - 2 * m
    avail = body_rows(h)
    last = y0 + avail - 1
    if not n:
        rule(buf, x, y0, width, "projects")
        if y0 + 2 <= last:
            _centered(buf, x0 + w // 2, min(y0 + 7, last), "no project activity in range", C["fg1"], width)
        return

    ah = min(TREEMAP_ROWS, (avail - 2) * TREEMAP_ROWS // 41) if projects else 0
    ty = y0                                             # the table's rule
    if ah >= 4 and width >= 40:
        rule(buf, x, y0, width, "projects", "area = tokens · trend = last 7 days vs the 7 before")
        largest = sorted(projects, key=lambda p: -(p.get("tokens") or 0))[:TREEMAP_MOST]
        _treemap(buf, x + 1, y0 + 2, width, ah, largest)       # a cell ends a cell short: at the rule's end
        buf.claim(x, y0 + 2, width, ah)
        ty = y0 + 2 + ah + 2
        rule(buf, x, ty, width, "split by harness")
    else:
        rule(buf, x, y0, width, "projects", "split by harness")
    hy, first = ty + 2, ty + 4
    if first > last:
        return

    right = x + width - 1
    ago_r = right - 3 if width >= 100 else 0
    cost_r = ago_r - 29 if ago_r else (right - 3 if width >= 56 else 0)
    tok_r = cost_r - 14 if cost_r else right - 3
    name_x = x + 2
    name_w = 17 if width >= 80 else max(8, tok_r - 9 - name_x)
    split_x = name_x + name_w + 1
    split_w = tok_r - 15 - split_x if width >= 80 else 0
    dim = C["fg2"]
    buf.put(name_x, hy, "project", dim)
    if split_w > 0:
        buf.put(split_x, hy, "split", dim)
    buf.put_right(tok_r, hy, "tokens", dim)
    if cost_r:
        buf.put_right(cost_r, hy, "cost", dim)
    if ago_r:
        buf.put_right(ago_r, hy, "last active", dim)
    rows = vm.projects
    pitch = 2 if (last - first) // 2 + 1 >= min(n, 3) else 1
    vis = max(1, min(n, (last - first) // pitch + 1))
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)
    most = max((p.get("tokens") or 0 for p in rows), default=0) or 1
    order = {hn: i for i, hn in enumerate(vm.harnesses)}
    for k, p in enumerate(rows[top:top + vis]):
        i, ry = top + k, first + k * pitch
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, x, ry, width)
        lead = i < 3
        buf.put(name_x, ry, short_project(p.get("key")), C["fg0"] if lead or on else C["fg1"], bg, bold=lead,
                maxw=name_w)
        if split_w > 0:
            by = p.get("by_harness") or {p.get("harness"): p.get("tokens") or 0}
            parts = [(v / most, harness_color(hn)) for hn, v in
                     sorted(by.items(), key=lambda kv: (order.get(kv[0], len(order)), str(kv[0]))) if v > 0]
            _split_row(buf, split_x, ry, split_w, parts)
        buf.put_right(tok_r, ry, fmt_tokens(p.get("tokens") or 0), C["fg0"], bg)
        if cost_r:
            buf.put_right(cost_r, ry, fmt_cost(p.get("cost") or 0), dim, bg)
        if ago_r:
            buf.put_right(ago_r, ry, _ago(p.get("last"), vm.now), dim, bg)
        buf.hit(x, ry, width, 1, f"row:{i}")
    buf.claim(x - 1, hy, width + 2, first + (vis - 1) * pitch - hy + 1)


# ── help ──

_NAVIGATE = (("1 - 6", "switch tab"), ("tab", "next tab"), ("↑ ↓", "select a row"),
             ("enter", "details, or filter to the row"), ("click", "tabs, filters, days, rows"),
             ("?", "toggle this help"), ("esc", "back, one step at a time"), ("q", "quit"))
# r7 added r and M and moved the rescan to R. The box keeps its rows, so each shares one with its neighbour.
_FILTER = (("h  H", "next / previous harness"), ("a", "all harnesses"), ("t  T", "next / previous range"),
           ("d", "charts: daily / hourly"), ("m  M", "metric / motion"), ("v", "next device"),
           ("/", "search sessions"), ("c", "clear filters"))
_ON_DASHBOARD = (("← →", "a week back or forward"), ("↑ ↓", "a day back or forward"), ("enter", "that day's sessions"))
_ACTIONS = (("y", "copy the resume command"), ("e", "rename the account"), ("p", "pull from devices now"),
            ("r  R", "replay / rescan"))
_ABOUT = ("Tokens, quotas and live sessions for every AI coding agent, account and", "device.")
_PROSE = (
    ("colour", ("A harness colour only ever means that harness. The accent marks what is",
                "selected, the unit and today.")),
    ("quotas", ("A quota bar turns warn from 75% and over from 90%. Below that it is neutral.",)),
    ("the water", ("Each live session is a fish in its harness colour. Its size follows the",
                   "session's tokens, it swims faster while the session works, and every batch",
                   "of tokens lets out bubbles. It swims in when a session starts and out when",
                   "it ends. The school grows with the live tokens per minute.")),
    (None, ("Things draw in when a tab opens, numbers roll to new values, and a pulled",
            "device lights up. With motion still, every change is simply there.")),
)
_ESTIMATES = "Costs are estimates at list prices."
_MADE_UP = "All data is made up. "


def draw_help(buf: Buffer, vm: ViewModel, p: float = 1.0) -> None:
    """Dim everything by one even veil and draw the keys over it, in a box in the middle of the screen.

    ``p`` is how far help has unfolded (``Motion.overlay()``): the box opens from its middle row
    (``motion.unfold``), what is in it shows in the rows that are open so far, and the veil
    deepens with it. The words on its border come when it is open.

    Every key is listed at every size. From 46 rows and 88 columns the box also says what
    the colours, the quota bars and the water mean, as the mockup's does; a smaller screen
    keeps the keys, then loses the name on top, then the empty rows.

    As the mockup's ``helpOverlay``: the tab stays under the veil, and only the box is help's
    own. The open cells stay as the tab left them (``Buffer.hold_open``), so the water and what
    swims in it show through, dimmed by the same ``HELP_DIM``, and pass behind the box. The
    whole screen answers a click with ``help:close``.
    """
    cols, rows = buf.cols, buf.rows
    if cols < 1 or rows < 1:
        return
    buf.hold_open()
    buf.dim(C["bg0"], HELP_DIM * min(1.0, max(0.0, p)))
    buf.hit(0, 0, cols, rows, "help:close")
    w = min(HELP_W, cols - 4)
    if w < 24:
        return
    prose = rows >= 46 and w == HELP_W
    named = rows >= 24
    airy = rows >= 21
    h = 44 if prose else 22 if named else 19 if airy else 16
    x, y, bg = (cols - w) // 2, max(0, (rows - h) // 2), C["bg1"]
    top, open_ = unfold(y, h, p)
    _box(buf, x, top, w, open_, bg)
    if open_ < h:                                   # still unfolding: the text that the open rows have room for
        with buf.clip_rows(top + 1, top + open_ - 1):
            _help_text(buf, vm, x, y, w, bg, prose, named, airy)
        return
    buf.put(x + 2, y, " keys ", C["fg1"], bg)
    if w >= 40:
        buf.put_right(x + w - 3, y, " q / esc close ", C["fg2"], bg)
    _help_text(buf, vm, x, y, w, bg, prose, named, airy)


def _help_text(buf: Buffer, vm: ViewModel, x: int, y: int, w: int, bg: str, prose: bool, named: bool,
               airy: bool) -> None:
    """What the help box at (x, y), ``w`` wide, holds between its borders."""
    left, right = x + 4, x + w // 2 + 4
    keys = 11 if w == HELP_W else 8                 # the width of the column the keys are in

    def column(cx: int, cy: int, title: str, items: Sequence[tuple[str, str]], stop: int) -> None:
        buf.put(cx, cy, title, C["fg2"], bg, maxw=max(0, stop - cx))
        for i, (key, does) in enumerate(items):
            buf.put(cx, cy + 1 + i, key, C["fg0"], bg, bold=True, maxw=keys - 1)
            buf.put(cx + keys, cy + 1 + i, does, C["fg1"], bg, maxw=max(0, stop - cx - keys))

    at = y + 1
    if named:
        buf.put(x + 4, y + 3, "mntr", C["fg0"], bg, bold=True)
        buf.put(x + 10, y + 3, "monitoring", C["fg2"], bg, maxw=max(0, w - 12))
        if prose:
            for i, line in enumerate(_ABOUT):
                buf.put(x + 4, y + 5 + i, line, C["fg1"], bg)
            at = y + 9
        else:
            at = y + 5
    elif airy:
        at = y + 2
    edge = x + w - 2
    column(left, at, "navigate", _NAVIGATE, right - 1)
    column(right, at, "filter", _FILTER, edge)
    at += len(_NAVIGATE) + (2 if airy else 1)
    column(left, at, "dashboard", _ON_DASHBOARD, right - 1)
    column(right, at, "actions", _ACTIONS, edge)
    if not prose:
        return
    at += len(_ACTIONS) + 2
    for title, lines in _PROSE:
        if title:
            buf.put(x + 4, at, title, C["fg2"], bg)
            at += 1
        for line in lines:
            buf.put(x + 4, at, line, C["fg1"], bg)
            at += 1
        at += 1
    buf.put(x + 4, at, (_MADE_UP if vm.demo else "") + _ESTIMATES, C["fg2"], bg)


# ── toast ──

def draw_toast(buf: Buffer, text: str) -> None:
    """A short note in a box at the bottom right, fg1 on bg1, over whatever is there."""
    cols, rows = buf.cols, buf.rows
    text = truncate(text, cols - 8)
    if not text or rows < 3:
        return
    w = cell_len(text) + 4
    x, y = cols - w - 2, max(0, rows - 5)
    _box(buf, x, y, w, 3, C["bg1"])
    buf.put(x + 2, y + 1, text, C["fg1"], C["bg1"])
