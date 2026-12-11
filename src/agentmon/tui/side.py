"""The chrome and the side column: top bar, filter bar, key bar, and live, quotas, devices.

The three bars are one row each and take the whole width. The top bar (row 0, on bg1) has
the logo, the six tabs, the count of live sessions and the clock. The filter bar (row 1)
has the device scope and the harness filter on the left, then one chip per other filter, and
the range, the bins and the metric on the right. The key bar (any row, on bg1) lists the keys
of the current tab and ends in tokens per minute and the motion setting; while an
``InputLine`` is open it shows that instead, with a hint on the right.

The side column has no panels: a rule over each section, grouping by spacing. Each of
``draw_live``, ``draw_quotas`` and ``draw_device_panel`` draws from (x, y) in a column ``w``
wide, claims the rows it used and returns how many that was. ``max_rows`` caps them: a section
then lists what fits and says how much it left out.

All three are device first when other devices are linked: the live sessions stand under the
device they run on, the quota bars say in two tones how much of a window this machine used
and how much came from elsewhere, and the devices have a ring, a row each and the state of
the pull. With this device alone there is nothing to group by, and they are the plain lists
they were: no device header, one tone, no ring.

Click targets say what a click sets: ``tab:N`` (N from 0), ``harness:H``, ``view:V``,
``range:R`` and ``metric:M`` (R and M are the next value, as one click moves on by one),
``chip:KIND`` (remove that filter) and ``device:ID`` (toggle the device filter).

A bar too narrow for everything gives up, in order: the space between items, the labels and
names that colour or position already carry, then whole items. A name is never cut in a
bar; in the side column a long name ends in ``…`` at the edge of its own column.

Ported from mockups/v4/r6-fish/index.html: topBar, filterBar, keyHints (lines 768-816),
drawLive, quotaColor, resetWords, halfBar, drawQuotas and drawSync (1124-1195); and from
mockups/v4/r7-motion/index.html: the devices in filterBar, keyHints, DEVTONE, drawLive,
halfBar2, quotaTones, drawQuotas and drawDevs (lines 995-1038, 657-658, 1404-1525). Not in the
mockups: the chips, the metric, the input line, the state of a device that is not linked,
quotas whose split is not known, and everything about narrow widths and one device alone.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Sequence
from datetime import datetime

from rich.cells import cell_len, get_character_cell_size

from ..query import fmt_ago, fmt_approx, fmt_tokens, short_project
from .cells import Buffer, rule, truncate
from .inputline import InputLine
from .modelchart import short_model
from .motion import ACCENT_MS, REST, Motion, in_time
from .palette import C, harness_color, mix
from .ring import draw_ring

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
_DEVICE_KEY = ("v", "device")               # listed after the tabs when there is more than one device
_REPLAY_KEY = ("r", "replay")               # listed before help when the bar says how motion is set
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
_GROUPS = {1: "only on other devices", 2: "not used in this range"}     # the quota groups after the device's own
_HEAD_LEAD_MS = 20                          # a quota group's line starts to fade in this long before its first bar grows
_WINDOW_MAX = 14                            # the widest the window column gets
_DEVICE_W = 12                              # a device's name in the device rows, the filter bar and a live session's line
_DEVICE_STEPS = (0.0, 0.42, 0.68)           # how far each device's tone goes from fg1 toward the ground
ELSEWHERE = 0.62                            # the dim part of a two-tone quota bar: its colour this far toward the track
ACCOUNT_WIDE = 0.35                         # a bar whose split is not known, among bars that have one: neither of their tones
RING_PX = 8.0                               # the devices' ring: its outer radius in octant pixels. None is drawn smaller
_RING_INNER = 4.0
_RING_W, _RING_H = 8, 4                     # its box in cells
_PANEL_INSET = 10                           # the device rows start this far in, beside the ring
PULL_MS = 600                               # the dash of a pull under way crosses the devices' rule in this time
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


def device_tones(n: int, lit: int | None = None) -> list[str]:
    """A tone for each of ``n`` devices, this machine first: three steps of the neutral grey, the
    first the brightest. No hue is free: a harness colour means that harness. Past the third,
    devices keep the third step. With ``lit``, the index of the one device in scope, that one
    alone is fg1 and the others drop to bg3."""
    if lit is not None:
        return [C["fg1"] if i == lit else C["bg3"] for i in range(n)]
    return [mix(C["fg1"], C["bg0"], _DEVICE_STEPS[min(i, len(_DEVICE_STEPS) - 1)]) for i in range(n)]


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
                    chips: list[tuple[str, str]], metric: str | None, *,
                    devices: Sequence[tuple[str, str]] | None = None, device: str = "all") -> None:
    """Row 1: the device scope, the harness filter, the chips of the other filters, and metric, range and bins.

    ``harnesses`` are the ones to offer after ``all``; ``selected`` is ``all`` or one of them,
    drawn in the accent. Harness colour is on the swatch only. ``chips`` are ``(kind, label)``,
    drawn as `` kind: label × `` on bg1; a click anywhere on one answers ``chip:kind``.
    ``view`` is ``daily`` or ``hourly``, or ``None`` on a tab with no bins; ``metric`` may be
    ``None`` to leave it out. The metric sits left of the range, so that the range and the
    bins stay where the mockup has them whatever the metric's length.

    ``devices`` are ``(id, name)``, this machine first, and ``device`` the one in scope, or
    ``all``. With two or more the devices come first: ``all devices █ mac-mini █ win-desk │``,
    each with its tone (``device_tones``), the one in scope in the accent, and ``all`` of the
    harnesses reads ``all harnesses``. A device chip is then left out: the row says it. With
    one device, or none given, the row starts with the harnesses.

    Click targets: ``device:ID`` (``device:all`` for all of them), ``harness:H``, ``view:V``,
    and ``range:R`` and ``metric:M`` with the value that comes next. When the row is too narrow
    it drops, in order: the words ``metric`` and
    ``range``, a cell between harnesses, the bin that is not selected (the one left then
    switches on a click), then the names of the harnesses that are not selected (which gives
    the other bin its room back), then both. A long chip label is cut to 12 cells or more
    before a harness loses its name, and to 6 before a chip goes; chips that still do not fit
    are counted in a ``+N`` after the last one shown. If the devices still do not fit, the
    ones out of scope lose their names, and then the devices go: the scope is a chip again.
    """
    y = 1
    buf.claim(0, y, w, 1)
    selected = selected or "all"
    names = ["all"] + [h for h in harnesses if h != "all"]
    if selected not in names:
        names.append(selected)
    chips = [(truncate(kind, 24), truncate(label, 200)) for kind, label in chips]
    scope = [("all", "all devices"), *((str(i), truncate(n or i or "this device", _DEVICE_W)) for i, n in devices or ())]

    def lead(gap: int, mode: int) -> tuple[list[tuple[int, str, str, int]], int]:
        """The devices as (x, id, name, width), and where the harnesses start. Mode 0: no devices;
        1: all named; 2: only the one in scope."""
        spans, x = [], 2
        if not mode:
            return spans, x
        for i, (ident, name) in enumerate(scope):
            width = cell_len(name) if not i else 2 + cell_len(name) if mode == 1 or ident == device else 1
            spans.append((x, ident, name, width))
            x += width + gap
        return spans, x + gap + 1               # the divider, and as far again to the harnesses

    def left(gap: int, named: bool, x: int = 2, wide: bool = False) -> tuple[list[tuple[int, str, int]], int]:
        spans = []
        for h in names:
            width = (13 if wide else 3) if h == "all" else 2 + cell_len(h) if named or h == selected else 1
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

    pick = None
    for mode in ((1, 2, 0) if len(scope) > 2 else (0,)):
        held = [c for c in chips if c[0] != "device"] if mode else chips
        layouts = []
        for hgap, named, sgap, labels, both in _FILTER_LAYOUTS:
            dspans, start = lead(hgap, mode)
            layouts.append((*left(hgap, named, start, bool(mode) and named), *right(sgap, labels, both), dspans))
        for least, upto in ((None, 3), (_CHIP_KEEP, 3), (None, len(layouts)), (_CHIP_KEEP, len(layouts))):
            fits = [lay for lay in layouts[:upto] if lay[1] + 3 <= lay[4]
                    and (not held or _chip_cap(held, lay[4] - lay[1] - 6, least) is not None)]
            if fits:
                pick = fits[0]
                break
        if pick is not None:
            chips = held
            break
    spans, left_end, words, targets, right_start, dspans = pick or layouts[-1]  # the last: no devices, the least of all

    tones = device_tones(len(scope) - 1)
    for i, (x, ident, name, width) in enumerate(dspans):
        on = ident == device
        ink = C["accent"] if on else C["fg2"]
        if not i:
            buf.put(x, y, name, ink, bold=on)
        else:
            buf.set(x, y, "█", tones[i - 1])
            if width > 1:
                buf.put(x + 2, y, name, ink, bold=on)
        buf.hit(x, y, width, 1, f"device:{ident}")
    if dspans:                                  # the divider: halfway between the last device and the harnesses
        buf.set((dspans[-1][0] + dspans[-1][3] + spans[0][0] - 1) // 2, y, "│", C["rule"])

    for x, h, width in spans:
        if x + width > right_start - 2:
            break
        on = h == selected
        ink = C["accent"] if on else C["fg2"]
        if h == "all":
            buf.put(x, y, "all harnesses" if width > 3 else h, ink, bold=on)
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

def key_items(tab: int, filtered: bool = False, calendar: bool = True, *, devices: bool = False,
              replay: bool = False) -> list[tuple[str, str]]:
    """The keys the key bar lists on ``tab`` (from 0), as ``(key, what it does)``, in order.

    ``calendar`` says whether the dashboard shows its calendar; without it there is no day to
    inspect. ``devices`` says there is more than one device: ``v device`` then follows the
    tabs, on every tab. ``replay`` adds ``r replay`` before help.
    """
    general = [_GENERAL_KEYS[0], *((_DEVICE_KEY,) if devices else ()), *_GENERAL_KEYS[1:]]
    own = [it for it in TAB_KEYS.get(tab, ()) if (calendar or it != _DAY_KEY) and it not in general]
    return [*general, *own, *((_CLEAR_KEY,) if filtered else ()), *((_REPLAY_KEY,) if replay else ()),
            _HELP_KEY, _QUIT_KEY]


def _fit_keys(tab: int, filtered: bool, room: int, calendar: bool = True, devices: bool = False,
              replay: bool = False) -> tuple[list[tuple[str, str]], int, bool]:
    """The keys to list in ``room`` cells, the cells between them, and whether they fit.

    The space between keys goes first, from four cells down to two. Then keys go, as help
    lists them all: ``r``, the general ones, the tab's own from the last, ``c``, ``q``. Help stays.
    """
    items = key_items(tab, filtered, calendar, devices=devices, replay=replay)

    def width(gap: int) -> int:
        return sum(cell_len(k) + 1 + cell_len(label) for k, label in items) + gap * (len(items) - 1)

    for gap in (4, 3, 2):
        if width(gap) <= room:
            return items, gap, True
    for gone in (_REPLAY_KEY, *reversed(_GENERAL_KEYS[1:]), _DEVICE_KEY, _GENERAL_KEYS[0],
                 *reversed(TAB_KEYS.get(tab, ())), _CLEAR_KEY, _QUIT_KEY):
        items = [it for it in items if it != gone]
        if width(2) <= room:
            break
    return items, 2, width(2) <= room


def draw_key_bar(buf: Buffer, w: int, y: int, tab: int, tokens_per_min: float | None,
                 input_line: InputLine | None = None, hint: str = "", *, filtered: bool = False,
                 calendar: bool = True, devices: bool = False, motion: str | None = None) -> None:
    """Row ``y``: the keys of ``tab`` and tokens per minute, or the open ``input_line`` and its ``hint``.

    ``tokens_per_min`` is the rate of the live sessions, ``0 tokens/min`` when they are idle, or
    ``None`` when there are none: ``nothing running``. ``filtered`` adds ``c clear filters``,
    for when a chip or a search is on; ``calendar=False`` leaves out ``inspect a day``, for a
    dashboard with no calendar on screen. ``devices`` adds ``v device``, for when there is more
    than one. ``motion`` is how motion is set, ``full`` or ``still``: the row then lists
    ``r replay`` and ends in ``motion full``, which goes first when the row is too narrow.
    With an input
    open the row shows its prompt, its text and the cursor as one reversed cell, and ``hint``
    at the right; a part of the hint (they are split by `` · ``) that starts with ``enter``,
    ``esc`` or ``tab`` gets that word drawn as a key.
    """
    bg = C["bg1"]
    buf.fill(0, y, w, 1, bg)
    if input_line is not None:
        _draw_input(buf, w, y, input_line, hint)
        return
    rate: list[Seg] = ([("nothing running", C["fg2"])] if tokens_per_min is None
                       else [(fmt_tokens(max(0.0, tokens_per_min)), C["fg1"]), (" tokens/min", C["fg2"])])
    setting: list[Seg] = [("   motion ", C["fg2"]), (str(motion), C["fg1"])] if motion else []
    replay = bool(motion)
    every = len(key_items(tab, filtered, calendar, devices=devices, replay=replay))
    for tail in ([*rate, *setting], rate) if setting else (rate,):     # the setting goes before any key does
        items, gap, fits = _fit_keys(tab, filtered, w - 7 - _seg_len(tail), calendar, devices, replay)  # 2 before, 3 between, 2 after
        if fits and len(items) == every:
            break
    if not fits:                                                           # not even help beside the rate
        tail = []
        items, gap, _ = _fit_keys(tab, filtered, w - 4, calendar, devices, replay)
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
              last: str | None = None, now: float | None = None, max_rows: int | None = None,
              devices: Sequence[dict] | None = None, device: str | None = None,
              accounts: dict[str, str] | None = None, chips: dict[str, str] | None = None,
              motion: Motion = REST) -> int:
    """The live sessions (rows of ``Query.live``), newest first: three rows each and one empty between.

    A session is its harness swatch, its project in bold and its harness's name; its title;
    and its latest step. Collectors that report a step put ``tool`` and ``arg`` in the
    session's ``live`` dict (a ``tool`` of ``←`` is an answer: only ``arg`` is drawn);
    without one the row shows the model, the session's tokens and how long ago it last
    wrote. Harness colour is on the swatch only.

    ``accounts`` gives what to call an account, by its key: a session then says its account
    before its harness, ``work · claude``, unless the name is the harness's own.

    ``devices`` are the view model's (``id``, ``name``, ``is_self``, ``state_text``), this
    machine first. With two or more the sessions stand under the device they run on, each
    device with a line of its own: its name, ``this machine`` or how long ago it was pulled,
    and how many run there, or what a pull that just landed brought (``chips``, by device id:
    ``+340K``). With one device, or none given, the list is flat, and a session of a linked
    device (``device`` and ``device_name``) has that device's name before the harness's,
    ``win-desk · claude``, where the column has room for it.

    Three sessions are listed, or as many as ``max_rows`` has room for; the rule says how
    many run. With none running the section says so, for ``harness`` if that filter is on
    and on ``device`` (its name) if that one is, and names the ``last`` session's title.
    With ``motion`` the rule draws itself and the groups fade in, one after the other.
    Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    n = len(live)
    if not n:
        rule(buf, x, y, w, "live", "quiet", motion.rule())
        rows = 1
        if room >= 3:
            where = (f" in {harness}" if harness and harness != "all" else "") + (f" on {device}" if device else "")
            buf.put(x, y + 2, "nothing running" + where, C["fg1"], maxw=w)
            rows = 3
            if last and room >= 4:
                buf.put(x, y + 3, "last: " + truncate(last, max(0, w - 6)), C["fg2"], maxw=w)
                rows = 4
            buf.fade(x, y + 2, w, rows - 2, motion.entrance(200, 320))
        buf.claim(x, y, w, rows)
        return rows
    now = time.time() if now is None else now
    accounts = accounts or {}
    if devices is not None and len(devices) > 1:
        return _live_by_device(buf, x, y, w, live, devices, room, 3 if max_rows is None else n, now, accounts,
                               chips or {}, motion)
    shown = live[:3 if max_rows is None else max(0, (room - 1) // 4)]
    rule(buf, x, y, w, "live", f"{n} running" if len(shown) in (0, n) else f"{len(shown)} of {n} running",
         motion.rule())
    for i, s in enumerate(shown):
        _live_session(buf, x, y + 2 + i * 4, w, s, now, account=accounts.get(str(s.get("account") or "")))
    rows = 1 + 4 * len(shown) if shown else 1
    buf.fade(x, y + 2, w, rows - 2, motion.entrance(200, 320))
    buf.claim(x, y, w, rows)
    return rows


def _live_by_device(buf: Buffer, x: int, y: int, w: int, live: list[dict], devices: Sequence[dict], room: int,
                    most: int, now: float, accounts: dict[str, str], chips: dict[str, str], motion: Motion) -> int:
    """The live sessions under the device they run on, the devices in their order; returns the rows used.

    A device with nothing running is not listed. Each of the others gets a line, then its
    sessions, three rows each and an empty one between two, and an empty row before the next
    device. ``most`` sessions are listed at most, and only what ``room`` rows hold: a device
    whose sessions have no room keeps its line, which says how many run there.
    """
    by: dict[str, list[dict]] = {}
    for s in live:
        by.setdefault(str(s.get("device") or ""), []).append(s)
    groups = [(d, by.pop(str(d.get("id") or ""))) for d in devices if str(d.get("id") or "") in by]
    groups += [({"id": ident, "name": rows[0].get("device_name") or ident}, rows) for ident, rows in by.items()]

    plan, used, left = [], 1, most           # used: the rows so far, the rule's among them
    for d, sessions in groups:
        if used + 2 > room:                     # an empty row and the device's line
            break
        used += 2
        take = 0
        for i in range(len(sessions)):
            need = 4 if i else 3
            if left < 1 or used + need > room:
                break
            take, left, used = take + 1, left - 1, used + need
        plan.append((d, sessions, take))
    shown = sum(take for _, _, take in plan)
    n = len(live)
    rule(buf, x, y, w, "live", f"{n} running" if shown in (0, n) else f"{shown} of {n} running", motion.rule())
    if not shown:
        buf.claim(x, y, w, 1)
        return 1
    ry = y + 1
    for g, (d, sessions, take) in enumerate(plan):
        ry += 1
        top = ry
        ident = str(d.get("id") or "")
        chip = chips.get(ident)
        note = chip or f"{len(sessions)} running"
        nx = buf.put_right(x + w - 1, ry, note, C["fg0"] if chip else C["fg2"], bold=bool(chip), maxw=max(0, w - 6))
        state = "this machine" if d.get("is_self") or not ident else str(d.get("state_text") or d.get("state") or "")
        head: list[Seg] = [(truncate(d.get("name") or ident or "this device", _DEVICE_W), C["fg0"], True)]
        if state:
            head.append((" · " + state, C["fg2"]))
        _segs(buf, x, ry, _clip_segs(head, nx - 2 - x))
        ry += 1
        for i, s in enumerate(sessions[:take]):
            ry += 1 if i else 0
            _live_session(buf, x, ry, w, s, now, account=accounts.get(str(s.get("account") or "")), inset=1, named=False)
            ry += 3
        buf.fade(x, top, w, ry - top, motion.entrance(200 + g * 110, 320))
    buf.claim(x, y, w, ry - y)
    return ry - y


def _live_session(buf: Buffer, x: int, y: int, w: int, s: dict, now: float, *, account: str | None = None,
                  inset: int = 0, named: bool = True) -> None:
    """One live session in three rows from (x, y). ``inset`` moves it in, under its device's line;
    ``named`` lets it name its device. ``account`` is written before the harness when there is no
    device to name and it says more than the harness does."""
    info = s.get("live") or {}
    h = s.get("harness") or info.get("harness")
    x0 = x + inset
    buf.set(x0, y, "█", harness_color(h))
    hx = buf.put_right(x + w - 1, y, str(h or ""), C["fg2"], maxw=max(0, min(12, w - 3 - inset)))
    device = str(s.get("device_name") or s.get("device") or "") if named and s.get("device") else ""
    before, ink = (device, C["fg1"]) if device else (account if account and account != h else "", C["fg2"])
    room = hx - 4 - (x0 + 2 + _PROJECT_KEEP)                # for the name, with the project's share left
    if before and room >= 3:                                # a session of a linked device says which
        buf.set(hx - 2, y, "·", C["fg2"])
        hx = buf.put_right(hx - 4, y, before, ink, maxw=min(_DEVICE_W, room))
    buf.put(x0 + 2, y, short_project(s.get("project")), C["fg0"], bold=True, maxw=max(0, min(24, hx - x0 - 3)))
    title = s.get("title") or info.get("name") or s.get("first_prompt") or "untitled"
    buf.put(x0 + 2, y + 1, title, C["fg1"], maxw=max(0, w - 2 - inset))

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
    buf.set(x0 + 2, y + 2, "└", C["rule"])
    _segs(buf, x0 + 4, y + 2, _clip_segs(step, w - 4 - inset))


# ── quotas ──

def quota_color(used_pct: float) -> str:
    """The colour of a quota bar where this device is the only one there is: plain below 75%, warn
    from 75%, over from 90%. It is r6's one tone, and the same on the dashboard and on the accounts
    tab (``tabs._quota_bar``). The two tones of a bar that is split by device are ``quota_tones``."""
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


def _half_bar2(buf: Buffer, x: int, y: int, w: int, first: float, frac: float, fg: str, rest: str, track: str) -> None:
    """The same bar in two parts: filled to ``frac``, the first ``first`` of the width in ``fg`` and
    the rest of the fill in ``rest``. A cell has one foreground, so the two meet on a cell's
    edge; the end of the bar keeps its half-cell tip, which is in ``fg`` too where all of the
    fill is (and in ``rest`` where none of it is)."""
    total = min(w * 2, max(0, _round(frac * w * 2)))
    mine = total + 1 if first >= frac else min(total, _round(first * w) * 2)
    for i in range(w):
        v = min(2, max(0, total - i * 2))
        buf.set(x + i, y, "▖" if v == 1 else "▄", (fg if i * 2 < mine else rest) if v else track)


def quota_tones(used_pct: float) -> tuple[str, str, str]:
    """The tones of a quota bar that is split by device: what the device used, what came from
    elsewhere, and the one tone of a bar whose split is not known (account-wide: neither of the
    two, so it never reads as the device's own). The first is fg1 below 75%, warn from 75%,
    over from 90%; the others are that colour sunk toward the track."""
    c = C["over"] if used_pct >= 90 else C["warn"] if used_pct >= 75 else C["fg1"]
    return c, mix(c, C["bg2"], ELSEWHERE), mix(c, C["bg2"], ACCOUNT_WIDE)


def _here(q: dict) -> float | None:
    """The part of a window's usage that came from the device its bar is split for (``here_frac``), 0..1,
    or ``None`` when that is not known."""
    f = q.get("here_frac")
    if not isinstance(f, (int, float)) or f != f:
        return None
    return min(1.0, max(0.0, float(f)))


def _headline(buf: Buffer, x: int, y: int, w: int, hot: dict, pct: str, now: float, flush: bool = False) -> None:
    """The fullest window on one row: its percentage, its account and window, and when it resets
    (two cells after them, or at the right edge with ``flush``)."""
    e = buf.put(x, y, pct, C["fg0"], bold=True) + 2
    width = x + w - e
    account = truncate(hot.get("short") or hot.get("account") or "–", 200)
    window = " · " + window_words(hot.get("window"))[1]
    reset = reset_words(hot.get("resets_at"), now)
    keep = width - cell_len(window)                         # what is left for the account's name
    if reset and min(cell_len(account), 12) + 2 + len(reset) <= keep:
        keep -= 2 + len(reset)
    else:
        reset = ""
    words = truncate(account, keep) + window if keep >= min(cell_len(account), 4) else account + window
    e = buf.put(e, y, words, C["fg1"], maxw=max(0, width))
    if reset and flush:
        buf.put_right(x + w - 1, y, reset, C["fg2"])
    elif reset:
        buf.put(e + 2, y, reset, C["fg2"])


def draw_quotas(buf: Buffer, x: int, y: int, w: int, quotas: list[dict], *, harness: str | None = None,
                now: float | None = None, max_rows: int | None = None,
                here: str | None = None, this: bool = True, motion: Motion = REST) -> int:
    """The quota windows (``{account, window, used_pct, resets_at}``): a headline, then a bar per window.

    The headline is the single highest window: its percentage, account and window, and when
    it resets (left out when the names need the room). Below it the accounts, the fullest
    first, each with one row per window: the account's name on its first row, the window, a
    bar and the percentage. A bar is fg2 below 75%, warn from 75%, over from 90% (``quota_color``).
    The window column is as wide as its longest name, up to 14 cells, and the bars take what is left.

    A quota belongs to its account, not to a machine. ``here`` is the name of the device the
    bars are split for, given when other devices are linked: this machine's, or (``this``
    false) that of another device in scope. The section is then device first
    (``_quotas_by_device``), with two-tone bars, and the rule says ``account-wide``; where a bar
    there has no split, that word carries the bar's one tone. Without ``here`` this device is
    the only one: every bar is one colour, the rule says nothing, and nothing is said of any
    device, as there is nothing to tell this machine's usage from. ``account-wide`` is not said
    then: it is the name of the tone of a bar with no split among bars that have one.

    With no windows the section says so; ``harness`` is the harness filter, to name it.
    ``max_rows`` caps the rows: accounts that do not fit are counted in a last line. With
    ``motion`` the rule draws itself, the headline's percentage counts up and the bars grow, a
    row 45 ms after the one above it. Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    note: str | list | None = "account-wide" if here else None
    if here and any(_here(q) is None for q in quotas):  # a bar with no split among bars of two tones: what its tone is
        note = [("▄ ", quota_tones(0)[2]), ("account-wide", C["fg2"])]
    rule(buf, x, y, w, "quotas", note, motion.rule())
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
        buf.fade(x, y + 2, w, rows - 2, motion.entrance(340, 300))
        buf.claim(x, y, w, rows)
        return rows
    now = time.time() if now is None else now

    hot = max(quotas, key=_used)
    pct = f"{min(999, _round(motion.roll('quota', _used(hot), 380, 420)))}%"
    if here:
        return _quotas_by_device(buf, x, y, w, quotas, hot, pct, here, this, room, now, motion)
    _headline(buf, x, y + 2, w, hot, pct, now)
    buf.fade(x, y + 2, w, 1, motion.entrance(340, 300))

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
    ry, n = y + 4, 0
    for name, qs in accounts[:k]:
        buf.put(x, ry, name, C["fg1"], maxw=min(_NAME_W, w))
        for q in qs:
            u = _used(q)
            p = motion.entrance(420 + n * 45, 400)
            n += 1
            buf.put(x + _NAME_W + 1, ry, shorts[id(q)], C["fg2"], maxw=max(0, min(wc, w - _NAME_W - 6)))
            if bw > 0:
                _half_bar(buf, bx, ry, bw, u / 100 * p, quota_color(u), C["bg2"])
            buf.put_right(x + w - 1, ry, _pct(q) if p >= 1.0 else f"{min(999, _round(u * p))}%", C["fg1"])
            buf.fade(x, ry, bx - x - 1, 1, p)
            ry += 1
        ry += 1
    if k < len(accounts):
        buf.put(x, ry, f"and {len(accounts) - k} more", C["fg2"], maxw=w)
    rows = rows_for(k)
    buf.claim(x, y, w, rows)
    return rows


def _quotas_by_device(buf: Buffer, x: int, y: int, w: int, quotas: list[dict], hot: dict, pct: str, here: str,
                      this: bool, room: int, now: float, motion: Motion) -> int:
    """The quota windows when other devices are linked, under the rule ``draw_quotas`` drew; returns the rows used.

    A window is the account's, so its bar is in two tones: the lit part is what the device
    ``here`` used (this machine, or the device in scope), the dim part what came from elsewhere,
    linked or not. That split is an estimate, from the tokens the linked devices report for the
    window (a quota's ``here_frac``), so the headline says ``≈``:
    ``▄ ≈52 from mac-mini   ▄ 36 elsewhere``, the two adding up to the percentage above them.
    Where nothing was seen elsewhere it says that, not that all of it came from here: a device
    that is not linked may have used the account too. A bar the device used none of is all dim,
    one it used all of all lit, each with its half-cell tip. A window whose split is not known
    (``here_frac`` is ``None``) has a bar of one tone that is neither, never the lit one, and
    claims nothing.

    The accounts on the device come first, under ``on mac-mini · this machine`` (``on win-desk``
    for another device in scope), then those that are only on other devices (a quota's ``on``
    is false), then those no linked device used in the range (``on`` is ``None``), under
    ``not used in this range``: such an account is on no device, so it is not listed under one.
    An account is its swatch (``colour``) and its short name (``short``) on its first row; its
    windows follow without an empty row. Accounts that ``room`` rows do not hold are counted in
    a last line.
    """
    _headline(buf, x, y + 2, w, hot, pct, now, flush=True)
    here = truncate(here, _DEVICE_W)
    top = y + 4
    if room >= 4 and any(_here(q) is not None for q in quotas):    # the two tones, named once
        lit, dim, _ = quota_tones(_used(hot))
        part, whole = _here(hot), min(999, _round(_used(hot)))
        if part is None:
            legend: list[Seg] = [("▄", lit), (f" from {here}", C["fg1"]), ("   ", None), ("▄", dim), (" elsewhere", C["fg2"])]
        else:
            mine = min(whole, _round(_used(hot) * part))
            first = f" ≈{mine} from {here}"
            if whole > mine or not whole:
                says = [("   ", f" {whole - mine} elsewhere"), ("  ", f" {whole - mine} elsewhere")]
            else:                                              # nothing seen elsewhere: said in as many words as fit
                says = [("   ", " none seen elsewhere"), ("  ", " none seen elsewhere"), ("  ", " none elsewhere")]
            gap, rest = next((s for s in says if 2 + cell_len(first) + cell_len(s[0]) + cell_len(s[1]) <= w), says[-1])
            legend = [("▄", lit), (first, C["fg1"]), (gap, None), ("▄", dim), (rest, C["fg2"])]
        _segs(buf, x, y + 3, _clip_segs(legend, w))
        top = y + 5
    buf.fade(x, y + 2, w, 2, motion.entrance(340, 300))

    groups: dict[str, list[dict]] = {}
    for q in quotas:
        groups.setdefault(str(q.get("account") or "–"), []).append(q)

    def where(qs: list[dict]) -> int:
        """The group an account is in: 0 on the device, 1 only on other devices, 2 on none in the range."""
        return 1 if any(q.get("on") is False for q in qs) else 2 if all(q.get("on", True) is None for q in qs) else 0

    accounts = sorted(groups.items(), key=lambda kv: (where(kv[1]), -max(map(_used, kv[1]))))
    away = [where(qs) for _, qs in accounts]

    def rows_for(k: int) -> int:
        """The rows the first ``k`` accounts take, from the rule: their windows, a line over each group
        and an empty row between two groups, and two rows to count the accounts left out."""
        heads = len(set(away[:k]))
        return (top - y) + sum(len(qs) for _, qs in accounts[:k]) + heads + max(0, heads - 1) + (2 if k < len(accounts) else 0)

    k = next((k for k in range(len(accounts), 0, -1) if rows_for(k) <= room), 0)
    if not k:
        rows = min(room, top - y - 1)
        buf.claim(x, y, w, rows)
        return rows
    shorts = {id(q): window_words(q.get("window"))[0] for _, qs in accounts[:k] for q in qs}
    labels = [truncate(qs[0].get("short") or name, 99) for name, qs in accounts[:k]]
    nw = 2 + min(_NAME_W, max(map(cell_len, labels)))       # the swatch and the name: as wide as the longest, up to eleven
    wc = max(3, min(max(map(cell_len, shorts.values())), _WINDOW_MAX, w - nw - 17))     # leaves the bar ten cells
    bx = x + nw + 1 + wc + 1
    bw = w - (nw + 1 + wc + 1) - 5
    ry, n, group = top, 0, None
    for (name, qs), off in zip(accounts[:k], away):
        if off != group:                        # a line over each group
            ry += 1 if group is not None else 0
            group = off
            head: list[Seg] = ([("on " + here, C["fg1"]), (" · this machine" if this else "", C["fg2"])] if not off
                               else [(_GROUPS[off], C["fg2"])])
            _segs(buf, x, ry, _clip_segs(head, w))
            # the line comes before its bars. A late group's bars are held to the entrance's end (``in_time``)
            # and start at 600 ms; the line is counted from where they do start, so it is never held to
            # the 700 ms its own shorter fade would be and left to come in after them
            grows = in_time(420 + n * 45, 400)[0]
            buf.fade(x, ry, w, 1, motion.entrance(grows - _HEAD_LEAD_MS, 300))
            ry += 1
        buf.set(x, ry, "█", qs[0].get("colour") or C["fg2"])
        buf.put(x + 2, ry, qs[0].get("short") or name, C["fg1"], maxw=max(0, min(nw - 2, w - 2)))
        for q in qs:
            u = _used(q)
            p = motion.entrance(420 + n * 45, 400)
            n += 1
            lit, dim, plain = quota_tones(u)
            part = _here(q)
            buf.put(x + nw + 1, ry, shorts[id(q)], C["fg2"], maxw=max(0, min(wc, w - nw - 6)))
            if bw > 0 and part is None:
                _half_bar(buf, bx, ry, bw, u / 100 * p, plain, C["bg2"])
            elif bw > 0:
                _half_bar2(buf, bx, ry, bw, u * part / 100 * p, u / 100 * p, lit, dim, C["bg2"])
            buf.put_right(x + w - 1, ry, _pct(q) if p >= 1.0 else f"{min(999, _round(u * p))}%", C["fg1"])
            buf.fade(x, ry, bx - x - 1, 1, p)
            ry += 1
    if k < len(accounts):
        buf.put(x, ry + 1, f"and {len(accounts) - k} more", C["fg2"], maxw=w)
    rows = rows_for(k)
    buf.claim(x, y, w, rows)
    return rows


# ── devices ──

def _device_state(d: dict) -> str:
    """What a device's line says after its name: ``this machine``, ``pulled 40s ago``, ``asleep · 2h ago``,
    ``unreachable · 9m ago``. The view model words it (``state_text``); without that, the state and how long ago."""
    state = str(d.get("state") or "")
    if d.get("is_self") or state == "this device":
        return "this machine"
    ago = str(d.get("ago") or "")
    if state == "unreachable":
        return state + (" · " + ago if ago and ago != "–" else "")
    return str(d.get("state_text") or " · ".join(v for v in (state, ago) if v))


def draw_device_panel(buf: Buffer, x: int, y: int, w: int, devices: list[dict], demo: bool, gs: str = "octant", *,
                      selected: str | None = None, pulling: bool = False, fresh: Sequence[str] = (),
                      chips: dict[str, str] | None = None, max_rows: int | None = None,
                      motion: Motion = REST) -> int:
    """The devices (the view model's: ``id``, ``name``, ``is_self``, ``state_text``, ``totals``), this one first.

    A line each: the device's tone, its name, ``this machine`` or how long ago it was pulled
    from, and its tokens of all time, with ``≈`` before them where part of them is estimated
    (``estimated_all``: days imported from a stats file). This device's name is fg0 and bold, the others fg1; the
    one whose id is ``selected`` (the device scope) is in the accent, and then it alone keeps
    its tone. A device whose ``state`` is ``unreachable`` says so, in warn, the one state that
    is. A click on a line answers ``device:ID``.

    Linked to other devices, a small ring left of the lines gives each device's share
    (``RING_PX`` pixels; where it has no room there is none, never a smaller one), the rule
    says ``3 linked · in sync``, or how many are unreachable, and the section ends
    ``tailnet · pulled every 30 s``. With this device alone there is no ring, and it ends with
    how to link, except in the ``demo``.

    A pull shows in three ways. While one is under way (``pulling``) the rule reads
    ``pulling win-desk`` and a short dash runs along it toward the title, once, in ``PULL_MS``.
    When one has just landed, the device (its id in ``fresh``) reads ``pulled now``, its line is
    lit and decays (``Motion.pull``), and what arrived replaces its total (``chips``, by device
    id: ``+340K``). Still, there is no dash and no light: the words are simply there.

    ``max_rows`` caps the rows: devices that do not fit are counted in a last line. With
    ``motion`` the rule draws itself, the ring sweeps in, the lines fade in and the totals
    count up. Returns the rows used.
    """
    room = _room(max_rows)
    if room < 1:
        return 0
    chips = chips or {}
    linked = len(devices) > 1
    foot: list[Seg] = []
    note: str | list[Seg] | None = None
    if linked:
        lost = sum(d.get("state") == "unreachable" for d in devices)
        note = f"{len(devices)} linked · " + (f"{lost} unreachable" if lost else "in sync")
        foot = [("tailnet · pulled every 30 s", C["fg2"])]
        if pulling:
            names = ", ".join(str(d.get("name") or d.get("id") or "") for d in devices[1:]
                              if (d.get("state") or "synced") == "synced")
            words = "pulling " + names if names and len(names) <= w - 30 else "pulling"
            note = [(words, C["fg0"], True)]
    elif not demo:
        foot = [("not linked · run ", C["fg2"]), ("mntr link", C["fg1"]), (" to add devices", C["fg2"])]
    rule(buf, x, y, w, "devices", note, motion.rule())
    if linked and pulling:                                  # what is on its way runs along the rule, toward the title
        sent = motion.at(getattr(motion.st, "pulling_at", None), 0, PULL_MS, "linear")
        lo, hi = x + 11, x + w - 7 - _seg_len(note) - 3     # after the title; three cells before the note
        if sent < 1.0 and hi >= lo:
            px = lo + _round((1.0 - sent) * (hi - lo))
            for i in range(3):
                buf.set(px + i, y, "━" if i else "╺", C["fg0"])
    if room < 3:
        buf.claim(x, y, w, 1)
        return 1

    apart = 0 if linked else 1                              # the footer follows the lines, or stands a row off
    lines = room - 2 - (apart + 1 if foot and devices else 0)   # rows for devices, between the rule and the footer
    if devices and lines < 1:                               # a device before the footer
        foot, lines = [], room - 2
    shown, more = devices, 0
    if len(devices) > lines:
        shown = devices[:max(1, lines - 1)]
        more = len(devices) - len(shown) if lines > 1 else 0

    amounts = [float((d.get("totals") or {}).get("all") or d.get("tokens") or 0) for d in devices]
    scope = next((i for i, d in enumerate(devices) if selected is not None and str(d.get("id", "")) == selected), None)
    tones = device_tones(len(devices), scope)
    ring = linked and room >= 2 + _RING_H and w >= _PANEL_INSET + 24 and any(a > 0 for a in amounts)
    if ring:
        draw_ring(buf, x, y + 2, _RING_W, _RING_H, [(str(d.get("name") or ""), a, t) for d, a, t in zip(devices, amounts, tones)],
                  gs, ("", ""), radius=RING_PX, inner=_RING_INNER, progress=motion.entrance(480, 480))
    x0 = x + (_PANEL_INSET if ring else 0)
    width = x + w - x0

    totals = [chips.get(str(d.get("id", "")))
              or fmt_approx(motion.roll(("device", d.get("id", "")), a, 480, 420), d.get("estimated_all"))
              for d, a in zip(shown, amounts)]
    states = ["pulled now" if str(d.get("id", "")) in fresh else _device_state(d) for d in shown]
    total_w = max((cell_len(chips.get(str(d.get("id", ""))) or fmt_approx(a, d.get("estimated_all")))
                   for d, a in zip(shown, amounts)), default=0)    # the settled totals': nothing shifts while they count up
    name_w = min(_DEVICE_W, max((cell_len(truncate(d.get("name") or d.get("id") or "", 99)) for d in shown), default=0))
    state_w = width - 2 - name_w - 1 - 1 - total_w          # the swatch, the name, a cell each side of the state
    if any(cell_len(st) > state_w for st in states):        # tight: "pulled 29s ago" is "pulled 29s"
        states = [st.removesuffix(" ago") for st in states]
    ground = buf.ground
    ry = y + 2
    for i, d in enumerate(shown):
        ident = str(d.get("id", d.get("name") or ""))
        on, mine = scope == i, bool(d.get("is_self")) or d.get("state") == "this device"
        glow = 1.0 - motion.pull(ident)
        if glow > 0.03:                                     # a pull just landed: the line is lit, and decays
            under = ground[ry] if ground is not None and 0 <= ry < len(ground) else C["bg0"]
            buf.fill(x0, ry, width, 1, mix(under, C["bg3"], glow))
        buf.set(x0, ry, "█", tones[i])
        buf.put(x0 + 2, ry, d.get("name") or ident, C["accent"] if on else C["fg0"] if mine else C["fg1"],
                bold=on or mine, maxw=max(0, min(name_w, width - 2)))
        chip = ident in chips
        buf.put_right(x + w - 1, ry, totals[i], C["fg0"] if chip else C["fg1"], bold=chip,
                      maxw=max(0, width - 3 - name_w))
        tx = x + w - min(total_w, max(0, width - 3 - name_w))
        sx, lost = x0 + 2 + name_w + 1, states[i].startswith("unreachable")
        buf.put(sx, ry, states[i], C["fg0"] if ident in fresh else C["fg2"], maxw=max(0, tx - 1 - sx))
        if lost:
            buf.put(sx, ry, "unreachable", C["warn"], maxw=max(0, tx - 1 - sx))
        buf.hit(x0, ry, width, 1, f"device:{ident}")
        ry += 1
    if more:
        buf.put(x0, ry, f"and {more} more", C["fg2"], maxw=width)
        ry += 1
    if foot:
        ry += apart if devices else 0
        _segs(buf, x0, ry, _clip_segs(foot, width))
        ry += 1
    buf.fade(x0, y + 2, width, ry - y - 2, motion.entrance(460, 320))
    rows = max(ry - y, 2 + _RING_H if ring else 0)
    buf.claim(x, y, w, rows)
    return rows
