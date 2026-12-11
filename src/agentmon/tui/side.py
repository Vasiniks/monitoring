"""The chrome and the side column: top bar, filter bar, key bar, and live, quotas, sync.

The three bars are one row each and take the whole width. The top bar (row 0, on bg1) has
the logo, the six tabs, the count of live sessions and the clock. The filter bar (row 1)
has the harness filter on the left, then one chip per other filter, and the range, the
bins and the metric on the right. The key bar (any row, on bg1) lists the keys of the
current tab and ends in tokens per minute; while an ``InputLine`` is open it shows that
instead, with a hint on the right.

The side column has no panels: a rule over each section, grouping by spacing. Each of
``draw_live``, ``draw_quotas`` and ``draw_sync`` draws from (x, y) in a column ``w`` wide,
claims the rows it used and returns how many that was. ``max_rows`` caps them: a section
then lists what fits and says how much it left out.

Click targets say what a click sets: ``tab:N`` (N from 0), ``harness:H``, ``view:V``,
``range:R`` and ``metric:M`` (R and M are the next value, as one click moves on by one),
``chip:KIND`` (remove that filter) and ``device:ID`` (toggle the device filter).

A bar too narrow for everything gives up, in order: the space between items, the labels and
names that colour or position already carry, then whole items. A name is never cut in a
bar; in the side column a long name ends in ``…`` at the edge of its own column.

Ported from mockups/v4/r6-fish/index.html: topBar, filterBar, keyHints (lines 768-816),
drawLive, quotaColor, resetWords, halfBar, drawQuotas and drawSync (1124-1195). Not in the
mockup: the chips, the metric, the input line, the tailnet footer and the state of a sync
that is not linked (sketched in ui-additions.md), and everything about narrow widths.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Sequence
from datetime import datetime

from rich.cells import cell_len, get_character_cell_size

from ..query import fmt_ago, fmt_tokens, short_project
from .cells import Buffer, rule, truncate
from .inputline import InputLine
from .modelchart import short_model
from .motion import ACCENT_MS, REST, Motion
from .palette import C, harness_color, mix

TABS = ("dashboard", "sessions", "devices", "accounts", "models", "projects")
RANGES = ("24h", "7d", "30d", "90d", "all")
METRICS = ("tokens", "cost", "output", "sessions")

_DAY_KEY = ("← → ↑ ↓", "inspect a day")      # the dashboard's, listed only while the calendar is on screen
# The keys each tab adds to the key bar, between the general ones and help.
TAB_KEYS: dict[int, tuple[tuple[str, str], ...]] = {
    0: (("d", "daily/hourly"), _DAY_KEY, ("enter", "details")),
    1: (("↑ ↓", "select"), ("enter", "details"), ("y", "copy resume"), ("/", "search")),
    2: (("↑ ↓", "select"), ("enter", "filter"), ("v", "device"), ("p", "pull now")),
    3: (("↑ ↓", "select"), ("enter", "filter"), ("e", "rename")),
    4: (("↑ ↓", "select"), ("enter", "filter")),
    5: (("↑ ↓", "select"), ("enter", "filter")),
}
_GENERAL_KEYS = (("1-6", "tabs"), ("h", "harness"), ("t", "range"), ("m", "metric"))
_CLEAR_KEY = ("c", "clear filters")
_HELP_KEY, _QUIT_KEY = ("?", "help"), ("q", "quit")
_HINT_KEYS = ("enter", "esc", "tab")        # words a hint may start a part with, drawn as keys

_TABS_X = 10                                # where the first tab starts
# Top bar, widest first: cells between tabs, every tab named, cells between count and clock
# (0: the clock alone, -1: nothing on the right).
_TOP_LAYOUTS = ((3, True, 5), (2, True, 2), (2, False, 2), (2, False, 0), (2, False, -1))
# Filter bar, widest first: cells between harnesses, every harness named, cells between the
# settings, their labels shown, both bins shown.
_FILTER_LAYOUTS = ((3, True, 4, True, True), (3, True, 2, False, True), (2, True, 2, False, True),
                   (2, True, 2, False, False), (2, False, 2, False, True), (2, False, 2, False, False))
_CHIP_KEEP = 12                             # a chip's label keeps this much while harness names are still to give
_CHIP_LEAST = 6                             # and this much before the chip itself goes

_NAME_W = 11                                # an account's name in the quota rows
_WINDOW_MAX = 14                            # the widest the window column gets
_DEVICE_W = 12                              # a device's name in the sync rows and in a live session's line
_PROJECT_KEEP = 8                           # a live session's project keeps this much beside a device's name
_STEP_INK = C["fg1"]                        # the tool or model of a live session's step row (bold), as the mockup
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_SPAN = re.compile(r"^(\d+)\s*-?\s*([hd])(?:ours?|ays?)?(?:\s+window)?$")   # 5h, 5h window, 5-hour, 30d window
_NAMED = {"week": ("wk", "weekly"), "weekly": ("wk", "weekly"), "day": ("day", "daily"), "daily": ("day", "daily"),
          "month": ("mo", "monthly"), "monthly": ("mo", "monthly")}

Seg = tuple                                 # (text, fg) or (text, fg, bold); fg None keeps the cell's


# ── shared ──

def _segs(buf: Buffer, x: int, y: int, segs: Sequence[Seg], bg: str | None = None) -> int:
    for s in segs:
        x = buf.put(x, y, s[0], s[1], bg, bold=len(s) > 2 and bool(s[2]))
    return x


def _seg_len(segs: Sequence[Seg]) -> int:
    return sum(cell_len(s[0]) for s in segs)


def _clip_segs(segs: Sequence[Seg], room: int) -> list[Seg]:
    """The segments that fit in ``room`` cells; the one that does not is cut with ``…`` and ends them."""
    out: list[Seg] = []
    for s in segs:
        text = truncate(s[0], 10 ** 6)
        n = cell_len(text)
        if n > room:
            if room > 0:
                out.append((truncate(text, room), *s[1:]))
            break
        out.append((text, *s[1:]))
        room -= n
    return out


def _next(values: Sequence[str], current: str) -> str:
    """The value one click or key press moves on to."""
    return values[(values.index(current) + 1) % len(values)] if current in values else values[0]


def _room(max_rows: int | None) -> int:
    return 10 ** 6 if max_rows is None else max_rows


def _round(v: float) -> int:
    """Round to the nearest whole number, a half going up (JavaScript's ``Math.round``)."""
    return math.floor(v + 0.5)


# ── top bar ──

def draw_top_bar(buf: Buffer, w: int, tab: int, n_live: int, clock: str, motion: Motion = REST) -> None:
    """Row 0: ``mntr``, the six tabs with ``tab`` (from 0) in the accent, ``n_live`` live and the clock.

    Each tab answers a click with ``tab:N``. Narrower than the mockup, the tabs move closer,
    then only the selected one keeps its name, then the count goes, then the clock.

    With ``motion``: at the opening the tabs wipe in from the left in 400 ms, and the count and
    the clock fade in after them. After a tab switch the accent moves from the tab that was left
    to the one that is on, in ``ACCENT_MS``.
    """
    bg = C["bg1"]
    buf.fill(0, 0, w, 1, bg)
    buf.put(2, 0, "mntr", C["fg0"], bg, bold=True)
    count: list[Seg] = [(str(n_live), C["fg0"], True), (" live", C["fg2"])]
    hour: list[Seg] = [(str(clock), C["fg0"], True)]
    for gap, named, space in _TOP_LAYOUTS:
        labels = [f"{i + 1} {name}" if named or i == tab else str(i + 1) for i, name in enumerate(TABS)]
        right = [] if space < 0 else hour if not space else [*count, (" " * space, None), *hour]
        start = w - 2 - _seg_len(right)
        if _TABS_X + sum(map(len, labels)) + gap * (len(labels) - 1) + 3 <= start:
            break
    turn = motion.switch(0, ACCENT_MS)                  # 1.0: the accent is where it belongs
    left = motion.st.switch_from if turn < 1.0 else None
    x = _TABS_X
    for i, name in enumerate(TABS):
        on = i == tab
        x0 = x
        digit, word = (C["accent"], C["accent"]) if on else (C["fg2"], C["fg1"])
        if turn < 1.0 and on:
            digit, word = mix(C["fg2"], digit, turn), mix(C["fg1"], word, turn)
        elif i == left:
            digit, word = mix(C["accent"], digit, turn), mix(C["accent"], word, turn)
        x = buf.put(x, 0, str(i + 1), digit, bg, bold=on)
        if named or on:
            x = buf.put(x, 0, " " + name, word, bg, bold=on)
        buf.hit(x0 - 1, 0, x - x0 + 2, 1, f"tab:{i}")
        x += gap
    buf.wipe(_TABS_X, 0, x - _TABS_X, 1, motion.opening(0, 400), bg)
    _segs(buf, start, 0, right, bg)
    buf.fade(start, 0, w - start, 1, motion.opening(200, 330), keep_bg=True)


# ── filter bar ──

def _chips_width(chips: Sequence[tuple[str, str]], cap: int) -> int:
    """Cells the chips take with their labels cut to ``cap``: `` kind: label × `` each, one cell apart."""
    return sum(cell_len(kind) + 6 + min(cell_len(label), cap) for kind, label in chips) + max(0, len(chips) - 1)


def _chip_cap(chips: Sequence[tuple[str, str]], room: int, least: int | None) -> int | None:
    """The longest the labels can be for the chips to fit in ``room``; ``None`` if they do not fit.

    ``least`` is the shortest a label may be cut to; ``None`` allows no cutting at all.
    """
    longest = max((cell_len(label) for _, label in chips), default=0)
    if _chips_width(chips, longest) <= room:
        return longest
    if least is not None:
        for cap in range(min(longest - 1, room), least - 1, -1):
            if _chips_width(chips, cap) <= room:
                return cap
    return None


def draw_filter_bar(buf: Buffer, w: int, harnesses: list[str], selected: str, range_: str, view: str | None,
                    chips: list[tuple[str, str]], metric: str | None) -> None:
    """Row 1: the harness filter, the chips of the other filters, and metric, range and bins.

    ``harnesses`` are the ones to offer after ``all``; ``selected`` is ``all`` or one of them,
    drawn in the accent. Harness colour is on the swatch only. ``chips`` are ``(kind, label)``,
    drawn as `` kind: label × `` on bg1; a click anywhere on one answers ``chip:kind``.
    ``view`` is ``daily`` or ``hourly``, or ``None`` on a tab with no bins; ``metric`` may be
    ``None`` to leave it out. The metric sits left of the range, so that the range and the
    bins stay where the mockup has them whatever the metric's length.

    Click targets: ``harness:H``, ``view:V``, and ``range:R`` and ``metric:M`` with the value
    that comes next. When the row is too narrow it drops, in order: the words ``metric`` and
    ``range``, a cell between harnesses, the bin that is not selected (the one left then
    switches on a click), then the names of the harnesses that are not selected (which gives
    the other bin its room back), then both. A long chip label is cut to 12 cells or more
    before a harness loses its name, and to 6 before a chip goes; chips that still do not fit
    are counted in a ``+N`` after the last one shown.
    """
    y = 1
    buf.claim(0, y, w, 1)
    selected = selected or "all"
    names = ["all"] + [h for h in harnesses if h != "all"]
    if selected not in names:
        names.append(selected)
    chips = [(truncate(kind, 24), truncate(label, 200)) for kind, label in chips]

    def left(gap: int, named: bool) -> tuple[list[tuple[int, str, int]], int]:
        spans, x = [], 2
        for h in names:
            width = 3 if h == "all" else 2 + cell_len(h) if named or h == selected else 1
            spans.append((x, h, width))
            x += width + gap
        return spans, x - gap

    def right(gap: int, labels: bool, both: bool) -> tuple[list[tuple], list[tuple[int, int, str]], int]:
        words: list[tuple] = []                     # (x, text, fg, bold)
        targets: list[tuple[int, int, str]] = []    # (x, width, action)
        end = w - 2                                 # the column the next word ends in

        def word(text: str, fg: str, bold: bool = False) -> int:
            x = end - cell_len(text) + 1
            words.append((x, text, fg, bold))
            return x

        x = end + 1
        if view:
            shown = ("hourly", "daily") if both else (view,)
            for name in shown:
                on = name == view
                x = word(name, C["accent"] if on else C["fg2"], on)
                goes = name if both else "daily" if name == "hourly" else "hourly"
                targets.append((x, cell_len(name), f"view:{goes}"))
                end = x - 2
            end = x - 1 - gap
        for label, value, action in (("range", range_, f"range:{_next(RANGES, range_)}"),
                                     ("metric", metric, f"metric:{_next(METRICS, metric or '')}")):
            if not value:
                continue
            last = end
            x = word(str(value), C["fg0"], True)
            if labels:
                end = x - 2
                x = word(label, C["fg2"])
            targets.append((x, last - x + 1, action))
            end = x - 1 - gap
        return words, targets, x

    layouts = [(*left(hgap, named), *right(sgap, labels, both)) for hgap, named, sgap, labels, both in _FILTER_LAYOUTS]
    pick = layouts[-1]
    for least, upto in ((None, 3), (_CHIP_KEEP, 3), (None, len(layouts)), (_CHIP_KEEP, len(layouts))):
        fits = [lay for lay in layouts[:upto] if lay[1] + 3 <= lay[4]
                and (not chips or _chip_cap(chips, lay[4] - lay[1] - 6, least) is not None)]
        if fits:
            pick = fits[0]
            break
    spans, left_end, words, targets, right_start = pick

    for x, h, width in spans:
        if x + width > right_start - 2:
            break
        on = h == selected
        ink = C["accent"] if on else C["fg2"]
        if h == "all":
            buf.put(x, y, h, ink, bold=on)
        else:
            buf.set(x, y, "█", harness_color(h))
            if width > 1:
                buf.put(x + 2, y, h, ink, bold=on)
        buf.hit(x, y, width, 1, f"harness:{h}")

    room = right_start - left_end - 6           # four cells after the harnesses, two before the settings
    shown, more = chips, ""
    cap = _chip_cap(shown, room, _CHIP_LEAST) if shown else None
    while shown and cap is None:
        shown = shown[:-1]
        more = f"+{len(chips) - len(shown)}"
        cap = _chip_cap(shown, room - len(more) - 1, _CHIP_LEAST) if shown else None
    if chips and not shown:
        more = f"{len(chips)} filter{'s' if len(chips) > 1 else ''}"
        more = more if len(more) + 1 <= room else ""
    x = left_end + 4
    bg = C["bg1"]
    for kind, label in shown:
        x0 = x
        x = buf.put(x, y, f" {kind}: ", C["fg2"], bg)
        x = buf.put(x, y, label, C["fg0"], bg, maxw=cap)
        x = buf.put(x, y, " × ", C["fg2"], bg)
        buf.hit(x0, y, x - x0, 1, f"chip:{kind}")
        x += 1
    if more:
        buf.put(x if shown else x + 1, y, more, C["fg2"])

    for x, text, fg, bold in words:
        buf.put(x, y, text, fg, bold=bold)
    for x, width, action in targets:
        buf.hit(x, y, width, 1, action)


# ── key bar ──

def key_items(tab: int, filtered: bool = False, calendar: bool = True) -> list[tuple[str, str]]:
    """The keys the key bar lists on ``tab`` (from 0), as ``(key, what it does)``, in order.

    ``calendar`` says whether the dashboard shows its calendar; without it there is no day to inspect.
    """
    own = [it for it in TAB_KEYS.get(tab, ()) if calendar or it != _DAY_KEY]
    return [*_GENERAL_KEYS, *own, *((_CLEAR_KEY,) if filtered else ()), _HELP_KEY, _QUIT_KEY]


def _fit_keys(tab: int, filtered: bool, room: int, calendar: bool = True) -> tuple[list[tuple[str, str]], int, bool]:
    """The keys to list in ``room`` cells, the cells between them, and whether they fit.

    The space between keys goes first, from four cells down to two. Then keys go, as help
    lists them all: the general ones, the tab's own from the last, ``c``, ``q``. Help stays.
    """
    items = key_items(tab, filtered, calendar)

    def width(gap: int) -> int:
        return sum(cell_len(k) + 1 + cell_len(label) for k, label in items) + gap * (len(items) - 1)

    for gap in (4, 3, 2):
        if width(gap) <= room:
            return items, gap, True
    for gone in (*reversed(_GENERAL_KEYS), *reversed(TAB_KEYS.get(tab, ())), _CLEAR_KEY, _QUIT_KEY):
        items = [it for it in items if it != gone]
        if width(2) <= room:
            break
    return items, 2, width(2) <= room


def draw_key_bar(buf: Buffer, w: int, y: int, tab: int, tokens_per_min: float | None,
                 input_line: InputLine | None = None, hint: str = "", *, filtered: bool = False,
                 calendar: bool = True) -> None:
    """Row ``y``: the keys of ``tab`` and tokens per minute, or the open ``input_line`` and its ``hint``.

    ``tokens_per_min`` is the rate of the live sessions, ``0 tokens/min`` when they are idle, or
    ``None`` when there are none: ``nothing running``. ``filtered`` adds ``c clear filters``,
    for when a chip or a search is on; ``calendar=False`` leaves out ``inspect a day``, for a
    dashboard with no calendar on screen. With an input
    open the row shows its prompt, its text and the cursor as one reversed cell, and ``hint``
    at the right; a part of the hint (they are split by `` · ``) that starts with ``enter``,
    ``esc`` or ``tab`` gets that word drawn as a key.
    """
    bg = C["bg1"]
    buf.fill(0, y, w, 1, bg)
    if input_line is not None:
        _draw_input(buf, w, y, input_line, hint)
        return
    tail: list[Seg] = ([("nothing running", C["fg2"])] if tokens_per_min is None
                       else [(fmt_tokens(max(0.0, tokens_per_min)), C["fg1"]), (" tokens/min", C["fg2"])])
    items, gap, fits = _fit_keys(tab, filtered, w - 7 - _seg_len(tail), calendar)   # 2 before, 3 between, 2 after
    if not fits:                                                           # not even help beside the rate
        tail = []
        items, gap, _ = _fit_keys(tab, filtered, w - 4, calendar)
    x = 2
    for key, label in items:
        x = buf.put(x, y, key, C["fg0"], bg, bold=True)
        x = buf.put(x, y, " " + label, C["fg2"], bg) + gap
    _segs(buf, w - 2 - _seg_len(tail), y, tail, bg)


def _hint_segs(hint: str) -> list[Seg]:
    segs: list[Seg] = []
    for i, part in enumerate(hint.split(" · ") if hint else ()):
        if i:
            segs.append((" · ", C["fg2"]))
        key, space, rest = part.partition(" ")
        if key in _HINT_KEYS and rest:
            segs += [(key, C["fg0"], True), (space + rest, C["fg2"])]
        else:
            segs.append((part, C["fg2"]))
    return segs


def _draw_input(buf: Buffer, w: int, y: int, line: InputLine, hint: str) -> None:
    """The prompt in the label colour, the text in fg0, the cursor reversed; the hint at the right.

    The text keeps room for itself (24 cells, or less if it is shorter) before the hint gets
    any, and a hint too long is cut. Text too long for its room scrolls so that the cursor
    stays in view, with ``…`` at each end where there is more.
    """
    bg, ink = C["bg1"], C["fg0"]
    prompt = truncate(line.prompt.rstrip(), max(1, w // 2))
    x0 = buf.put(2, y, prompt, C["fg2"], bg) + 1 if prompt else 2
    widths = [get_character_cell_size(ch) for ch in line.text]
    chars = [ch for ch, cw in zip(line.text, widths) if cw > 0]
    at = sum(cw > 0 for cw in widths[:line.cursor])         # the cursor, counted in the characters drawn
    widths = [cw for cw in widths if cw > 0]
    n = len(chars)

    segs = _clip_segs(_hint_segs(hint), w - 4 - x0 - min(sum(widths) + 1, 24))
    length = _seg_len(segs)
    if length < 4:
        segs, length = [], 0
    _segs(buf, w - 2 - length, y, segs, bg)
    room = (w - 4 - length if length else w - 2) - x0
    if room < 1:
        return

    here = widths[at] if at < n else 1                      # the cursor's own cell or two
    after = 1 if at < n - 1 else 0                          # a cell for the … when text follows the cursor
    start = 0
    while start < at and (1 if start else 0) + sum(widths[start:at]) + here + after > room:
        start += 1
    used = (1 if start else 0) + sum(widths[start:at])
    end = at
    while end < n and used + widths[end] + (1 if end < n - 1 else 0) <= room:
        used += widths[end]
        end += 1
    x = x0
    if start:
        x = buf.put(x, y, "…", C["fg2"], bg)
    for i in range(start, end):
        buf.set(x, y, chars[i], bg if i == at else ink, ink if i == at else bg)
        x += widths[i]
    if at == n and used + 1 <= room:
        buf.set(x, y, " ", bg, ink)
    elif end < n and x < x0 + room:
        buf.put(x, y, "…", C["fg2"], bg)


# ── live ──

def draw_live(buf: Buffer, x: int, y: int, w: int, live: list[dict], *, harness: str | None = None,
              last: str | None = None, now: float | None = None, max_rows: int | None = None) -> int:
    """The live sessions (rows of ``Query.live``), newest first: three rows each and one empty between.

    A session is its harness swatch, its project in bold and its harness's name; its title;
    and its latest step. Collectors that report a step put ``tool`` and ``arg`` in the
    session's ``live`` dict (a ``tool`` of ``←`` is an answer: only ``arg`` is drawn);
    without one the row shows the model, the session's tokens and how long ago it last
    wrote. Harness colour is on the swatch only.

    A session of a linked device (``device`` and ``device_name``) has that device's name
    before the harness's, ``win-desk · claude``, where the column has room for it.

    Three sessions are listed, or as many as ``max_rows`` has room for; the rule says how
    many run. With none running the section says so, for ``harness`` if that filter is on,
    and names the ``last`` session's title. Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    n = len(live)
    if not n:
        rule(buf, x, y, w, "live", "quiet")
        rows = 1
        if room >= 3:
            where = f" in {harness}" if harness and harness != "all" else ""
            buf.put(x, y + 2, "nothing running" + where, C["fg1"], maxw=w)
            rows = 3
            if last and room >= 4:
                buf.put(x, y + 3, "last: " + truncate(last, max(0, w - 6)), C["fg2"], maxw=w)
                rows = 4
        buf.claim(x, y, w, rows)
        return rows
    shown = live[:3 if max_rows is None else max(0, (room - 1) // 4)]
    rule(buf, x, y, w, "live", f"{n} running" if len(shown) in (0, n) else f"{len(shown)} of {n} running")
    now = time.time() if now is None else now
    for i, s in enumerate(shown):
        _live_session(buf, x, y + 2 + i * 4, w, s, now)
    rows = 1 + 4 * len(shown) if shown else 1
    buf.claim(x, y, w, rows)
    return rows


def _live_session(buf: Buffer, x: int, y: int, w: int, s: dict, now: float) -> None:
    info = s.get("live") or {}
    h = s.get("harness") or info.get("harness")
    buf.set(x, y, "█", harness_color(h))
    hx = buf.put_right(x + w - 1, y, str(h or ""), C["fg2"], maxw=max(0, min(12, w - 3)))
    device = str(s.get("device_name") or s.get("device") or "") if s.get("device") else ""
    room = hx - 4 - (x + 2 + _PROJECT_KEEP)                 # for the name, with the project's share left
    if device and room >= 3:                                # a session of a linked device says which
        buf.set(hx - 2, y, "·", C["fg2"])
        hx = buf.put_right(hx - 4, y, device, C["fg1"], maxw=min(_DEVICE_W, room))
    buf.put(x + 2, y, short_project(s.get("project")), C["fg0"], bold=True, maxw=max(0, min(24, hx - x - 3)))
    title = s.get("title") or info.get("name") or s.get("first_prompt") or "untitled"
    buf.put(x + 2, y + 1, title, C["fg1"], maxw=max(0, w - 2))

    tool, arg = info.get("tool"), info.get("arg")
    if tool == "←":
        step: list[Seg] = [(str(arg or ""), C["fg2"])]
    elif tool:
        step = [(str(tool), _STEP_INK, True), (f" {arg}" if arg else "", C["fg2"])]
    else:
        models = s.get("models") or []
        model = short_model((models[0].get("model") if models else None) or s.get("model"))
        facts = []
        if s.get("tokens"):
            facts.append(f"{fmt_tokens(s['tokens'])} tokens")
        if s.get("updated"):
            facts.append(f"{fmt_ago(s['updated'], now)} ago")
        words = " · ".join(facts) or ("" if model else "no usage yet")
        step = [(model, _STEP_INK, True), ((" " if model and words else "") + words, C["fg2"])]
    buf.set(x + 2, y + 2, "└", C["rule"])
    _segs(buf, x + 4, y + 2, _clip_segs(step, w - 4))


# ── quotas ──

def quota_color(used_pct: float) -> str:
    """The colour of a quota bar: plain below 75%, warn from 75%, over from 90%."""
    return C["over"] if used_pct >= 90 else C["warn"] if used_pct >= 75 else C["fg2"]


def window_words(name: str | None) -> tuple[str, str]:
    """A quota window's name as the rows write it and as the headline does: ``("wk", "weekly")``.

    Collectors name windows ``5h window``, ``daily``, ``weekly``, ``30d window``, or a model
    group and a window, ``Gemini · weekly``. Names are written in lower case, like the
    harnesses; a name that is none of these is kept as it is.
    """
    text = " ".join(str(name or "").lower().replace(" and ", "+").split())
    if not text:
        return "–", "–"
    group, _, window = text.rpartition(" · ")
    span = _SPAN.match(window)
    if span:
        short, long = span[1] + span[2], f"{span[1]}-{'hour' if span[2] == 'h' else 'day'}"
    elif window in _NAMED:
        short, long = _NAMED[window]
    else:
        short = long = window.removesuffix(" window")
    return (f"{group} {short}", f"{group} {long}") if group else (short, long)


def reset_words(resets_at: float | None, now: float) -> str:
    """When a window resets, counted from ``now``: ``resets in 12m``, ``in 3h``, ``monday``, ``in 9d``.

    A weekday is named from a day to six days ahead, where it cannot be taken for today.
    Empty when the time is unknown or already past.
    """
    try:
        left = float(resets_at) - now
    except (TypeError, ValueError):
        return ""
    if not resets_at or not 0 < left < 1e10:
        return ""
    if left < 3600:
        return f"resets in {max(1, int(left // 60))}m"
    if left < 86400:
        return f"resets in {int(left // 3600)}h"
    if left < 6 * 86400:
        return "resets " + _DAYS[datetime.fromtimestamp(float(resets_at)).weekday()]
    return f"resets in {int(left // 86400)}d"


def _used(q: dict) -> float:
    try:
        v = float(q.get("used_pct") or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, v) if v == v else 0.0


def _pct(q: dict) -> str:
    return f"{min(999, _round(_used(q)))}%"


def _half_bar(buf: Buffer, x: int, y: int, w: int, frac: float, fg: str, track: str) -> None:
    """A bar in lower half blocks with a half-cell tip; the empty part is drawn the same way in ``track``."""
    total = min(w * 2, max(0, _round(frac * w * 2)))
    for i in range(w):
        v = min(2, max(0, total - i * 2))
        buf.set(x + i, y, "▖" if v == 1 else "▄", fg if v else track)


def draw_quotas(buf: Buffer, x: int, y: int, w: int, quotas: list[dict], *, harness: str | None = None,
                now: float | None = None, max_rows: int | None = None) -> int:
    """The quota windows (``{account, window, used_pct, resets_at}``): a headline, then a bar per window.

    The headline is the single highest window: its percentage, account and window, and when
    it resets (left out when the names need the room). Below it the accounts, the fullest
    first, each with one row per window: the account's name on its first row, the window, a
    bar and the percentage. A bar is fg2 below 75%, warn from 75%, over from 90%. The window
    column is as wide as its longest name, up to 14 cells, and the bars take what is left.

    With no windows the section says so; ``harness`` is the harness filter, to name it.
    ``max_rows`` caps the rows: accounts that do not fit are counted in a last line.
    Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    rule(buf, x, y, w, "quotas")
    if room < 3:
        buf.claim(x, y, w, 1)
        return 1
    if not quotas:
        named = harness and harness != "all"
        buf.put(x, y + 2, "no quota windows", C["fg1"], maxw=w)
        if room >= 4:
            buf.put(x, y + 3, f"{harness} is billed per token" if named else "no account here reports a limit",
                    C["fg2"], maxw=w)
        rows = min(4, room)
        buf.claim(x, y, w, rows)
        return rows
    now = time.time() if now is None else now

    hot = max(quotas, key=_used)
    e = buf.put(x, y + 2, _pct(hot), C["fg0"], bold=True) + 2
    width = x + w - e
    account = truncate(hot.get("account") or "–", 200)
    window = " · " + window_words(hot.get("window"))[1]
    reset = reset_words(hot.get("resets_at"), now)
    keep = width - cell_len(window)                         # what is left for the account's name
    if reset and min(cell_len(account), 12) + 2 + len(reset) <= keep:
        keep -= 2 + len(reset)
    else:
        reset = ""
    words = truncate(account, keep) + window if keep >= min(cell_len(account), 4) else account + window
    e = buf.put(e, y + 2, words, C["fg1"], maxw=max(0, width))
    if reset:
        buf.put(e + 2, y + 2, reset, C["fg2"])

    groups: dict[str, list[dict]] = {}
    for q in quotas:
        groups.setdefault(str(q.get("account") or "–"), []).append(q)
    accounts = sorted(groups.items(), key=lambda kv: -max(map(_used, kv[1])))

    def rows_for(k: int) -> int:
        return 4 + sum(len(qs) for _, qs in accounts[:k]) + k - 1 + (2 if k < len(accounts) else 0)

    k = next((k for k in range(len(accounts), 0, -1) if rows_for(k) <= room), 0)
    if not k:
        buf.claim(x, y, w, 3)
        return 3
    shorts = {id(q): window_words(q.get("window"))[0] for _, qs in accounts[:k] for q in qs}
    wc = max(3, min(max(map(cell_len, shorts.values())), _WINDOW_MAX, w - 28))  # w - 28 leaves the bar ten cells
    bx = x + _NAME_W + 1 + wc + 1
    bw = w - (_NAME_W + 1 + wc + 1) - 5
    ry = y + 4
    for name, qs in accounts[:k]:
        buf.put(x, ry, name, C["fg1"], maxw=min(_NAME_W, w))
        for q in qs:
            u = _used(q)
            buf.put(x + _NAME_W + 1, ry, shorts[id(q)], C["fg2"], maxw=max(0, min(wc, w - _NAME_W - 6)))
            if bw > 0:
                _half_bar(buf, bx, ry, bw, u / 100, quota_color(u), C["bg2"])
            buf.put_right(x + w - 1, ry, _pct(q), C["fg1"])
            ry += 1
        ry += 1
    if k < len(accounts):
        buf.put(x, ry, f"and {len(accounts) - k} more", C["fg2"], maxw=w)
    rows = rows_for(k)
    buf.claim(x, y, w, rows)
    return rows


# ── sync ──

def draw_sync(buf: Buffer, x: int, y: int, w: int, devices: list[dict], demo: bool, *, selected: str | None = None,
              syncing: bool = False, max_rows: int | None = None) -> int:
    """The devices (``{name, state, ago}``, this one first): a line each, then where they sync.

    A line is the name, the state and how long ago the device was pulled from. The state is
    fg1, and warn when it is ``unreachable``. A device that is here or synced has its name
    in fg0, the others in fg1; this device's is bold; the one whose id is ``selected`` (the
    device filter) is in the accent. A click on a line answers ``device:ID``.

    Linked to other devices, the rule says ``in sync`` (or how many are unreachable, or
    ``syncing`` while a pull runs) and the section ends ``tailnet · pulled every 30 s``.
    With this device alone it ends with how to link, except in the ``demo``, whose devices
    are made up. ``max_rows`` caps the rows: devices that do not fit are counted in a last
    line. Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    peers = [d for d in devices if d.get("state") != "this device"]
    lost = sum(d.get("state") == "unreachable" for d in peers)
    note: str | list[Seg] | None = None
    foot: list[Seg] = []
    if peers:
        note = f"{lost} unreachable" if lost else "in sync"
        foot = [("tailnet · pulled every 30 s", C["fg2"])]
    elif not demo:
        foot = [("not linked · run ", C["fg2"]), ("mntr link", C["fg1"]), (" to add devices", C["fg2"])]
    rule(buf, x, y, w, "sync", [("syncing", C["fg0"], True)] if syncing else note)
    if room < 3:
        buf.claim(x, y, w, 1)
        return 1

    lines = room - 2 - (2 if foot and devices else 0)       # rows for devices, between the rule and the footer
    if devices and lines < 1:                               # a device before the footer
        foot, lines = [], room - 2
    shown, more = devices, 0
    if len(devices) > lines:
        shown = devices[:max(1, lines - 1)]
        more = len(devices) - len(shown) if lines > 1 else 0
    ry = y + 2
    for d in shown:
        state = str(d.get("state") or "")
        ident = str(d.get("id", d.get("name") or ""))
        on = selected is not None and selected == ident
        ink = C["accent"] if on else C["fg0"] if state in ("this device", "synced") else C["fg1"]
        buf.put(x, ry, d.get("name") or ident, ink, bold=on or state == "this device", maxw=min(_DEVICE_W, w))
        ax = buf.put_right(x + w - 1, ry, str(d.get("ago") or ""), C["fg2"], maxw=max(0, min(8, w - _DEVICE_W - 1)))
        buf.put(x + _DEVICE_W + 1, ry, state, C["warn"] if state == "unreachable" else C["fg1"],
                maxw=max(0, ax - x - _DEVICE_W - 2))
        buf.hit(x, ry, w, 1, f"device:{ident}")
        ry += 1
    if more:
        buf.put(x, ry, f"and {more} more", C["fg2"], maxw=w)
        ry += 1
    if foot:
        ry += 1 if devices else 0
        _segs(buf, x, ry, _clip_segs(foot, w))
        ry += 1
    buf.claim(x, y, w, ry - y)
    return ry - y
