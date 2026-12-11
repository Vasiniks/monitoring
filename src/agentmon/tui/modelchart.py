"""Per-model charts: one small area chart per model, on one time axis.

Several of the top models can share a harness and so a colour; each model gets its own row, and
position tells them apart. A row is three cells tall: the swatch and the name over the peak, the
area in eighth blocks over two cells (16 steps) in the harness colour, the total over the share
at the right, and a spacer. Each row is scaled to its own peak unless one scale is asked for.
The last row's spacer holds the time axis, so the block is ``2 + 3 * models`` rows: the rule, an
empty row and the charts.

The plot starts after the same gutter as the activity squares and leaves ten cells at the right
for the totals. A column shows the line between the two points around it. With more points than
columns it shows the largest of the points it covers, so a peak is never skipped.

Tokens that are estimated (days imported from Claude Code's stats file) have no hour of their own:
``Query.model_series`` spreads such a day evenly over its hours, so in hourly bins it is that day's
level, not a spike at noon. A column most of which is estimated is drawn dim, in its colour sunk
toward the track (``ESTIMATED_DIM``), in daily bins too; a total or a peak that includes estimated
tokens starts with ``≈``.

Two things move. When tokens land, today's end of every chart grows to the new height over
180 ms (``TodayGrow``). And with a ``Motion`` the rows rise from their baseline as the tab comes
in, one row 70 ms after the one above it, each from the left, while its labels fade in and its
total counts up.

Ported from mockups/v4/r6-fish/index.html: ``getGraph`` (its ticks and notes; the series come
from ``Query.model_series``), ``grownToday`` and ``drawModels`` (lines 1048-1122), ``shortModel``;
the rise from mockups/v4/r7-motion/index.html (``drawModels``, lines 1366-1399).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date, datetime

from ..query import fmt_tokens
from .calendar import GUTTER
from .cells import Buffer, rule
from .motion import REST, Motion
from .palette import C, harness_color, mix
from .ring import pct_str

RIGHT = 10              # cells right of the plot, for the total and the share
GROW_SECONDS = 0.18     # how long today's end takes to reach a new height
MODELS_TAB = 4          # a click on a chart opens this tab
ESTIMATED_DIM = 0.55    # a column that is mostly estimated: its colour this far toward the track

VB = " ▁▂▃▄▅▆▇█"        # vertical eighths

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_HOW_MANY = {2: "both", 3: "all three", 4: "all four", 5: "all five"}

Tick = tuple[int, str, bool]    # the bin, its label, whether it is the current one (today, now)


def short_model(model: str | None) -> str:
    """A model id as the charts name it: without a leading ``claude-``."""
    return (model or "").removeprefix("claude-")


def _round(v: float) -> int:
    """Round to the nearest whole number, a half going up (JavaScript's ``Math.round``)."""
    f = math.floor(v)
    return f + 1 if v - f >= 0.5 else f


def _level(v: float, peak: float) -> int:
    """The height of ``v`` in sixteenths of ``peak``; anything above zero shows as at least one."""
    return min(16, max(1, _round(v / peak * 16))) if v > 0 else 0


def area_levels(series: Sequence[float | None], width: int, peak: float) -> list[int]:
    """The height of the area in each of ``width`` columns, 0 to 16, where ``peak`` is 16.

    The points are spread evenly over the width, each in the middle of its share, and a column
    takes the height of the straight line between the two points around its centre. With more
    points than columns, a column takes the largest of the points it covers instead.
    """
    if width <= 0:
        return []
    points = [v if v and v > 0 else 0.0 for v in series]
    n = len(points)
    if not n or not peak or peak <= 0:
        return [0] * width
    out = []
    if n > width:
        for c in range(width):
            lo = c * n // width
            out.append(_level(max(points[lo:max(lo + 1, (c + 1) * n // width)]), peak))
        return out
    for c in range(width):
        t = (c + 0.5) / width * n - 0.5
        i0 = min(n - 1, max(0, math.floor(t)))
        i1 = min(n - 1, i0 + 1)
        frac = min(1.0, max(0.0, t - i0))
        out.append(_level(points[i0] + (points[i1] - points[i0]) * frac, peak))
    return out


def _bin_at(c: int, width: int, n: int) -> int:
    """The point that column ``c`` stands for: the nearest one, or the last one it covers."""
    if n > width:
        return max(c * n // width + 1, (c + 1) * n // width) - 1
    return min(n - 1, max(0, _round((c + 0.5) / width * n - 0.5)))


def estimated_columns(series: Sequence[float | None], est: Sequence[float | None] | None, width: int,
                      ends: bool = False) -> list[bool]:
    """Which of ``width`` columns show mostly estimated tokens: more than half of what the points a
    column stands for add up to. ``est`` is the estimated part of each point of ``series`` (a row's
    ``est_series``); with none, no column is. A column stands for the points ``area_levels`` reads it
    from: the ones it covers, or the nearest one. ``ends`` is for an area whose first and last
    columns are its first and last points (the models tab's)."""
    n = len(series)
    if width <= 0:
        return []
    if not est or not n:
        return [False] * width
    out = []
    for c in range(width):
        if n > width:
            lo, hi = c * n // width, max(c * n // width + 1, (c + 1) * n // width)
        else:
            lo = min(n - 1, _round(c / max(1, width - 1) * (n - 1))) if ends else _bin_at(c, width, n)
            hi = lo + 1
        e = sum(v or 0 for v in est[lo:hi])
        out.append(e > 0 and e > sum(v or 0 for v in series[lo:hi]) * 0.5)
    return out


def peak_estimated(series: Sequence[float | None], est: Sequence[float | None] | None) -> bool:
    """Whether the largest point of ``series`` includes estimated tokens."""
    if not est or not series:
        return False
    at = max(range(len(series)), key=lambda i: series[i] or 0)
    return at < len(est) and (est[at] or 0) > 0


def _is_hourly(bins: Sequence[float]) -> bool:
    return len(bins) > 1 and bins[1] - bins[0] < 43200


def _short(d: date) -> str:
    return f"{_MONTHS[d.month - 1]} {d.day:02d}"


def axis_ticks(bins: Sequence[float], width: int, now: float | None = None) -> list[Tick]:
    """The labels of the time axis for ``bins`` (the local start of each day or hour), oldest first.

    Days: up to 13 name every day that has room, up to 45 go back from the last by weeks
    (``Nov 25``), more name the months, and beyond 90 a January is its year; when the months get
    too close only the quarters are named, then only the years. Hours: up to two days name every
    sixth hour (``18:00``), up to eight days the weekday at midnight, more the date.

    The last bin is ``today`` (``now`` for hours) and is flagged as the current one. Given
    ``now``, a last bin that does not hold it is a past one and gets its own date or hour.
    The drawing drops labels that would touch.
    """
    n = len(bins)
    if not n:
        return []
    last = n - 1
    times = [datetime.fromtimestamp(b) for b in bins]
    ticks: list[Tick] = []
    if _is_hourly(bins):
        for i in range(1, last):
            t = times[i]
            if n <= 48:
                if t.hour % 6 == 0:
                    ticks.append((i, f"{t.hour:02d}:{t.minute:02d}", False))
            elif t.hour == 0:
                ticks.append((i, _WEEKDAYS[t.weekday()] if n <= 192 else _short(t), False))
        if now is None or bins[last] <= now < bins[last] + 3600:
            ticks.append((last, "now", True))
        else:
            ticks.append((last, f"{times[last].hour:02d}:{times[last].minute:02d}", False))
        return ticks
    if n <= 45:
        every = 7 if n >= 14 else max(1, math.ceil(9 * n / max(1, width)))
        ticks = [(i, _short(times[i]), False) for i in range(last) if (last - i) % every == 0]
    else:
        per_month = width * 30 / n
        every = 1 if per_month >= 6 else 3 if per_month * 3 >= 7 else 12
        for i in range(last):
            d = times[i]
            if d.day == 1 and (d.month - 1) % every == 0:
                ticks.append((i, str(d.year) if d.month == 1 and n > 90 else _MONTHS[d.month - 1], False))
    if now is None or datetime.fromtimestamp(now).date() == times[last].date():
        ticks.append((last, "today", True))
    else:
        ticks.append((last, _short(times[last]), False))
    return ticks


def _draw_axis(buf: Buffer, x: int, y: int, width: int, n: int, ticks: list[Tick]) -> None:
    """Write the labels from the right, each centred on its bin; one that would touch another is left out."""
    taken: set[int] = set()
    for i, label, current in reversed(ticks):
        size = len(label)
        if size > width:
            continue
        centre = x + int((i + 0.5) / n * width)
        lx = x + width - size if current else min(x + width - size, max(x, centre - size // 2))
        if any(k in taken for k in range(lx - 2, lx + size + 2)):
            continue
        taken.update(range(lx, lx + size))
        buf.put(lx, y, label, C["accent"] if current else C["fg2"])


def draw_model_charts(buf: Buffer, x: int, y: int, w: int, rows: list[dict], bins: Sequence[float], n: int,
                      own_scale: bool, today_grow: float = 1.0, *, unit: str = "tokens per day",
                      fmt: Callable[[float], str] = fmt_tokens, lit_from: int = 0, now: float | None = None,
                      motion: Motion = REST) -> int:
    """Draw the charts of the first ``n`` of ``rows`` from (x, y), ``w`` cells wide; return the rows used.

    ``rows`` and ``bins`` are ``Query.model_series``'s: a row has ``model``, ``harness``, ``series``,
    ``peak``, ``share`` and ``value`` (or ``tokens``), the largest first. A row takes its harness's
    colour, or its own ``color`` when it carries one. ``own_scale`` scales each row to its own
    peak; otherwise all share the largest. ``today_grow`` (0..1, from ``TodayGrow``) scales the
    last bin. Bins before ``lit_from`` are outside the range and drawn in bg3.

    ``unit`` is the rule's ``tokens per day``; up to 96 hours add ``last 24 hours``. ``fmt``
    writes the totals and the peaks. ``now`` is for the axis: see ``axis_ticks``.

    The block is ``2 + 3 * models`` rows; with no rows it is the rule and ``no usage in this
    range``, 3 rows. The charts are claimed, and each answers a click with the models tab.

    With ``motion`` the rule draws itself and the rows rise: row ``i`` over 440 ms from 300 + 70 i
    ms into the tab's entrance, its left end ahead of its right, the baseline there from the
    start. Its name and its numbers fade in with it and its total counts up.

    A row's ``est_series`` (the estimated part of each bin, with the tokens metric) dims the columns
    that are mostly estimated and puts ``≈`` before the row's total, and before its peak if that
    bin has estimated tokens.
    """
    top = rows[:max(0, n)]
    px, pw, xr, y0 = x + GUTTER, max(0, w - GUTTER - RIGHT), x + w - 1, y + 2
    ticks = axis_ticks(bins, pw, now)
    note = [f"top {len(top)} of {len(rows)}"] if len(rows) > len(top) else []
    note.append(unit)
    if _is_hourly(bins) and len(bins) <= 96 and ticks[-1][2]:
        note.append(f"last {len(bins)} hours")
    if top and own_scale:
        note.append("each row to its own peak")
    elif len(top) > 1:
        note.append("one scale for " + _HOW_MANY.get(len(top), f"all {len(top)}"))
    rule(buf, x, y, w, "models", " · ".join(note), motion.rule())

    if not top:
        mx = px if pw else x
        buf.put(mx, y0, "no usage in this range", C["fg2"], maxw=max(0, x + w - mx))
        return 3

    label_w = max(0, min(GUTTER - 4, w - 3))
    peaks = [r.get("peak") or max((v or 0 for v in r["series"]), default=0) for r in top]
    shared = max(peaks)
    grow = max(0.0, today_grow)
    for i, r in enumerate(top):
        ry, first = y0 + i * 3, i == 0
        colour = r.get("color") or harness_color(r.get("harness"))
        ink = C["fg0"] if first else C["fg1"]
        for k in range(min(2, w)):
            buf.set(x + k, ry, "█", colour)
        buf.put(x + 3, ry, short_model(r.get("model")), ink, bold=first, maxw=label_w)
        est = r.get("est_series")
        buf.put(x + 3, ry + 1, "peak " + ("≈" if peak_estimated(r["series"], est) else "") + fmt(peaks[i]), C["fg2"],
                maxw=label_w)

        rise = motion.entrance(300 + i * 70, 440)
        points = [v or 0 for v in r["series"]]
        if points:
            points[-1] *= grow
        dim = estimated_columns(r["series"], est, pw)
        faint = mix(colour, C["bg2"], ESTIMATED_DIM)
        for c, e in enumerate(area_levels(points, pw, peaks[i] if own_scale else shared)):
            cx = px + c
            if e and rise < 1.0:            # on its way up: the left end leads
                up = min(1.0, max(0.0, rise * 1.35 - c / pw * 0.35))
                e = max(1, _round(e * up)) if up > 0 else 0
            if not e:
                buf.set(cx, ry + 1, "▁", C["bg2"])
                continue
            shade = C["bg3"] if _bin_at(c, pw, len(points)) < lit_from else faint if dim[c] else colour
            buf.set(cx, ry + 1, VB[min(8, e)], shade)
            if e > 8:
                buf.set(cx, ry, VB[e - 8], shade)

        if pw:
            value = r.get("value", r.get("tokens", 0)) or 0
            buf.put_right(xr, ry, ("≈" if est else "") + fmt(motion.roll(("model", r.get("model")), value, 300 + i * 70, 440)),
                          ink, bold=first, maxw=RIGHT - 1)
            buf.put_right(xr, ry + 1, pct_str(r.get("share") or 0), C["fg2"])
        if rise < 1.0:
            buf.fade(x, ry, min(GUTTER, w), 2, rise)
            buf.fade(xr - RIGHT + 2, ry, RIGHT - 1, 2, rise)
        buf.hit(x, ry, w, 2, f"tab:{MODELS_TAB}")

    if pw and bins:
        _draw_axis(buf, px, y0 + len(top) * 3 - 1, pw, len(bins), ticks)
    buf.claim(x, y0, w, len(top) * 3)
    return 2 + len(top) * 3


class TodayGrow:
    """Remembers today's total and eases toward a new one: today's end of the charts grows, it does not jump."""

    def __init__(self) -> None:
        self._key: object = None
        self._from = 0.0
        self._to: float | None = None
        self._since = float("-inf")

    def _shown(self, now: float) -> float:
        p = min(1.0, max(0.0, (now - self._since) / GROW_SECONDS))
        return self._from + (self._to - self._from) * (1.0 - (1.0 - p) ** 3)    # ease-out cubic

    def update(self, total: float, now: float, key: object = None) -> float:
        """The ``today_grow`` to draw with at time ``now`` (seconds), given the last bin's ``total`` over all models.

        After the total changes, the answer runs from the height shown just before, as a part of
        the new total, to 1 over 180 ms. A first total, or one under another ``key`` (the filters
        it was counted with), is drawn as it is.
        """
        if self._to is None or key != self._key:
            self._key, self._from, self._to, self._since = key, total, total, float("-inf")
            return 1.0
        if total != self._to:
            self._from, self._to, self._since = self._shown(now), total, now
        return self._shown(now) / total if total > 0 else 1.0
