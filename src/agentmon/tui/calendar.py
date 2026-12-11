"""Activity squares: one square per day, weeks as columns, Monday on top.

A day is two cells wide and one row tall, which is square on a 1:2 cell. The square is drawn a
little smaller than its box, so every day has a gap on its right and above it: in octants the
left cell is ``▆`` (the lower three quarters) and the right cell is the left column at the same
height. Sextants come close with two of their own; without either a day is ``■`` and a space.

Five steps of one hue, bg2 toward fg1 (or toward the harness colour under a filter), by
quintile of the days shown that have any usage. A day with none is a plain bg2 square, so it
still reads as a day. The selected day is the accent, and the rule then names it and its total
where the key was.

The grid is nine rows: the rule, the month labels and seven rows of squares. It ends with the
week of the last day given and goes back as many weeks as the width has room for, 55 at most
(a year and three weeks). Days it has room for but was not given stay blank.

A day most of whose tokens are estimated (imported from Claude Code's stats file, its transcripts
gone) keeps its step's colour and is drawn as two thin bars in place of the square: less ink, so it
is dimmer, and still one of five steps. The key then says what the bars are, and the selected day's
line how much of the day was imported.

With a ``Motion`` the calendar floods in: the squares take their colour week by week from the
oldest, a week 7 ms after the one before it. The selected day's line can also say how the day
splits over the devices: ``Fri 20 Nov 2026   220M   mac-mini 61% · win-desk 29% · laptop 10%``.

Ported from mockups/v4/r6-fish/index.html: SQ, RAMP, calColor, calData, calLevel, calMove and
drawCalendar (lines 999-1042), fmtDayLong (481); the flood and the day's device split from
mockups/v4/r7-motion/index.html (drawCalendar, lines 1288-1318).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, timedelta

from rich.cells import cell_len

from ..query import fmt_tokens
from .cells import Buffer, rule
from .glyphs import mosaic_char
from .motion import REST, Motion
from .palette import C, harness_color, mix
from .ring import pct_str

WEEKS = 55                          # columns at full width
GUTTER = 18                         # cells left of the squares, shared with the model charts
RAMP = [0.2, 0.38, 0.57, 0.78, 1]   # how far each step goes from bg2 toward the hue

_QUINTILES = (0.2, 0.4, 0.6, 0.8)
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_LABELLED = ((0, "Mon"), (2, "Wed"), (4, "Fri"))
_STEPS = {"left": -7, "right": 7, "up": -1, "down": 1}
ESTIMATED_SHARE = 0.5               # a day more than this much of which is estimated is drawn as an estimated one
IMPORTED = "≈ imported from Claude Code's stats"    # what the key calls such a day
_IMPORTED_SHORT = "≈ imported"                      # the same where the rule is short

# The two cells of a square. Pattern bits run row by row from the top left.
_BLOCK = ("■", " ")
_SQUARES: dict[str, tuple[str, str]] = {
    "octant": (mosaic_char("octant", 0b11111100), mosaic_char("octant", 0b01010100)),
    "sextant": (mosaic_char("sextant", 0b111100), mosaic_char("sextant", 0b010100)),
    "quadrant": _BLOCK,
    "half": _BLOCK,
}
# The two cells of an estimated day: the square's first and third pixel columns, two bars. Without
# octants or sextants it is the outline of the square.
_HOLLOW = ("□", " ")
_ESTIMATED: dict[str, tuple[str, str]] = {
    "octant": (mosaic_char("octant", 0b01010100), mosaic_char("octant", 0b01010100)),
    "sextant": (mosaic_char("sextant", 0b010100), mosaic_char("sextant", 0b010100)),
    "quadrant": _HOLLOW,
    "half": _HOLLOW,
}


def levels(values: Iterable[float | None]) -> list[int]:
    """A step for each value: 0 for no usage, otherwise 1 to 5 by the quintiles of the values above zero.

    The thresholds are the values a fifth, two, three and four fifths of the way through the
    sorted non-zero values; a value's step is one more than the thresholds it reaches.
    """
    amounts = [v if v and v > 0 else 0 for v in values]
    used = sorted(v for v in amounts if v)
    n = len(used)
    thresholds = [used[min(n - 1, int(p * n))] for p in _QUINTILES] if n else []
    return [1 + sum(v >= t for t in thresholds) if v else 0 for v in amounts]


def weeks_fit(width: int) -> int:
    """How many week columns a calendar ``width`` cells wide shows: two cells each after the gutter."""
    return max(0, min(WEEKS, (width - GUTTER) // 2))


def _grid_start(last: date, weeks: int) -> date:
    """The Monday on top of the first column, when the last column holds ``last``."""
    return last - timedelta(days=last.weekday() + (weeks - 1) * 7)


def day_span(days: list[tuple[date, float]], width: int) -> tuple[date, date] | None:
    """The first and the last day a calendar of this width shows, for ``move_day``; ``None`` if it shows none."""
    weeks = weeks_fit(width)
    if not days or not weeks:
        return None
    last = days[-1][0]
    return max(days[0][0], _grid_start(last, weeks)), last


def move_day(selected: date | None, key: str, first: date, last: date) -> date:
    """The selected day after an arrow key: ``left``/``right`` a week, ``up``/``down`` a day.

    It stays between ``first`` and ``last``. With no day selected the key only brings up the
    cursor, on ``last``.
    """
    if selected is None:
        return last
    return min(last, max(first, selected + timedelta(days=_STEPS.get(key, 0))))


def _day_long(d: date) -> str:
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]} {d.year}"


def mostly_estimated(value: float | None, estimated: float | None) -> bool:
    """Whether more than ``ESTIMATED_SHARE`` of a day's ``value`` is ``estimated``."""
    return bool(estimated and value and estimated > 0 and estimated > value * ESTIMATED_SHARE)


