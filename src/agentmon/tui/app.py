"""The mntr app: one ``Canvas``, the UI state, and the scans that feed it.

The app holds a ``UiState`` and a ``ViewModel``. A key or a click gives a new state
(``state.apply_key``, ``state.apply_action``). A state that reads other data, a finished scan
and a rename build a new view model; everything else only draws the frame again, as does the
clock once a second. The frame is drawn into a ``Buffer`` by ``views.draw_screen`` and handed
to the canvas, which repaints the rows that changed.

Two things move outside the water: a changed digit of the big number brightens, and today's
end of the model charts grows. A short timer runs only while one of them does, and never
with ``motion = "still"`` (or ``AGENTMON_MOTION=still``).

On demo data the live sessions work: ``demo.DemoLive`` writes a made-up batch of tokens to
one of them every few seconds, off the same one-second tick as the clock.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable

from textual import events, work
from textual.app import App, ComposeResult
from textual.timer import Timer

from .. import config
from ..collectors import build, live_sessions, scan_all
from ..query import Query
from ..store import Store
from .calendar import day_span
from .canvas import Canvas
from .cells import Buffer
from .glyphs import detect_glyphs, detect_hero_font
from .hero import DigitFlash, hero_text
from .layout import dashboard_layout
from .model import LiveTracker, ViewModel, build_view_model
from .modelchart import TodayGrow
from .palette import C
from .state import SESSIONS, UiState, apply_action, apply_key
from .views import draw_screen, tab_rows

MOTION_FPS = 30


class AgentMon(App):
    TITLE = "mntr"
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {C["bg0"]}; }}
    """

    def __init__(self, demo: bool = False, store: Store | None = None, collectors=None, live: dict | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        """``clock`` gives the time of the frame and of the demo's batches; tests pass their own."""
        super().__init__()
        self.cfg = config.load()
        self.demo = demo
        self.clock = clock
        self.demo_live = None
        if demo and store is None:
            from ..demo import DemoLive, build_demo_store

            store, live = build_demo_store()
            collectors = []
            self.demo_live = DemoLive(store, live, clock())
        self.store = store or Store()
        self.collectors = collectors if collectors is not None else build(self.cfg)
        self.q = Query(self.store.reader(), self.cfg.labels)
        self.live_map: dict[str, dict] = live or {}
        self.scanning = False
        self.progress_msg = ""
        self.scan_error: dict = {}
        self._writer: Store | None = None
        self._last_progress = 0.0

        env = os.environ
        self.gs = detect_glyphs(env, sys.platform, getattr(sys.stdout, "encoding", None), self.cfg.glyphs)
        self.hero_font = detect_hero_font(env, sys.platform)
        self.still = "still" in (self.cfg.motion, (env.get("AGENTMON_MOTION") or "").strip().lower())

        self.st = UiState()
        self.tracker = LiveTracker()
        if self.demo_live is not None:                  # the demo opens on work under way, as the mockup does
            self.tracker.per_min = self.demo_live.typical_rate
        self.vm: ViewModel | None = None
        self._flash = DigitFlash()
        self._grow = TodayGrow()
        self._anim: Timer | None = None
        self._canvas: Canvas | None = None

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        yield Canvas()

    def on_mount(self) -> None:
        self._canvas = self.query_one(Canvas)
        self.set_interval(1.0, self._tick)
        if self.collectors:
            self.set_interval(self.cfg.refresh_seconds, self.action_rescan)
        self._rebuild()
        if self.collectors:
            self.action_rescan()

    def on_canvas_resized(self) -> None:
        self._draw()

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
        if self._status():                  # shown only while the first scan fills an empty index
            self._draw()

    def _scan_done(self, report: dict, live: dict) -> None:
        self.scanning = False
        self.progress_msg = ""
        self.live_map = live
        self.scan_error = report.get("errors") or {}
        self._rebuild()

    def action_pull(self) -> None:
        """Pull from the linked devices now. Linking is not built yet, so there is nothing to pull."""

    def _status(self) -> str:
        """A note for the dashboard's title rule: a scan that failed, or the first scan running."""
        if self.scan_error:
            return ", ".join(sorted(self.scan_error)) + " scan failed"
        if self.scanning and self.vm is not None and not self.vm.alltime.get("tokens"):
            return f"scanning {self.progress_msg}".rstrip()
        return ""

    # ------------------------------------------------------------------ data and frame
    def _rebuild(self) -> None:
        """Read the data for the current state again, then draw."""
        self.vm = build_view_model(self.q, self.st, self.live_map, self.tracker, self.demo)
        self.vm.now = self.clock()
        self.tracker.update({s["uid"]: s.get("tokens") or 0 for s in self.vm.live}, self.vm.now)
        self.vm.tokens_per_min = self.tracker.per_min
        self._draw()

    def _tick(self) -> None:
        """Once a second: the clock and the texts that count time, and on demo data the batches that are due."""
        if self.vm is None:
            return
        now = self.clock()
        if self.demo_live is not None and self.demo_live.step(now):
            self._rebuild()                             # new tokens: the data is read again
            return
        self.vm.now = now
        self._draw()

    def _draw(self) -> None:
        """Draw the frame for the state and the view model and hand it to the canvas."""
        vm, canvas = self.vm, self._canvas
        if vm is None or canvas is None:
            return
        flash, grow, moving = None, 1.0, False
        if not self.still:
            now, key = time.monotonic(), self.st.data_key()
            flash = self._flash.update(hero_text(vm.alltime.get("tokens")), now, key)
            today = sum((row.get("series") or [0])[-1] or 0 for row in vm.models.get("rows") or [])
            grow = self._grow.update(today, now, key)
            moving = self.st.tab == 0 and (max(flash, default=0.0) > 0 or abs(grow - 1.0) > 1e-9)
        buf = Buffer(canvas.size.width, canvas.size.height)
        draw_screen(buf, vm, self.st, self.gs, self.hero_font, flash=flash, grow=grow, status=self._status())
        canvas.set_frame(buf)
        if moving and self._anim is None:
            self._anim = self.set_interval(1 / MOTION_FPS, self._draw)
        elif not moving and self._anim is not None:
            self._anim.stop()
            self._anim = None

    # ------------------------------------------------------------------ keys and clicks
    def _ctx(self) -> dict:
        """What ``apply_key`` cannot know from the state: what the data and the screen hold."""
        vm = self.vm
        if vm is None:
            return {}
        rows = tab_rows(vm, self.st.tab)
        row = rows[min(self.st.sel, len(rows) - 1)] if rows else None
        size = self._canvas.size if self._canvas is not None else self.size
        calendar = dashboard_layout(size.width, size.height)["calendar"]
        return {
            "harnesses": vm.harnesses,
            "devices": [d["id"] for d in vm.devices],
            "row": row[:2] if row else None,
            "label": row[2] if row else "",
            "rows": len(rows),
            "span": day_span(vm.daily, calendar[2]) if calendar else None,
        }

    def on_key(self, event: events.Key) -> None:
        """Every key the state has a use for is taken here, ahead of Textual's own bindings (tab, the arrows)."""
        st, effect = apply_key(self.st, event.key, self._ctx())
        if st is self.st and effect is None:
            return
        event.prevent_default()
        event.stop()
        self._apply(st, effect)

    def on_canvas_hit(self, message: Canvas.Hit) -> None:
        self._apply(*apply_action(self.st, message.action, self._ctx()))

    def _apply(self, st: UiState, effect) -> None:
        old, self.st = self.st, st
        if effect == "quit":
            self.exit()
            return
        if isinstance(effect, tuple) and effect[0] == "rename":
            self.cfg.set_label(effect[1], effect[2])
            self.q.labels = self.cfg.labels
            self._rebuild()
            return
        if effect == "rescan":
            self.action_rescan()
        elif effect == "pull":
            self.action_pull()
        elif effect == "copy":
            self._copy_resume()
        if st.data_key() != old.data_key():
            self._rebuild()
        elif st != old:
            self._draw()

    def _copy_resume(self) -> None:
        """Copy the selected session's resume command. Only this device's sessions can be resumed here."""
        if self.vm is None or self.st.tab != SESSIONS or not self.vm.sessions:
            return
        s = self.vm.sessions[min(self.st.sel, len(self.vm.sessions) - 1)]
        if s.get("resume") and not s.get("device"):
            self.copy_to_clipboard(s["resume"])


def run(demo: bool = False) -> None:
    AgentMon(demo=demo).run()
