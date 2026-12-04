"""Composite widgets: KPI tiles, account cards, the filter sidebar."""

from __future__ import annotations

import time
from datetime import datetime

from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Input, Label, SelectionList, Static
from textual.widgets.selection_list import Selection

from ..query import fmt_ago, fmt_cost, fmt_metric, fmt_tokens
from . import theme
from .charts import Chips, meter, spark


class KpiTile(Static):
    DEFAULT_CSS = """
    KpiTile {
        width: 1fr; height: 6; padding: 0 1; margin: 0 1 0 0;
        border: round $panel-lighten-2; background: $surface;
    }
    KpiTile:hover { border: round $accent; }
    """

    def __init__(self, title: str, color: str, **kw) -> None:
        super().__init__(**kw)
        self.title = title
        self.color = color
        self.border_title = title

    def set(self, value: str, sub: Text | str = "", series: list[float] | None = None) -> None:
        w = max(8, self.content_size.width or 20)
        t = Text()
        t.append(value + "\n", style=f"bold {self.color}")
        if isinstance(sub, Text):
            t.append_text(sub)
        else:
            t.append(str(sub), style=theme.MUTED)
        t.append("\n")
        if series is not None:
            t.append_text(spark(series, w, self.color))
        self.update(t)


class AccountCard(Widget, can_focus=True):
    DEFAULT_CSS = """
    AccountCard {
        height: auto; min-height: 8; padding: 0 1; margin: 0 1 1 0;
        border: round $panel-lighten-2; background: $surface;
    }
    AccountCard:hover { border: round $primary; }
    AccountCard:focus { border: round $accent; }
    AccountCard.-off { opacity: 55%; }
    """

    class Picked(Message):
        def __init__(self, key: str) -> None:
            self.key = key
            super().__init__()

    def __init__(self, acct: dict, metric: str, **kw) -> None:
        super().__init__(**kw)
        self.acct = acct
        self.metric = metric

    def update_account(self, acct: dict, metric: str) -> None:
        self.acct, self.metric = acct, metric
        self.set_class(not acct.get("selected", True), "-off")
        self.refresh(layout=True)

    def on_mount(self) -> None:
        self.set_class(not self.acct.get("selected", True), "-off")

    def get_content_height(self, container, viewport, width: int) -> int:
        return len(self._lines(width))

    def _lines(self, width: int) -> list[Text]:
        a = self.acct
        color = theme.hcolor(a["harness"])
        lines: list[Text] = []
        head = Text()
        head.append("▌", style=color)
        head.append(f"{theme.HARNESS_NAMES.get(a['harness'], a['harness'])}", style=f"bold {color}")
        if a.get("plan"):
            head.append(f"  {a['plan']}", style=theme.WARN)
        self.border_title = f"[{color}]●[/] {a['label']}"
        lines.append(head)
        if a.get("email") and a["email"] != a["label"]:
            lines.append(Text(a["email"], style=theme.MUTED))
        if a.get("org") and "@" not in (a.get("org") or ""):
            lines.append(Text(a["org"], style=theme.MUTED))
        if a["sessions"] or a["tokens"]:
            t = Text()
            t.append("sessions ", style=theme.MUTED)
            t.append(f"{a['sessions']:,}", style="bold")
            t.append("   last ", style=theme.MUTED)
            t.append(fmt_ago(a.get("last")), style="bold")
            lines.append(t)
            t = Text()
            t.append("tokens ", style=theme.MUTED)
            t.append(fmt_tokens(a["tokens"]), style=f"bold {color}")
            t.append("   cost ", style=theme.MUTED)
            t.append(fmt_cost(a["cost"]), style="bold")
            lines.append(t)
            t = Text("30d ", style=theme.MUTED)
            t.append_text(spark(a["daily"], max(8, width - 4), color))
            lines.append(t)
            t = Text("5h  ", style=theme.MUTED)
            peak5 = max(1.0, max(a["daily"]) / 4.8) if any(a["daily"]) else 1.0
            t.append_text(meter(min(1.0, (a["last5h"] or 0) / peak5), max(6, width - 14), color))
            t.append(f" {fmt_tokens(a['last5h']):>7}", style=theme.MUTED)
            lines.append(t)
        q = a.get("quota") or {}
        buckets = q.get("buckets") or []
        now = time.time()
        name_w = min(max((len(b.get("name") or "quota") for b in buckets), default=6), max(6, width // 2))
        stale = False
        for b in buckets[:4]:
            frac = float(b.get("remaining") or 0)
            if b.get("resets_at") and b["resets_at"] < now:
                frac, stale = 1.0, True  # window rolled over since this snapshot
            col = theme.GOOD if frac > 0.5 else theme.WARN if frac > 0.2 else theme.BAD
            name = (b.get("name") or "quota")
            name = name if len(name) <= name_w else name[: name_w - 1] + "…"
            t = Text(f"{name:<{name_w}} ", style=theme.MUTED)
            t.append_text(meter(frac, max(4, width - name_w - 7), col))
            t.append(f" {int(frac * 100):>3}%", style=f"bold {col}")
            lines.append(t)
        resets = [b.get("resets_at") for b in buckets if b.get("resets_at") and b["resets_at"] >= now]
        if resets:
            r = min(resets)
            lines.append(Text(f"resets {_until(r)}  ·  {datetime.fromtimestamp(r):%b %d %H:%M}", style=theme.MUTED))
        elif stale:
            as_of = q.get("as_of")
            when = f" from {datetime.fromtimestamp(as_of):%b %d}" if as_of else ""
            lines.append(Text(f"window reset since snapshot{when}", style=theme.MUTED))
        if q.get("forbidden"):
            lines.append(Text("⚠ account forbidden", style=theme.BAD))
        if q.get("disabled"):
            lines.append(Text("disabled in Antigravity Tools", style=theme.MUTED))
        if not a["sessions"] and not buckets:
            lines.append(Text("no activity in range", style=theme.MUTED))
        return lines

    def render(self) -> Text:
        return Text("\n").join(self._lines(self.content_size.width or 30))

    def on_click(self, event: events.Click) -> None:
        self.post_message(self.Picked(self.acct["key"]))


def _until(ts: float) -> str:
    d = ts - time.time()
    if d <= 0:
        return "now"
    if d < 3600:
        return f"in {int(d // 60)}m"
    if d < 86400:
        return f"in {int(d // 3600)}h {int(d % 3600 // 60)}m"
    return f"in {int(d // 86400)}d {int(d % 86400 // 3600)}h"


class FilterPanel(VerticalScroll):
    """Left sidebar. Emits FilterPanel.Changed with (attr, value) semantics the app understands."""

    DEFAULT_CSS = """
    FilterPanel {
        width: 34; padding: 0 1; background: $surface; border-right: tall $panel;
    }
    FilterPanel .section { color: $text-muted; text-style: bold; margin: 1 0 0 0; }
    FilterPanel SelectionList { height: auto; max-height: 12; border: none; padding: 0; background: $surface; }
    FilterPanel SelectionList:focus { border: none; }
    FilterPanel Input { margin: 0; border: tall $panel; }
    FilterPanel Input:focus { border: tall $accent; }
    FilterPanel #clear { color: $accent; margin: 1 0 0 0; }
    FilterPanel #clear:hover { text-style: bold underline; }
    """

    class Changed(Message):
        def __init__(self, attr: str, value) -> None:
            self.attr, self.value = attr, value
            super().__init__()

    def compose(self) -> ComposeResult:
        yield Label("RANGE", classes="section")
        yield Chips([("24h", "24h"), ("7d", "7d"), ("30d", "30d"), ("90d", "90d"), ("all", "all")], "30d", id="range")
        yield Label("METRIC", classes="section")
        yield Chips([("tokens", "tokens"), ("cost", "cost"), ("output", "out"), ("sessions", "sess")], "tokens", id="metric")
        yield Label("SEARCH", classes="section")
        yield Input(placeholder="title, project, model…  (/)", id="search")
        yield Label("HARNESS", classes="section")
        yield SelectionList[str](id="harnesses")
        yield Label("ACCOUNT", classes="section")
        yield SelectionList[str](id="accounts")
        yield Label("MODEL", classes="section")
        yield SelectionList[str](id="models")
        yield Static("✕ clear filters  (c)", id="clear")

    def fill(self, attr: str, items: list[tuple[Text, str, bool]]) -> None:
        sl = self.query_one(f"#{attr}", SelectionList)
        current = [(str(s.prompt), s.value) for s in [sl.get_option_at_index(i) for i in range(sl.option_count)]]
        wanted = [(str(p), v) for p, v, _ in items]
        if current == wanted and all(
            (v in sl.selected) == on for _, v, on in items
        ):
            return
        with sl.prevent(SelectionList.SelectedChanged):
            sl.clear_options()
            sl.add_options([Selection(p, v, on) for p, v, on in items])

    @on(Chips.Changed)
    def _chips(self, event: Chips.Changed) -> None:
        event.stop()
        self.post_message(self.Changed(event.chips.id, event.value))

    @on(SelectionList.SelectedChanged)
    def _sel(self, event: SelectionList.SelectedChanged) -> None:
        event.stop()
        sl = event.selection_list
        all_vals = [sl.get_option_at_index(i).value for i in range(sl.option_count)]
        chosen = set(sl.selected)
        value = None if chosen == set(all_vals) else frozenset(chosen)
        self.post_message(self.Changed(sl.id, value))

    @on(Input.Changed, "#search")
    def _search(self, event: Input.Changed) -> None:
        event.stop()
        self.post_message(self.Changed("search", event.value.strip()))

    def on_click(self, event: events.Click) -> None:
        if event.widget is not None and event.widget.id == "clear":
            self.post_message(self.Changed("clear", None))


def harness_prompt(h: str, extra: str = "") -> Text:
    t = Text()
    t.append("● ", style=theme.hcolor(h))
    t.append(theme.HARNESS_NAMES.get(h, h))
    if extra:
        t.append(f"  {extra}", style=theme.MUTED)
    return t


def account_prompt(a: dict) -> Text:
    t = Text()
    t.append("● ", style=theme.hcolor(a["harness"]))
    label = a["label"]
    if len(label) > 22:
        label = label[:21] + "…"
    t.append(label)
    return t


def model_prompt(m: dict) -> Text:
    t = Text()
    t.append("● ", style=theme.hcolor(m.get("harness")))
    k = m["key"]
    t.append(k if len(k) <= 24 else k[:23] + "…")
    return t


def metric_text(metric: str, v: float) -> str:
    return fmt_metric(metric, v)
