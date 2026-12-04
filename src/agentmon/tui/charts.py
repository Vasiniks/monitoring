"""Hand-drawn terminal charts: stacked bars, heatmap, bar lists, sparklines, meters.

All of them are plain Textual widgets that render Rich ``Text`` for their
current size, react to hover (tooltip in the border subtitle) and post a
message when clicked so the app can turn the click into a filter.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from rich.style import Style
from rich.text import Text
from textual import events
from textual.message import Message
from textual.widget import Widget

from ..query import fmt_metric
from . import theme

BLOCKS = " ▁▂▃▄▅▆▇█"
SPARK = "▁▂▃▄▅▆▇█"


# ---------------------------------------------------------------------------
# small text helpers
# ---------------------------------------------------------------------------
def spark(values: list[float], width: int | None = None, color: str = theme.ACCENT, gradient: bool = True) -> Text:
    vals = list(values or [])
    if width and vals and len(vals) != width:
        vals = resample(vals, width)
    t = Text()
    if not vals:
        return t
    hi = max(vals) or 1
    for v in vals:
        frac = max(0.0, v / hi)
        ch = SPARK[min(len(SPARK) - 1, int(frac * (len(SPARK) - 1) + 0.5))] if v > 0 else "▁"
        if v <= 0:
            style = theme.DIM
        elif gradient:
            style = theme.blend(theme.blend(color, "#000000", 0.45), theme.lighten(color, 0.25), frac)
        else:
            style = color
        t.append(ch, style=style)
    return t


def resample(values: list[float], n: int) -> list[float]:
    if n <= 0:
        return []
    m = len(values)
    if m == 0:
        return [0.0] * n
    out = []
    for i in range(n):
        a = i * m / n
        b = (i + 1) * m / n
        lo, hi = int(a), max(int(a) + 1, int(math.ceil(b)))
        out.append(sum(values[lo:hi]) / max(1, hi - lo) if m > n else values[min(m - 1, int(a))])
    return out


def meter(fraction: float, width: int, color: str, empty: str = theme.DIM) -> Text:
    fraction = max(0.0, min(1.0, fraction))
    full = fraction * width
    n = int(full)
    rem = full - n
    t = Text()
    t.append("█" * n, style=color)
    if n < width:
        part = BLOCKS[int(rem * 8)] if rem > 0 else ""
        if part and part != " ":
            t.append(part.replace(" ", ""), style=color)
            n += 1
        t.append("░" * (width - n), style=empty)
    return t


# ---------------------------------------------------------------------------
# binning
# ---------------------------------------------------------------------------
BUCKETS = [3600, 2 * 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400, 2 * 86400, 7 * 86400, 14 * 86400, 30 * 86400]


@dataclass
class Bin:
    start: float
    end: float
    values: dict  # harness -> float
    uids: dict  # harness -> set (sessions metric)

    def total(self, metric: str) -> float:
        if metric == "sessions":
            return float(len(set().union(*self.uids.values()))) if self.uids else 0.0
        return float(sum(self.values.values()))

    def by_harness(self, metric: str) -> dict[str, float]:
        if metric == "sessions":
            return {h: float(len(s)) for h, s in self.uids.items()}
        return dict(self.values)


def make_bins(rows, start: float, end: float, max_bins: int, metric: str) -> tuple[list[Bin], int]:
    span = max(3600.0, end - start)
    size = next((b for b in BUCKETS if span / b <= max_bins), BUCKETS[-1])
    if size >= 86400:
        d0 = datetime.fromtimestamp(start).date()
        days = size // 86400
        n_days = (datetime.fromtimestamp(end).date() - d0).days + 1
        n = max(1, math.ceil(n_days / days))
        bins = []
        for i in range(n):
            s = datetime.combine(d0 + timedelta(days=i * days), datetime.min.time()).timestamp()
            e = datetime.combine(d0 + timedelta(days=(i + 1) * days), datetime.min.time()).timestamp()
            bins.append(Bin(s, e, {}, {}))

        def index(ts: float) -> int:
            return (datetime.fromtimestamp(ts).date() - d0).days // days
    else:
        lt = datetime.fromtimestamp(start)
        h0 = lt.replace(minute=0, second=0, microsecond=0)
        hours = size // 3600
        h0 = h0 - timedelta(hours=h0.hour % hours)
        base = h0.timestamp()
        n = max(1, math.ceil((end - base) / size))
        bins = [Bin(base + i * size, base + (i + 1) * size, {}, {}) for i in range(n)]

        def index(ts: float) -> int:
            return int((ts - base) // size)

    key = {"tokens": "tokens", "cost": "cost", "output": "output"}.get(metric, "tokens")
    for r in rows:
        i = index(r["hour"])
        if 0 <= i < len(bins):
            b = bins[i]
            h = r["harness"]
            b.values[h] = b.values.get(h, 0.0) + float(r[key] or 0)
            b.uids.setdefault(h, set()).add(r["uid"])
    return bins, size


# ---------------------------------------------------------------------------
# Stacked bar chart
# ---------------------------------------------------------------------------
class StackedBars(Widget):
    """Bars over time, stacked by harness. Hover for details, click a bar to zoom to it."""

    DEFAULT_CSS = """
    StackedBars { height: 1fr; min-height: 10; }
    """

    class BarClicked(Message):
        def __init__(self, start: float, end: float, size: int) -> None:
            self.start, self.end, self.size = start, end, size
            super().__init__()

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.rows: list = []
        self.span = (0.0, 0.0)
        self.metric = "tokens"
        self.hover: int | None = None
        self._layout: tuple[list[Bin], int, int, int, int] | None = None  # bins,size,x0,bw,plot_w
        self.empty_text = "no activity in this range"

    def set_data(self, rows, start: float, end: float, metric: str) -> None:
        self.rows, self.span, self.metric = rows, (start, end), metric
        self._layout = None
        self.refresh()

    def _compute(self, width: int):
        gutter = 8
        plot_w = max(10, width - gutter)
        bins, size = make_bins(self.rows, self.span[0], self.span[1], max(4, plot_w // 3), self.metric)
        bw = max(1, plot_w // max(1, len(bins)))
        bins = bins[-(plot_w // bw):]
        self._layout = (bins, size, gutter, bw, plot_w)
        return self._layout

    def render(self) -> Text:
        w, h = self.content_size.width, self.content_size.height
        if w < 12 or h < 4:
            return Text("")
        bins, size, gutter, bw, plot_w = self._compute(w)
        metric = self.metric
        totals = [b.total(metric) for b in bins]
        peak = max(totals) if totals else 0
        if peak <= 0:
            pad = "\n" * max(0, h // 2 - 1)
            return Text(pad + self.empty_text.center(w), style=theme.MUTED)
        chart_h = h - 2
        bar_w = bw - 1 if bw >= 3 else bw
        lines = [Text() for _ in range(chart_h)]
        # y axis labels
        for r in range(chart_h):
            if r == 0:
                lbl = fmt_metric(metric, peak)
            elif r == chart_h // 2 and chart_h > 6:
                lbl = fmt_metric(metric, peak / 2)
            else:
                lbl = ""
            lines[r].append(f"{lbl:>{gutter - 2}} ", style=theme.MUTED)
            lines[r].append("┤" if lbl else "│", style=theme.DIM)
        for i, b in enumerate(bins):
            parts = b.by_harness(metric)
            order = [k for k in theme.HARNESS_ORDER if parts.get(k)] + sorted(k for k in parts if k not in theme.HARNESS_ORDER and parts[k])
            total_e = b.total(metric) / peak * chart_h * 8
            # cumulative eighth boundaries per segment
            segs = []
            acc = 0.0
            tot = sum(parts[k] for k in order) or 1
            for k in order:
                frac = parts[k] / tot
                segs.append((acc, acc + frac * total_e, k))
                acc += frac * total_e
            hovered = self.hover == i
            for row in range(chart_h):
                y0 = (chart_h - 1 - row) * 8  # bottom of this cell in eighths
                cell = " " * bar_w
                style = ""
                if total_e >= y0 + 8:
                    mid = y0 + 4
                    k = next((s[2] for s in segs if s[0] <= mid < s[1]), segs[-1][2] if segs else None)
                    cell = "█" * bar_w
                    style = theme.hcolor(k)
                elif total_e > y0:
                    lvl = int(round(total_e - y0))
                    if lvl > 0:
                        k = segs[-1][2] if segs else None
                        cell = BLOCKS[min(8, lvl)] * bar_w
                        style = theme.hcolor(k)
                elif row == chart_h - 1 and b.total(metric) > 0:
                    k = segs[-1][2] if segs else None
                    cell = "▁" * bar_w
                    style = theme.hcolor(k)
                if hovered and style:
                    style = theme.lighten(style, 0.45)
                elif hovered and not style.strip():
                    style = Style(bgcolor="#1B2130")
                lines[row].append(cell, style=style or None)
                if bar_w < bw:
                    lines[row].append(" ")
        # x axis
        axis = Text(" " * (gutter - 1) + "└", style=theme.DIM)
        axis.append("─" * (len(bins) * bw), style=theme.DIM)
        labels = Text(" " * gutter)
        fmt = "%b %d" if size >= 86400 else ("%H:%M" if self.span[1] - self.span[0] <= 86400 * 1.1 else "%b %d %Hh")
        lab_chars = [" "] * (len(bins) * bw)
        picks = sorted({0, len(bins) // 2, len(bins) - 1} if len(bins) > 2 else set(range(len(bins))))
        for idx in picks:
            s = datetime.fromtimestamp(bins[idx].start).strftime(fmt)
            pos = idx * bw
            if idx == len(bins) - 1:
                pos = max(0, len(lab_chars) - len(s))
            elif idx > 0:
                pos = max(0, pos - len(s) // 2)
            for j, ch in enumerate(s):
                if pos + j < len(lab_chars):
                    lab_chars[pos + j] = ch
        labels.append("".join(lab_chars), style=theme.MUTED)
        out = Text("\n").join(lines + [axis, labels])
        return out

    def _bin_at(self, x: int) -> int | None:
        if not self._layout:
            return None
        bins, size, gutter, bw, plot_w = self._layout
        if x < gutter:
            return None
        i = (x - gutter) // bw
        return i if 0 <= i < len(bins) else None

    def on_mouse_move(self, event: events.MouseMove) -> None:
        off = event.get_content_offset(self)
        i = self._bin_at(off.x) if off else None
        if i != self.hover:
            self.hover = i
            self._update_tooltip()
            self.refresh()

    def on_leave(self, event: events.Leave) -> None:
        self.hover = None
        self._update_tooltip()
        self.refresh()

    def _update_tooltip(self) -> None:
        if self.hover is None or not self._layout:
            self.border_subtitle = "hover a bar · click to zoom"
            return
        bins, size, *_ = self._layout
        b = bins[self.hover]
        fmt = "%a %b %d" if size >= 86400 else "%a %b %d %H:%M"
        when = datetime.fromtimestamp(b.start).strftime(fmt)
        if size > 86400:
            when += " → " + datetime.fromtimestamp(b.end - 1).strftime("%b %d")
        parts = b.by_harness(self.metric)
        bits = " ".join(
            f"[{theme.hcolor(k)}]●[/] {fmt_metric(self.metric, v)}"
            for k, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v
        )
        self.border_subtitle = f"{when} · [b]{fmt_metric(self.metric, b.total(self.metric))}[/b] {bits}"

    def on_click(self, event: events.Click) -> None:
        off = event.get_content_offset(self)
        i = self._bin_at(off.x) if off else None
        if i is not None and self._layout:
            b = self._layout[0][i]
            self.post_message(self.BarClicked(b.start, b.end, self._layout[1]))


# ---------------------------------------------------------------------------
# Heatmap (weekday × hour)
# ---------------------------------------------------------------------------
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class Heatmap(Widget):
    DEFAULT_CSS = """
    Heatmap { height: 11; }
    """

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.grid = [[0.0] * 24 for _ in range(7)]
        self.metric = "tokens"
        self.hover: tuple[int, int] | None = None
        self.cw = 2

    def set_data(self, rows, metric: str) -> None:
        self.metric = metric
        grid = [[0.0] * 24 for _ in range(7)]
        sets: dict = {}
        key = {"tokens": "tokens", "cost": "cost", "output": "output"}.get(metric, "tokens")
        for r in rows:
            t = datetime.fromtimestamp(r["hour"])
            if metric == "sessions":
                sets.setdefault((t.weekday(), t.hour), set()).add(r["uid"])
            else:
                grid[t.weekday()][t.hour] += float(r[key] or 0)
        for (d, hr), s in sets.items():
            grid[d][hr] = float(len(s))
        self.grid = grid
        self.refresh()

    def render(self) -> Text:
        w = self.content_size.width
        self.cw = max(1, min(3, (w - 5) // 24))
        cw = self.cw
        peak = max(max(row) for row in self.grid) or 1
        out = Text()
        header = Text("     ")
        for hr in range(24):
            label = f"{hr}" if hr % (6 if cw == 1 else 3) == 0 else ""
            header.append(label.ljust(cw)[:cw] if cw > 1 or len(label) <= 1 else label[:1], style=theme.MUTED)
        out.append_text(header)
        for d in range(7):
            out.append("\n")
            out.append(f"{DAYS[d]}  ", style=theme.MUTED if d < 5 else theme.blend(theme.MUTED, theme.ACCENT, 0.4))
            for hr in range(24):
                v = self.grid[d][hr]
                color = theme.heat(v / peak) if v > 0 else theme.HEAT[0]
                ch = "█" * cw if cw > 1 else "█"
                if self.hover == (d, hr):
                    out.append("▓" * cw, style=Style(color="#FFFFFF", bgcolor=color))
                else:
                    out.append(ch[:-1] + ("▉" if cw > 1 else "") if cw > 1 else ch, style=color)
        out.append("\n\n")
        legend = Text("     less ", style=theme.MUTED)
        for c in theme.HEAT:
            legend.append("■ ", style=c)
        legend.append("more", style=theme.MUTED)
        out.append_text(legend)
        return out

    def _cell(self, off) -> tuple[int, int] | None:
        if off is None:
            return None
        d = off.y - 1
        hr = (off.x - 5) // max(1, self.cw)
        if 0 <= d < 7 and 0 <= hr < 24 and off.x >= 5:
            return d, hr
        return None

    def on_mouse_move(self, event: events.MouseMove) -> None:
        c = self._cell(event.get_content_offset(self))
        if c != self.hover:
            self.hover = c
            if c:
                d, hr = c
                self.border_subtitle = f"{DAYS[d]} {hr:02d}:00 · [b]{fmt_metric(self.metric, self.grid[d][hr])}[/b]"
            else:
                self.border_subtitle = "local time"
            self.refresh()

    def on_leave(self, event: events.Leave) -> None:
        self.hover = None
        self.border_subtitle = "local time"
        self.refresh()


# ---------------------------------------------------------------------------
# Clickable horizontal bar list
# ---------------------------------------------------------------------------
class BarList(Widget):
    """label ▕████    ▏ value — click a row to filter by it."""

    DEFAULT_CSS = """
    BarList { height: auto; min-height: 3; }
    """

    class ItemClicked(Message):
        def __init__(self, dim: str, key: str) -> None:
            self.dim, self.key = dim, key
            super().__init__()

    def __init__(self, dim: str, **kw) -> None:
        super().__init__(**kw)
        self.dim = dim
        self.items: list[dict] = []
        self.metric = "tokens"
        self.hover: int | None = None
        self.selected: frozenset[str] | None = None

    def set_items(self, items: list[dict], metric: str, selected: frozenset[str] | None = None) -> None:
        self.items, self.metric, self.selected = items, metric, selected
        self.refresh(layout=True)

    def get_content_height(self, container, viewport, width: int) -> int:
        return max(1, len(self.items))

    def render(self) -> Text:
        w = self.content_size.width
        if not self.items:
            return Text("nothing here yet", style=theme.MUTED)
        key = self.metric if self.metric in ("tokens", "cost", "output", "sessions") else "tokens"
        peak = max((float(it.get(key) or 0) for it in self.items), default=0) or 1
        label_w = min(28, max(10, w // 3))
        val_w = 9
        bar_w = max(4, w - label_w - val_w - 4)
        out = []
        for i, it in enumerate(self.items):
            color = it.get("color") or theme.hcolor(it.get("harness"))
            sel = self.selected is not None and it["key"] in self.selected
            dimmed = self.selected is not None and not sel
            t = Text()
            t.append("● ", style=color if not dimmed else theme.DIM)
            name = str(it.get("label") or it["key"])
            if len(name) > label_w:
                name = "…" + name[-(label_w - 1):] if "/" in name else name[: label_w - 1] + "…"
            t.append(name.ljust(label_w), style=("bold " if sel or self.hover == i else "") + ("#FFFFFF" if self.hover == i else (theme.MUTED if dimmed else "")))
            t.append(" ")
            frac = float(it.get(key) or 0) / peak
            bar_color = theme.lighten(color, 0.3) if self.hover == i else (theme.DIM if dimmed else color)
            t.append_text(meter(frac, bar_w, bar_color, empty="#1E2230"))
            t.append(f" {fmt_metric(key, float(it.get(key) or 0)):>{val_w}}", style="bold" if self.hover == i else "")
            out.append(t)
        return Text("\n").join(out)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        off = event.get_content_offset(self)
        i = off.y if off is not None and 0 <= off.y < len(self.items) else None
        if i != self.hover:
            self.hover = i
            self.refresh()

    def on_leave(self, event: events.Leave) -> None:
        self.hover = None
        self.refresh()

    def on_click(self, event: events.Click) -> None:
        off = event.get_content_offset(self)
        if off is not None and 0 <= off.y < len(self.items):
            self.post_message(self.ItemClicked(self.dim, self.items[off.y]["key"]))


# ---------------------------------------------------------------------------
# Chips (single-select, one line)
# ---------------------------------------------------------------------------
class Chips(Widget):
    DEFAULT_CSS = """
    Chips { height: 1; }
    """

    class Changed(Message):
        def __init__(self, chips: "Chips", value: str) -> None:
            self.chips, self.value = chips, value
            super().__init__()

        @property
        def control(self) -> "Chips":
            return self.chips

    def __init__(self, options: list[tuple[str, str]], value: str, **kw) -> None:
        super().__init__(**kw)
        self.options = options
        self.value = value
        self.hover: int | None = None
        self._spans: list[tuple[int, int, str]] = []

    def set_value(self, value: str) -> None:
        self.value = value
        self.refresh()

    def render(self) -> Text:
        t = Text()
        self._spans = []
        x = 0
        for i, (val, label) in enumerate(self.options):
            chip = f" {label} "
            if val == self.value:
                style = Style(color="#0D1017", bgcolor=theme.ACCENT, bold=True)
            elif self.hover == i:
                style = Style(color="#FFFFFF", bgcolor="#2A3350")
            else:
                style = Style(color=theme.MUTED, bgcolor="#1B2130")
            t.append(chip, style=style)
            self._spans.append((x, x + len(chip), val))
            x += len(chip)
            t.append(" ")
            x += 1
        return t

    def _at(self, x: int) -> int | None:
        for i, (a, b, _) in enumerate(self._spans):
            if a <= x < b:
                return i
        return None

    def on_mouse_move(self, event: events.MouseMove) -> None:
        off = event.get_content_offset(self)
        i = self._at(off.x) if off else None
        if i != self.hover:
            self.hover = i
            self.refresh()

    def on_leave(self, event: events.Leave) -> None:
        self.hover = None
        self.refresh()

    def on_click(self, event: events.Click) -> None:
        off = event.get_content_offset(self)
        i = self._at(off.x) if off else None
        if i is not None:
            self.value = self._spans[i][2]
            self.refresh()
            self.post_message(self.Changed(self, self.value))


def day_floor(ts: float) -> float:
    d = date.fromtimestamp(ts)
    return datetime.combine(d, datetime.min.time()).timestamp()
