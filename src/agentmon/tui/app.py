"""agentmon TUI."""

from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, VerticalScroll
from textual.widgets import DataTable, Footer, Input, Static, TabbedContent, TabPane

from .. import __version__, config
from ..collectors import build, live_sessions, scan_all
from ..paths import pretty_path
from ..query import (
    METRICS, RANGES, Filters, Query, fmt_ago, fmt_cost, fmt_duration, fmt_metric, fmt_tokens, short_project,
)
from ..store import Store
from . import theme
from .charts import BarList, Chips, Heatmap, StackedBars, meter, spark
from .screens import HelpScreen, RenameAccount, SessionDetail
from .widgets import AccountCard, FilterPanel, KpiTile, account_prompt, harness_prompt, model_prompt

TABS = ["overview", "sessions", "accounts", "models", "projects", "live"]


def project_label(p: str | None) -> str:
    if not p:
        return "–"
    parts = Path(p).parts
    if len(parts) >= 2:
        return "/".join(parts[-2:]) if parts[-2] not in ("/", "\\") else parts[-1]
    return short_project(p)


class StatusBar(Static):
    DEFAULT_CSS = """
    StatusBar { height: 1; background: $panel; color: $text; }
    """


class AgentMon(App):
    CSS_PATH = "app.tcss"
    TITLE = "agentmon"
    BINDINGS = [
        Binding("q", "quit", "quit"),
        Binding("r", "rescan", "rescan"),
        Binding("t", "cycle_range", "range"),
        Binding("m", "cycle_metric", "metric"),
        Binding("slash", "search", "search"),
        Binding("c", "clear_filters", "clear"),
        Binding("e", "rename", "rename", show=False),
        Binding("question_mark", "help", "help"),
        Binding("escape", "unfocus", show=False),
        *[Binding(str(i + 1), f"tab('{t}')", t, show=False) for i, t in enumerate(TABS)],
    ]

    def __init__(self, demo: bool = False, store: Store | None = None, collectors=None, live: dict | None = None) -> None:
        super().__init__()
        self.cfg = config.load()
        self.demo = demo
        if demo and store is None:
            from ..demo import build_demo_store

            store, live = build_demo_store()
            collectors = []
        self.store = store or Store()
        self.collectors = collectors if collectors is not None else build(self.cfg)
        self.q = Query(self.store.reader(), self.cfg.labels)
        self.filters = Filters.for_range("30d")
        self.metric = "tokens"
        self.sort = ("updated", True)
        self.live_map: dict[str, dict] = live or {}
        self.scanning = False
        self.progress_msg = ""
        self.scan_error: dict = {}
        self._writer: Store | None = None
        self._tick = 0
        self._last_progress = 0.0
        self._account_keys: list[str] = []

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Horizontal(id="main"):
            yield FilterPanel(id="filters")
            with TabbedContent(id="tabs", initial="overview"):
                with TabPane("① Overview", id="overview"):
                    with VerticalScroll(id="overview-scroll"):
                        with Horizontal(id="kpis"):
                            yield KpiTile("SESSIONS", theme.HARNESS_COLORS["opencode"], id="kpi-sessions")
                            yield KpiTile("TOKENS", theme.HARNESS_COLORS["muse"], id="kpi-tokens")
                            yield KpiTile("COST", theme.WARN, id="kpi-cost")
                            yield KpiTile("LIVE NOW", theme.GOOD, id="kpi-live")
                        yield StackedBars(id="timeline", classes="panel")
                        with Horizontal(classes="row"):
                            yield Heatmap(id="heatmap", classes="panel")
                            yield BarList("model", id="top-models", classes="panel")
                        with Horizontal(classes="row"):
                            yield BarList("account", id="top-accounts", classes="panel")
                            yield BarList("project", id="top-projects", classes="panel")
                with TabPane("② Sessions", id="sessions"):
                    yield Static(id="sessions-head", classes="tab-head")
                    yield DataTable(id="sessions-table", cursor_type="row", zebra_stripes=True, cursor_foreground_priority="renderable")
                with TabPane("③ Accounts", id="accounts"):
                    yield Static(id="accounts-head", classes="tab-head")
                    with VerticalScroll(id="accounts-scroll"):
                        yield Grid(id="account-grid")
                with TabPane("④ Models", id="models"):
                    yield Static(id="models-head", classes="tab-head")
                    yield DataTable(id="models-table", cursor_type="row", zebra_stripes=True, cursor_foreground_priority="renderable")
                with TabPane("⑤ Projects", id="projects"):
                    yield Static(id="projects-head", classes="tab-head")
                    yield DataTable(id="projects-table", cursor_type="row", zebra_stripes=True, cursor_foreground_priority="renderable")
                with TabPane("⑥ Live", id="live"):
                    yield Static(id="live-head", classes="tab-head")
                    yield VerticalScroll(id="live-list")
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(theme.AGENTMON_THEME)
        self.theme = "agentmon"
        self.query_one("#timeline").border_title = "Activity over time · stacked by harness"
        self.query_one("#timeline").border_subtitle = "hover a bar · click to zoom"
        self.query_one("#heatmap").border_title = "When you work · weekday × hour"
        self.query_one("#heatmap").border_subtitle = "local time"
        self.query_one("#top-models").border_title = "Top models"
        self.query_one("#top-accounts").border_title = "Accounts"
        self.query_one("#top-projects").border_title = "Top projects"
        self._session_cols(40)
        mt = self.query_one("#models-table", DataTable)
        for label, key, width in [
            ("model", "model", 32), ("harness", "harness", 18), ("sessions", "sessions", 8), ("share", "bar", 24),
            ("tokens", "tokens", 9), ("output", "output", 9), ("cost", "cost", 10), ("last", "last", 6),
        ]:
            mt.add_column(label, key=key, width=width)
        pt = self.query_one("#projects-table", DataTable)
        for label, key, width in [
            ("project", "project", 36), ("harness", "harness", 18), ("sessions", "sessions", 8), ("share", "bar", 24),
            ("tokens", "tokens", 9), ("cost", "cost", 10), ("last", "last", 6),
        ]:
            pt.add_column(label, key=key, width=width)
        self.set_interval(1.0, self._heartbeat)
        if self.collectors:
            self.set_interval(self.cfg.refresh_seconds, self.action_rescan)
        self.refresh_data()
        if self.collectors:
            self.action_rescan()

    # ------------------------------------------------------------------ scanning
    def action_rescan(self) -> None:
        if not self.collectors or self.scanning:
            return
        self.scanning = True
        self._scan()

    @work(thread=True, exclusive=True, group="scan")
    def _scan(self) -> None:
        if self._writer is None:
            self._writer = Store(self.store.path)

        def progress(msg: str) -> None:
            now = time.time()
            if now - self._last_progress > 0.15:
                self._last_progress = now
                self.call_from_thread(self._set_progress, msg)

        try:
            report = scan_all(self._writer, self.collectors, progress)
            live = live_sessions(self.collectors)
        except Exception as e:  # noqa: BLE001
            report, live = {"errors": {"scan": str(e)}}, self.live_map
        self.call_from_thread(self._scan_done, report, live)

    def _set_progress(self, msg: str) -> None:
        self.progress_msg = msg
        self._render_status()

    def _scan_done(self, report: dict, live: dict) -> None:
        self.scanning = False
        self.progress_msg = ""
        self.live_map = live
        self.scan_error = report.get("errors") or {}
        if report.get("touched") or self._tick < 3 or live:
            self.refresh_data()
        else:
            self._render_status()

    def _heartbeat(self) -> None:
        self._tick += 1
        self._render_status()

    # ------------------------------------------------------------------ status
    def _render_status(self) -> None:
        t = Text()
        t.append(" ◆ agentmon ", style=f"bold #0D1017 on {theme.ACCENT}")
        t.append(f" v{__version__}", style=theme.MUTED)
        if self.demo:
            t.append("  DEMO DATA ", style=f"bold #0D1017 on {theme.WARN}")
        n_live = len(self.live_map)
        t.append("   ")
        pulse = "●" if self._tick % 2 == 0 or not n_live else "○"
        t.append(f"{pulse} {n_live} live", style=f"bold {theme.GOOD}" if n_live else theme.MUTED)
        t.append("   ")
        if self.scanning:
            spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[self._tick % 10]
            t.append(f"{spin} indexing {self.progress_msg}", style=theme.WARN)
        else:
            last = self.q.last_scan()
            t.append(f"⟳ scanned {fmt_ago(last)} ago" if last else "⟳ not scanned yet", style=theme.MUTED)
        if self.scan_error:
            t.append(f"   ⚠ {', '.join(self.scan_error)} failed", style=theme.BAD)
        t.append("   range ", style=theme.MUTED)
        t.append(self.filters.range, style="bold")
        t.append("   metric ", style=theme.MUTED)
        t.append(self.metric, style="bold")
        n = self.filters.active_count
        if n:
            t.append(f"   ▼ {n} filter{'s' if n > 1 else ''} ", style=f"bold #0D1017 on {theme.HARNESS_COLORS['opencode']}")
            t.append(" c to clear", style=theme.MUTED)
        t.append("   ? help", style=theme.MUTED)
        self.query_one("#status", StatusBar).update(t)

    # ------------------------------------------------------------------ data refresh
    def refresh_data(self) -> None:
        self._render_status()
        self._fill_sidebar()
        active = self.query_one("#tabs", TabbedContent).active or "overview"
        getattr(self, f"_fill_{active}")()

    def _span(self, rows) -> tuple[float, float]:
        now = time.time()
        start = self.filters.since
        if start is None:
            start = min((r["hour"] for r in rows), default=now - 30 * 86400)
        end = self.filters.until or now
        return start, end

    def _fill_sidebar(self) -> None:
        panel = self.query_one(FilterPanel)
        f = self.filters
        panel.query_one("#range", Chips).set_value(f.range if f.range in RANGES else "")
        panel.query_one("#metric", Chips).set_value(self.metric)
        base = Filters.for_range(f.range) if f.range in RANGES else replace(f, harnesses=None, accounts=None, models=None)
        base = replace(base, since=f.since, until=f.until)
        hs = {h["key"]: h for h in self.q.top(base, "harness", limit=20)}
        all_h = sorted(set(hs) | {r[0] for r in self.q.conn.execute("SELECT DISTINCT harness FROM sessions")},
                       key=lambda h: (theme.HARNESS_ORDER.index(h) if h in theme.HARNESS_ORDER else 99, h))
        panel.fill("harnesses", [
            (harness_prompt(h, fmt_tokens(hs[h]["tokens"]) if h in hs else ""), h,
             f.harnesses is None or h in f.harnesses)
            for h in all_h
        ])
        accts = [a for a in self.q.accounts(replace(base, harnesses=f.harnesses)) if a["sessions"]]
        panel.fill("accounts", [
            (account_prompt(a), a["key"], f.accounts is None or a["key"] in f.accounts) for a in accts[:20]
        ])
        models = self.q.top(replace(base, harnesses=f.harnesses, accounts=f.accounts), "model", limit=20)
        keys = {m["key"] for m in models}
        extra = [{"key": k, "harness": None} for k in (f.models or []) if k not in keys]
        panel.fill("models", [
            (model_prompt(m), m["key"], f.models is None or m["key"] in f.models) for m in models + extra
        ])

    # ---- overview
    def _fill_overview(self) -> None:
        f, metric = self.filters, self.metric
        k = self.q.kpis(f)
        now = time.time()
        f14 = replace(f, since=now - 14 * 86400, until=None)
        rows14 = self.q.hourly(f14)
        daily: dict[str, list[float]] = {m: [0.0] * 14 for m in METRICS}
        day_uids: list[set] = [set() for _ in range(14)]
        for r in rows14:
            i = 13 - int((now - r["hour"]) // 86400)
            if 0 <= i < 14:
                daily["tokens"][i] += r["tokens"] or 0
                daily["cost"][i] += r["cost"] or 0
                daily["output"][i] += r["output"] or 0
                day_uids[i].add(r["uid"])
        daily["sessions"] = [float(len(s)) for s in day_uids]
        live_by_h: dict[str, int] = {}
        for info in self.live_map.values():
            live_by_h[info.get("harness", "?")] = live_by_h.get(info.get("harness", "?"), 0) + 1
        sub = Text()
        sub.append(f"{k['requests']:,} requests", style=theme.MUTED)
        self.query_one("#kpi-sessions", KpiTile).set(f"{k['sessions']:,}", sub, daily["sessions"])
        sub = Text()
        sub.append(f"out {fmt_tokens(k['output'])}", style=theme.MUTED)
        self.query_one("#kpi-tokens", KpiTile).set(fmt_tokens(k["tokens"]), sub, daily["tokens"])
        self.query_one("#kpi-cost", KpiTile).set(fmt_cost(k["cost"]) if k["cost"] else "$0", "est. at list prices", daily["cost"])
        sub = Text()
        for h, n in sorted(live_by_h.items(), key=lambda kv: -kv[1]):
            sub.append("● ", style=theme.hcolor(h))
            sub.append(f"{n} ", style="bold")
        if not live_by_h:
            sub.append("nothing running", style=theme.MUTED)
        self.query_one("#kpi-live", KpiTile).set(str(len(self.live_map)), sub, None)

        rows = self.q.hourly(f)
        start, end = self._span(rows)
        tl = self.query_one("#timeline", StackedBars)
        tl.set_data(rows, start, end, metric)
        tl.border_title = f"Activity · {metric} · stacked by harness"
        self.query_one("#heatmap", Heatmap).set_data(rows, metric)
        models = self.q.top(f, "model", limit=8, metric=metric)
        for m in models:
            m["color"] = theme.hcolor(m["harness"])
        self.query_one("#top-models", BarList).set_items(models, metric, f.models)
        accts = self.q.top(f, "account", limit=7, metric=metric)
        meta = {a["key"]: a for a in self.q.accounts(Filters(range="all"))}
        for a in accts:
            m = meta.get(a["key"], {})
            a["label"] = m.get("label") or self.q.label(a["key"])
            a["harness"] = a["key"].split(":", 1)[0]
        self.query_one("#top-accounts", BarList).set_items(accts, metric, f.accounts)
        projects = self.q.top(f, "project", limit=7, metric=metric)
        for p in projects:
            p["label"] = project_label(p["key"])
            p["color"] = theme.color_for_key(p["key"])
        self.query_one("#top-projects", BarList).set_items(projects, metric, f.projects)

    # ---- sessions
    SESSION_COLS = [
        ("", "live", 1), ("harness", "harness", 8), ("account", "account", 16), ("title", "title", 0),
        ("project", "project", 16), ("model", "model", 20), ("last", "updated", 4), ("dur", "duration", 7),
        ("reqs", "requests", 6), ("tokens", "tokens", 7), ("cost", "cost", 8),
    ]

    def _session_cols(self, title_w: int) -> None:
        table = self.query_one("#sessions-table", DataTable)
        table.clear(columns=True)
        for label, key, width in self.SESSION_COLS:
            table.add_column(label, key=key, width=width or title_w)
        self._title_w = title_w

    def _title_width(self) -> int:
        avail = self.query_one("#tabs").size.width or (self.size.width - 34)
        fixed = sum(w for *_, w in self.SESSION_COLS) + 2 * len(self.SESSION_COLS) + 2
        return max(20, min(90, avail - fixed))

    def _fill_sessions(self) -> None:
        sort, desc = self.sort
        rows = self.q.sessions(self.filters, sort, desc)
        table = self.query_one("#sessions-table", DataTable)
        cursor = table.cursor_row
        tw = self._title_width()
        if tw != getattr(self, "_title_w", None):
            self._session_cols(tw)
        else:
            table.clear()
        labels = {a["key"]: a["label"] for a in self.q.accounts(Filters(range="all"))}
        now = time.time()
        for s in rows:
            color = theme.hcolor(s["harness"])
            live = s["uid"] in self.live_map
            table.add_row(
                Text("●", style=f"bold {theme.GOOD}") if live else Text(""),
                Text(theme.HARNESS_NAMES.get(s["harness"], s["harness"]).split()[0][:8], style=color),
                Text((labels.get(s["account"]) or self.q.label(s["account"]))[:16], style=theme.MUTED),
                Text((s["title"] or "")[: self._title_w]),
                Text(short_project(s["project"])[:16], style=theme.color_for_key(s["project"] or "")),
                Text((s["model"] or "–")[:20], style=theme.blend(color, "#FFFFFF", 0.35)),
                Text(fmt_ago(s["updated"], now), justify="right", style=theme.GOOD if live else ""),
                Text(fmt_duration((s["updated"] or 0) - (s["started"] or 0)) if s["started"] else "–", justify="right", style=theme.MUTED),
                Text(f"{s['requests'] or 0:,}", justify="right", style=theme.MUTED),
                Text(fmt_tokens(s["tokens"]), justify="right", style="bold"),
                Text(fmt_cost(s["cost"]), justify="right", style=theme.WARN if s["cost"] else theme.MUTED),
                key=s["uid"],
            )
        if rows and cursor < len(rows):
            table.move_cursor(row=cursor)
        arrow = "▼" if desc else "▲"
        head = Text()
        head.append(f" {len(rows):,} sessions", style="bold")
        head.append(f"  ·  sorted by {sort} {arrow}  ·  click a header to sort, a row (or enter) for details", style=theme.MUTED)
        self.query_one("#sessions-head", Static).update(head)

    # ---- accounts
    def _fill_accounts(self) -> None:
        accts = [a for a in self.q.accounts(self.filters) if a["sessions"] or a["quota"] or a["tokens"]]
        grid = self.query_one("#account-grid", Grid)
        keys = [a["key"] for a in accts]
        if keys != self._account_keys:
            grid.remove_children()
            grid.mount_all([AccountCard(a, self.metric) for a in accts])
            self._account_keys = keys
        else:
            for card, a in zip(grid.query(AccountCard), accts):
                card.update_account(a, self.metric)
        self._resize_grid()
        head = Text()
        n_h = len({a["harness"] for a in accts})
        head.append(f" {len(accts)} accounts across {n_h} harnesses", style="bold")
        head.append("  ·  click a card to filter everything to it  ·  e to rename the focused card", style=theme.MUTED)
        self.query_one("#accounts-head", Static).update(head)

    def _resize_grid(self) -> None:
        grid = self.query_one("#account-grid", Grid)
        w = grid.size.width or self.size.width - 36
        grid.styles.grid_size_columns = max(1, min(4, w // 42))

    def on_resize(self) -> None:
        if self.is_mounted:
            self.call_after_refresh(self._after_resize)

    def _after_resize(self) -> None:
        self._resize_grid()
        if (self.query_one("#tabs", TabbedContent).active == "sessions"
                and self._title_width() != getattr(self, "_title_w", None)):
            self._fill_sessions()

    # ---- models / projects
    def _fill_models(self) -> None:
        items = self.q.top(self.filters, "model", limit=200, metric=self.metric)
        table = self.query_one("#models-table", DataTable)
        table.clear()
        key = self.metric
        peak = max((float(m[key] if key != "sessions" else m["sessions"]) for m in items), default=0) or 1
        for m in items:
            hs = [h for h in m["harnesses"] if h]
            color = theme.hcolor(hs[0] if hs else None)
            ht = Text()
            for h in hs:
                ht.append("● ", style=theme.hcolor(h))
            ht.append(", ".join(theme.HARNESS_NAMES.get(h, h).split()[0] for h in hs), style=theme.MUTED)
            val = float(m[key] if key != "sessions" else m["sessions"])
            sel = self.filters.models is not None and m["key"] in self.filters.models
            table.add_row(
                Text(m["key"], style=f"bold {color}" if sel else color),
                ht,
                Text(f"{m['sessions']:,}", justify="right"),
                meter(val / peak, 24, color, empty="#1E2230"),
                Text(fmt_tokens(m["tokens"]), justify="right", style="bold"),
                Text(fmt_tokens(m["output"]), justify="right", style=theme.MUTED),
                Text(fmt_cost(m["cost"]), justify="right", style=theme.WARN if m["cost"] else theme.MUTED),
                Text(fmt_ago(m["last"]), justify="right", style=theme.MUTED),
                key=m["key"],
            )
        head = Text(f" {len(items)} models", style="bold")
        head.append(f"  ·  bars by {self.metric}  ·  click a row to filter to that model (again to clear)", style=theme.MUTED)
        self.query_one("#models-head", Static).update(head)

    def _fill_projects(self) -> None:
        items = self.q.top(self.filters, "project", limit=300, metric=self.metric)
        table = self.query_one("#projects-table", DataTable)
        table.clear()
        key = self.metric
        peak = max((float(m[key] if key != "sessions" else m["sessions"]) for m in items), default=0) or 1
        for m in items:
            hs = [h for h in m["harnesses"] if h]
            ht = Text()
            for h in hs:
                ht.append("● ", style=theme.hcolor(h))
            ht.append(", ".join(theme.HARNESS_NAMES.get(h, h).split()[0] for h in hs), style=theme.MUTED)
            color = theme.color_for_key(m["key"])
            val = float(m[key] if key != "sessions" else m["sessions"])
            table.add_row(
                Text(pretty_path(m["key"])[-36:], style=color),
                ht,
                Text(f"{m['sessions']:,}", justify="right"),
                meter(val / peak, 24, color, empty="#1E2230"),
                Text(fmt_tokens(m["tokens"]), justify="right", style="bold"),
                Text(fmt_cost(m["cost"]), justify="right", style=theme.WARN if m["cost"] else theme.MUTED),
                Text(fmt_ago(m["last"]), justify="right", style=theme.MUTED),
                key=m["key"],
            )
        head = Text(f" {len(items)} projects", style="bold")
        head.append("  ·  click a row to filter to that project (again to clear)", style=theme.MUTED)
        self.query_one("#projects-head", Static).update(head)

    # ---- live
    def _fill_live(self) -> None:
        items = self.q.live(self.live_map)
        box = self.query_one("#live-list", VerticalScroll)
        box.remove_children()
        labels = {a["key"]: a["label"] for a in self.q.accounts(Filters(range="all"))}
        now = time.time()
        cards = []
        for s in items:
            color = theme.hcolor(s.get("harness"))
            t = Text()
            t.append("● ", style=f"bold {theme.GOOD}")
            t.append(f"{theme.HARNESS_NAMES.get(s.get('harness'), s.get('harness'))}", style=f"bold {color}")
            t.append(f"   {short_project(s.get('project'))}", style=theme.color_for_key(s.get("project") or ""))
            t.append(f"   {labels.get(s.get('account'), '')}", style=theme.MUTED)
            info = s.get("live") or {}
            if info.get("pid"):
                t.append(f"   pid {info['pid']}", style=theme.MUTED)
            t.append(f"   active {fmt_ago(s.get('updated'), now)} ago\n", style=theme.GOOD)
            t.append(f"  {(s.get('title') or info.get('name') or s.get('uid'))[:100]}\n", style="bold")
            tl = s.get("timeline") or []
            series = [v for h, v in tl if h >= now - 24 * 3600]
            t.append("  24h ", style=theme.MUTED)
            t.append_text(spark(series or [0], 24, color))
            t.append(f"   last hour {fmt_tokens(s.get('recent'))}", style=theme.MUTED)
            t.append(f"   total {fmt_tokens(s.get('tokens'))}", style=theme.MUTED)
            models = s.get("models") or []
            if models:
                t.append(f"   {models[0]['model']}", style=theme.blend(color, "#FFFFFF", 0.35))
            card = Static(t, classes="live-card")
            card.uid = s.get("uid")  # type: ignore[attr-defined]
            cards.append(card)
        if not cards:
            cards.append(Static(Text("Nothing is running right now. Sessions show up here while a harness is writing to them.", style=theme.MUTED), classes="live-card"))
        box.mount_all(cards)
        head = Text(f" {len(items)} live sessions", style="bold")
        head.append(f"  ·  refreshes every {self.cfg.refresh_seconds}s  ·  click a card for details", style=theme.MUTED)
        self.query_one("#live-head", Static).update(head)

    # ------------------------------------------------------------------ events
    @on(TabbedContent.TabActivated)
    def _tab_changed(self, event: TabbedContent.TabActivated) -> None:
        self.refresh_data()
        target = {"sessions": "#sessions-table", "models": "#models-table", "projects": "#projects-table"}.get(
            event.pane.id or ""
        )
        if target and not isinstance(self.focused, Input):
            self.query_one(target).focus()

    @on(FilterPanel.Changed)
    def _filter_changed(self, event: FilterPanel.Changed) -> None:
        a, v = event.attr, event.value
        if a == "range":
            self.filters = self.filters.with_range(v)
        elif a == "metric":
            self.metric = v
        elif a == "search":
            self.filters = replace(self.filters, search=v or "")
        elif a == "clear":
            self.action_clear_filters()
            return
        elif a in ("harnesses", "accounts", "models"):
            self.filters = replace(self.filters, **{a: v})
        self.refresh_data()

    @on(StackedBars.BarClicked)
    def _bar_clicked(self, event: StackedBars.BarClicked) -> None:
        if event.size == 86400:
            self.filters = self.filters.with_day(event.start)
        else:
            a = datetime.fromtimestamp(event.start)
            b = datetime.fromtimestamp(event.end)
            label = f"{a:%b %d}" + (f" {a:%H}–{b:%H}h" if event.size < 86400 else f"–{datetime.fromtimestamp(event.end - 1):%b %d}")
            self.filters = replace(self.filters, range=label, since=event.start, until=event.end)
        self.notify(f"Zoomed to {self.filters.range} — press t or pick a range to zoom out", timeout=3)
        self.refresh_data()

    @on(BarList.ItemClicked)
    def _item_clicked(self, event: BarList.ItemClicked) -> None:
        attr = {"model": "models", "account": "accounts", "project": "projects"}[event.dim]
        self.filters = self.filters.only(attr, event.key)
        self.refresh_data()

    @on(AccountCard.Picked)
    def _account_picked(self, event: AccountCard.Picked) -> None:
        self.filters = self.filters.only("accounts", event.key)
        self.refresh_data()

    @on(DataTable.RowSelected)
    def _row_selected(self, event: DataTable.RowSelected) -> None:
        tid = event.data_table.id
        key = event.row_key.value
        if tid == "sessions-table":
            self.open_session(key)
        elif tid == "models-table":
            self.filters = self.filters.only("models", key)
            self.refresh_data()
        elif tid == "projects-table":
            self.filters = self.filters.only("projects", key)
            self.refresh_data()

    @on(DataTable.HeaderSelected, "#sessions-table")
    def _header(self, event: DataTable.HeaderSelected) -> None:
        key = event.column_key.value
        if key == "live":
            return
        cur, desc = self.sort
        self.sort = (key, not desc if key == cur else key not in ("title", "harness", "account", "project", "model"))
        self._fill_sessions()

    def on_click(self, event) -> None:
        w = event.widget
        while w is not None and not hasattr(w, "uid"):
            w = w.parent
        if w is not None and getattr(w, "uid", None) and "live-card" in w.classes:
            self.open_session(w.uid)

    def open_session(self, uid: str) -> None:
        s = self.q.session(uid)
        if s is None:
            return
        accts = {a["key"]: a["label"] for a in self.q.accounts(Filters(range="all"))}
        label = accts.get(s.get("account")) or self.q.label(s.get("account"))

        def done(result: str | None) -> None:
            if not result:
                return
            kind, _, value = result.partition(":")
            if kind == "filter-project":
                self.filters = self.filters.only("projects", value)
            elif kind == "filter-account":
                self.filters = self.filters.only("accounts", value)
            self.refresh_data()

        self.push_screen(SessionDetail(s, label), done)

    # ------------------------------------------------------------------ actions
    def action_tab(self, tab: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab

    def action_cycle_range(self) -> None:
        cur = self.filters.range
        nxt = RANGES[(RANGES.index(cur) + 1) % len(RANGES)] if cur in RANGES else "30d"
        self.filters = self.filters.with_range(nxt)
        self.refresh_data()

    def action_cycle_metric(self) -> None:
        self.metric = METRICS[(METRICS.index(self.metric) + 1) % len(METRICS)]
        self.refresh_data()

    def action_search(self) -> None:
        self.query_one("#search").focus()

    def action_unfocus(self) -> None:
        self.set_focus(None)

    def action_clear_filters(self) -> None:
        r = self.filters.range if self.filters.range in RANGES else "30d"
        self.filters = Filters.for_range(r)
        try:
            inp = self.query_one("#search", Input)
            with inp.prevent(Input.Changed):
                inp.value = ""
        except Exception:  # noqa: BLE001
            pass
        self.refresh_data()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_rename(self) -> None:
        w = self.focused
        if not isinstance(w, AccountCard):
            self.notify("Focus an account card first (Accounts tab, click or tab to it).", timeout=3)
            return
        key = w.acct["key"]

        def done(value: str | None) -> None:
            if value is None:
                return
            self.cfg.set_label(key, value)
            self.q.labels = self.cfg.labels
            self._account_keys = []
            self.refresh_data()

        self.push_screen(RenameAccount(key, self.cfg.labels.get(key, w.acct["label"])), done)


def run(demo: bool = False) -> None:
    AgentMon(demo=demo).run()
