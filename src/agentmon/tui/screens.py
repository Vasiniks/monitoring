"""Modal screens: session detail, rename account, help."""

from __future__ import annotations

from datetime import datetime

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static

from ..paths import pretty_path
from ..query import fmt_ago, fmt_cost, fmt_duration, fmt_tokens
from . import theme
from .charts import meter, spark


class SessionDetail(ModalScreen[str | None]):
    """Returns an action string ("filter-project:<p>", "filter-account:<k>") or None."""

    BINDINGS = [
        Binding("escape,q", "dismiss(None)", "close"),
        Binding("y", "copy", "copy resume command"),
    ]

    DEFAULT_CSS = """
    SessionDetail { align: center middle; background: $background 60%; }
    SessionDetail > Vertical {
        width: 96; max-width: 95%; height: auto; max-height: 90%;
        border: round $accent; background: $surface; padding: 0 2;
    }
    SessionDetail VerticalScroll { height: auto; max-height: 100%; }
    SessionDetail .buttons { height: 3; margin: 1 0 0 0; }
    SessionDetail Button { margin: 0 1 0 0; min-width: 12; }
    """

    def __init__(self, s: dict, account_label: str) -> None:
        super().__init__()
        self.s = s
        self.account_label = account_label

    def compose(self) -> ComposeResult:
        s = self.s
        with Vertical() as v:
            v.border_title = f"[b]{(s.get('title') or s.get('sid') or '')[:80]}[/b]"
            v.border_subtitle = "esc close · y copy resume command"
            with VerticalScroll():
                yield Static(self._body(), id="body")
            with Horizontal(classes="buttons"):
                if s.get("resume"):
                    yield Button("Copy resume", id="copy", variant="primary")
                if s.get("project"):
                    yield Button("Filter to project", id="project")
                yield Button("Filter to account", id="account")
                yield Button("Close", id="close")

    def _body(self) -> Text:
        s = self.s
        color = theme.hcolor(s.get("harness"))
        t = Text()

        def kv(k: str, v, style: str = "") -> None:
            t.append(f"{k:<13}", style=theme.MUTED)
            t.append(f"{v}", style=style)

        t.append("● ", style=color)
        t.append(theme.HARNESS_NAMES.get(s.get("harness"), s.get("harness") or ""), style=f"bold {color}")
        t.append("    ")
        t.append(self.account_label, style="bold")
        models = s.get("models") or []
        if models:
            t.append("    " + models[0]["model"], style=theme.blend(color, "#FFFFFF", 0.3))
            if len(models) > 1:
                t.append(f"  (+{len(models) - 1} more)", style=theme.MUTED)
        t.append("\n\n")
        kv("project", pretty_path(s.get("project")) or "–")
        if s.get("branch"):
            t.append("   ")
            kv("branch", s["branch"])
        t.append("\n")
        st, up = s.get("started"), s.get("updated")
        kv("started", datetime.fromtimestamp(st).strftime("%a %b %d %Y %H:%M") if st else "–")
        t.append("\n")
        kv("last active", f"{fmt_ago(up)} ago" if up else "–")
        t.append("   ")
        kv("duration", fmt_duration((up or 0) - (st or 0)) if st and up else "–")
        t.append("\n")
        kv("requests", f"{s.get('requests') or 0:,}")
        t.append("   ")
        kv("prompts", f"{s.get('prompts') or 0:,}")
        extra = s.get("extra") or {}
        if extra.get("subagents"):
            t.append("   ")
            kv("subagents", extra["subagents"])
        if extra.get("lines_added") or extra.get("lines_removed"):
            t.append("\n")
            kv("lines", "")
            t.append(f"+{extra.get('lines_added') or 0}", style=theme.GOOD)
            t.append(" / ")
            t.append(f"-{extra.get('lines_removed') or 0}", style=theme.BAD)
            if extra.get("files_changed"):
                t.append(f"  in {extra['files_changed']} files", style=theme.MUTED)
        t.append("\n\n")
        t.append("TOKENS\n", style=f"bold {theme.MUTED}")
        rows = [
            ("input", s.get("input") or 0),
            ("output", s.get("output") or 0),
            ("cache read", s.get("cache_read") or 0),
            ("cache write", s.get("cache_write") or 0),
        ]
        peak = max(v for _, v in rows) or 1
        for name, v in rows:
            t.append(f"  {name:<12}", style=theme.MUTED)
            t.append_text(meter(v / peak, 40, color, empty="#1E2230"))
            t.append(f" {fmt_tokens(v):>8}\n")
        if s.get("reasoning"):
            t.append(f"  {'(reasoning)':<12}", style=theme.MUTED)
            t.append(f"{fmt_tokens(s['reasoning'])} of output\n", style=theme.MUTED)
        src = {"reported": "reported by harness", "estimated": "estimated at API list prices"}.get(
            s.get("cost_source") or "", "no price data"
        )
        t.append(f"  {'cost':<12}", style=theme.MUTED)
        t.append(fmt_cost(s.get("cost")), style=f"bold {theme.WARN}")
        t.append(f"  ({src})\n", style=theme.MUTED)
        if len(models) > 1:
            t.append("\nMODELS\n", style=f"bold {theme.MUTED}")
            mp = max(m["tokens"] or 0 for m in models) or 1
            for m in models[:8]:
                t.append(f"  {m['model'][:30]:<31}", style=theme.color_for_key(m["model"]))
                t.append_text(meter((m["tokens"] or 0) / mp, 24, theme.color_for_key(m["model"]), empty="#1E2230"))
                t.append(f" {fmt_tokens(m['tokens']):>8} {fmt_cost(m['cost']):>9}\n")
        tl = s.get("timeline") or []
        if tl:
            t.append("\nACTIVITY", style=f"bold {theme.MUTED}")
            t.append("  tokens per hour\n", style=theme.MUTED)
            h0, h1 = tl[0][0], tl[-1][0]
            n = int((h1 - h0) // 3600) + 1
            series = [0.0] * n
            for h, v in tl:
                series[int((h - h0) // 3600)] += v or 0
            t.append("  ")
            t.append_text(spark(series, min(80, max(10, n)), color))
            t.append("\n")
            t.append(f"  {datetime.fromtimestamp(h0):%b %d %H:%M}", style=theme.MUTED)
            t.append(f"  →  {datetime.fromtimestamp(h1):%b %d %H:%M}\n", style=theme.MUTED)
        if s.get("first_prompt"):
            t.append("\nFIRST PROMPT\n", style=f"bold {theme.MUTED}")
            t.append(f"  {s['first_prompt'][:500]}\n")
        t.append("\n")
        if s.get("resume"):
            kv("resume", s["resume"], style=f"bold {theme.ACCENT}")
            t.append("\n")
        if s.get("path"):
            kv("source", pretty_path(s["path"]), style=theme.MUTED)
            t.append("\n")
        if extra.get("version"):
            kv("version", extra["version"], style=theme.MUTED)
            t.append("\n")
        kv("session id", s.get("sid") or "", style=theme.MUTED)
        return t

    def action_copy(self) -> None:
        if self.s.get("resume"):
            self.app.copy_to_clipboard(self.s["resume"])
            self.notify(f"Copied: {self.s['resume']}", title="clipboard")

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "copy":
            self.action_copy()
        elif bid == "project":
            self.dismiss(f"filter-project:{self.s.get('project')}")
        elif bid == "account":
            accts = self.s.get("accounts") or [self.s.get("account")]
            self.dismiss(f"filter-account:{accts[0]}")
        else:
            self.dismiss(None)


class RenameAccount(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]
    DEFAULT_CSS = """
    RenameAccount { align: center middle; background: $background 60%; }
    RenameAccount > Vertical { width: 64; height: auto; border: round $accent; background: $surface; padding: 1 2; }
    RenameAccount Input { margin: 1 0 0 0; }
    """

    def __init__(self, key: str, current: str) -> None:
        super().__init__()
        self.key, self.current = key, current

    def compose(self) -> ComposeResult:
        with Vertical() as v:
            v.border_title = "Rename account"
            yield Label(Text.assemble(("account  ", theme.MUTED), (self.key, "bold")))
            yield Label(Text("Enter a friendly name; leave empty to reset.", style=theme.MUTED))
            yield Input(value=self.current, id="name")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Input.Submitted)
    def _submit(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)


HELP = """\
[b]Navigation[/b]
  1 … 6         switch tab (Overview, Sessions, Accounts, Models, Projects, Live)
  tab / ⇧tab    move focus          mouse   click anything
  enter         open session        esc     close dialog

[b]Filtering[/b]
  t             cycle time range    m       cycle metric (tokens/cost/output/sessions)
  /             search              c       clear all filters
  click a chart bar → zoom to that period
  click a model / project / account → filter to it (click again to clear)

[b]Accounts[/b]
  e             rename focused account (saved to labels.json)

[b]Other[/b]
  r             rescan now          ctrl+p  command palette (themes, screenshot)
  ?             this help           q       quit

Costs for Claude Code are estimates at API list prices (subscriptions are not
billed per token). OpenCode costs are what OpenCode itself recorded.
"""


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,question_mark", "dismiss(None)", "close")]
    DEFAULT_CSS = """
    HelpScreen { align: center middle; background: $background 60%; }
    HelpScreen > Vertical { width: 84; height: auto; border: round $accent; background: $surface; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        with Vertical() as v:
            v.border_title = "agentmon · keys"
            yield Static(HELP)

    def on_click(self) -> None:
        self.dismiss(None)