def draw_calendar(buf: Buffer, x: int, y: int, w: int, days: list[tuple[date, float]], harness: str | None,
                  gs: str, selected: date | None, *, fmt: Callable[[float], str] = fmt_tokens,
                  split: Sequence[tuple[str, float]] | None = None, motion: Motion = REST,
                  estimated: Mapping[date, float] | None = None) -> None:
    """Draw the calendar of ``days`` (oldest first, the last one today) in nine rows from (x, y), ``w`` cells wide.

    ``harness`` picks the hue: fg1 for ``None`` or ``"all"``, else that harness's colour.
    ``selected`` is drawn in the accent when the grid shows it, and the rule then reads its
    date and ``fmt`` of its value; otherwise the rule ends in the key of the five steps.
    Every square answers a click with ``day:YYYY-MM-DD``. The block is claimed, so the water
    stays out of the gaps and the blank days.

    ``split`` is the selected day by device, ``(name, amount)`` with this machine first: the
    rule then also gives each device's share of the day, where it has room for that. With
    ``motion`` the rule draws itself, the labels fade in and the squares flood: each week comes
    up from bg2 to its colour in 260 ms, a week 7 ms after the one before it.

    ``estimated`` is how many of each day's tokens are estimated (``ViewModel.estimated_daily``;
    days with none are left out), given when ``days`` counts tokens. A day more than half of which
    is estimated is drawn as two bars (an outline, without octants or sextants) in its step's
    colour. While the grid shows such a day the key starts with one and ``≈ imported from Claude
    Code's stats``; a grid with none says nothing of it. The selected day's line says how much of
    it was imported, ``≈ 180M imported``, for any day that has estimated tokens at all.
    """
    weeks = weeks_fit(w)
    left, right = _SQUARES.get(gs, _BLOCK)
    est_left, est_right = _ESTIMATED.get(gs, _HOLLOW)
    hue = harness_color(harness)
    steps = [C["bg2"]] + [mix(C["bg2"], hue, t) for t in RAMP]

    shown: dict[date, float] = {}
    start = None
    if days and weeks:
        start = _grid_start(days[-1][0], weeks)
        shown = {d: v for d, v in days if d >= start}
    level = dict(zip(shown, levels(shown.values())))
    imported = {d for d, v in shown.items() if mostly_estimated(v, (estimated or {}).get(d))}

    if selected in shown:
        note = [(_day_long(selected), C["fg1"]), ("   ", None), (fmt(shown[selected]), C["fg0"], True)]
        part = (estimated or {}).get(selected) or 0
        if part > 0:
            note += [("   ", None), (f"≈ {fmt_tokens(part)} imported", C["fg2"])]
        whole = sum(v for _, v in split or () if v and v > 0)
        if whole > 0 and len(split) > 1:
            by = [("   ", None)]
            for i, (name, v) in enumerate(split):
                by += [((" · " if i else "") + str(name) + " ", C["fg2"]), (pct_str(max(0.0, v or 0) / whole), C["fg1"])]
            if sum(cell_len(str(seg[0])) for seg in note + by) <= w - 18:     # the rule's ends, its title, a gap
                note += by
    else:
        note = [("less ", C["fg2"])]
        for colour in steps[1:]:
            note += [(left, colour), (right, colour)]
        note.append((" more", C["fg2"]))
        if imported:                        # what the bars are, in as many words as the rule has room for
            mark = [(est_left, steps[3]), (est_right if est_right != " " else "", steps[3])]
            for words in (IMPORTED, _IMPORTED_SHORT):
                key = [*mark, (" " + words, C["fg2"]), ("   ", None)]
                if sum(cell_len(str(seg[0])) for seg in key + note) <= w - 18:
                    note = key + note
                    break
    rule(buf, x, y, w, "activity", note, motion.rule())
    if not weeks:
        return

    x0, y0, xr = x + GUTTER, y + 2, x + w - 1
    for row, name in _LABELLED:
        buf.put(x0 - 4, y0 + row, name, C["fg2"])

    labels: list[tuple[int, str]] = []      # a month over the week that holds its 1st; January carries the year
    flood, week = steps, -1
    for i in range(weeks * 7 if start else 0):
        d = start + timedelta(days=i)
        if d not in shown:
            continue
        col, row = divmod(i, 7)
        if d.day == 1:
            labels.append((col, str(d.year) if d.month == 1 else _MONTHS[d.month - 1]))
        if col != week:                     # this week's colours: on their way up from bg2 while it floods
            week = col
            p = motion.entrance(220 + col * 7, 260)
            flood = steps if p >= 1.0 else [mix(C["bg2"], colour, p) for colour in steps]
        cx, cy = x0 + col * 2, y0 + row
        colour = C["accent"] if d == selected else flood[level[d]]
        first, second = (est_left, est_right) if d in imported else (left, right)
        buf.set(cx, cy, first, colour)
        if second != " ":
            buf.set(cx + 1, cy, second, colour)
        buf.hit(cx, cy, 2, 1, "day:" + d.isoformat())
    if start in shown and (not labels or labels[0][0] >= 2):    # room to name the month the grid starts in
        labels.insert(0, (0, _MONTHS[start.month - 1]))
    for col, name in labels:
        if x0 + col * 2 + len(name) - 1 <= xr:
            buf.put(x0 + col * 2, y0 - 1, name, C["fg2"])
    buf.fade(x0 - 5, y0 - 1, xr - x0 + 6, 8, motion.entrance(140, 260))
    buf.claim(x0 - 5, y0 - 1, xr - x0 + 6, 8)
