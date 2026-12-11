"""The mntr app: one ``Canvas``, the UI state, and the scans that feed it.

The app holds a ``UiState`` and a ``ViewModel``. A key or a click gives a new state
(``state.apply_key``, ``state.apply_action``). A state that reads other data, a finished scan
and a rename build a new view model; everything else only draws the frame again, as does the
clock once a second. The frame is drawn into a ``Buffer`` by ``views.draw_screen`` and handed
to the canvas, which repaints the rows that changed.

Behind the data is the water (``water.World``, drawn by ``water.draw_water`` into the canvas's
water layer). After every data frame it is told where the open cells are, and after every read
of the data which sessions are live, what they just used and the tokens per minute. A timer
moves it on ``WATER_FPS`` times a second and repaints the rows that changed. A terminal of
another size gets a new water.

Outside the water, motion is clocks (``motion.py``): the state holds the moments the screen
opened, a tab came in, the tab was switched, an overlay opened and a pull landed, and a frame is
drawn for the time since them. With the first frame that has a size, and again on ``r``, the
opening plays: the water fills the tank and the bars arrive. A changed digit of the big number
also brightens, and today's end of the model charts grows. A short timer draws frames only
while a frame says that something in it is still under way (``Motion.busy``), or one of those
two is; then it is stopped. The water's own timer carries the tank filling.

With ``motion = "still"`` (or ``AGENTMON_MOTION=still``) nothing moves and no timer of either
kind runs: no clock is started, every frame is drawn complete, and the water is run for six
seconds and drawn once, and again only when the tab or the set of live sessions changes. ``M``
switches between the two while the app runs; the setting on disk stays as it is.

On demo data the live sessions work: ``demo.DemoLive`` writes a made-up batch of tokens to
one of them every few seconds, off the same one-second tick as the clock.

A toast is a short note at the bottom right: what ``y`` copied, what ``p`` pulled, or that a
label could not be saved. It goes away by itself after ``TOAST_SECONDS``. It is not motion, so
it shows with ``motion = "still"`` too.

Linked to other devices (``mntr link``), the app pulls their rows every ``PULL_SECONDS`` and
when ``p`` is pressed, in a thread with a ``Store`` of its own. While this device's
``mntr serve`` runs, which pulls into the same index, it leaves the rows to it and asks the
devices only for their live sessions. After either the data is read again, and the sessions
live on the other devices join this device's: in the live panel under their device's name, and
in the water as fish. The demo pulls nothing.

A device in scope (``v``) that is unlinked while the app runs is not a device any more: at the
next read of the data the scope goes back to all devices, and a toast says so.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from textual import events, work
from textual.app import App, ComposeResult
from textual.timer import Timer

from .. import config
from ..collectors import build, live_sessions, scan_all
from ..query import TOKENS_SQL, Query
from ..store import Store
from ..sync import LinkConfig, puller
from .calendar import day_span
from .canvas import Canvas
from .cells import Buffer
from .glyphs import detect_glyphs, detect_hero_font
from .hero import DigitFlash, hero_text
from .layout import dashboard_layout
from .model import LiveTracker, ViewModel, build_view_model, peer_live_map, pull_log, record_pulls
from .modelchart import TodayGrow
from .motion import FILL_MS, OVERLAY_MS, Motion, Roller, progress
from .palette import C
from .state import (
    DASHBOARD,
    SESSIONS,
    UiState,
    apply_action,
    apply_key,
    apply_paste,
    at_rest,
    opened,
    pull_began,
    pull_ended,
    pulled,
)
from .views import draw_screen, tab_rows
from .views.tabs import HELP_DIM, device_name
from .water import World, draw_water, ground_colors, surface

MOTION_FPS = 30
WATER_FPS = 15
WATER_WARM = 6.0        # seconds the water has swum before its first frame, so the fish are in place
QUIET_SCHOOL = 0.55     # the share of the school on show off the dashboard
TOAST_SECONDS = 2.6
PULL_SECONDS = 30       # between two pulls from the linked devices, like ``mntr serve``
SCOPE_GONE = "that device is no longer linked · showing all devices"


@dataclass(frozen=True)
class Pulled:
    """What a pull came to. It never holds the key, an address or the text of an error."""

    status: str                 # "pulled", "unlinked" (no key), "serve" (mntr serve pulls the rows) or "failed"
    devices: int = 0            # the linked devices
    reached: int = 0            # those that answered
    rows: int = 0               # the rows they sent
    live: dict[str, list[dict]] = field(default_factory=dict)   # their live sessions, by device id
    tokens: dict[str, int] = field(default_factory=dict)        # tokens newly inserted, by device id

    def words(self) -> str:
        """The toast after ``p``."""
        if self.status == "unlinked":
            return "not linked · run mntr link"
        if self.status == "serve":
            return "mntr serve is already pulling"
        if self.status != "pulled":
            return "pull failed"
        if not self.devices:
            return "no linked devices found"
        if not self.reached:
            return "no linked device answered"
        of = f" of {self.devices}" if self.reached < self.devices else ""
        return f"pulled {self.reached}{of} device{'' if self.devices == 1 else 's'}"


def _device_tokens(into: Store) -> dict[str, int]:
    """All-time tokens per device id in the index."""
    return {r[0]: int(r[1] or 0) for r in into.conn.execute(
        f"SELECT u.device, sum({TOKENS_SQL}) FROM usage u GROUP BY u.device")}


def pull_linked(store: Callable[[], Store], device_id: str) -> Pulled:
    """Pull from the linked devices once, for the device ``device_id``. ``store`` gives the
    ``Store`` to write to, and is asked for it only when there is a pull to do. Run it off the
    UI thread: it waits for Tailscale and the network.

    Not linked, it asks nobody: no Tailscale and no network call. While this device's own
    ``mntr serve`` runs, the rows are left to it, which pulls into the same index, and only the
    devices' live sessions are asked for: those are kept by the process that asked.
    """
    link = LinkConfig.load()
    key = link.key
    if not key:
        return Pulled("unlinked")
    if puller.local_serve_running(key, device_id):
        live = puller.fetch_peer_live(link, key, device_id=device_id)
        return Pulled("serve", live={pid: found for pid, found in live.items() if found})
    into = store()
    before = _device_tokens(into)
    rows = puller.pull_all(into, link, key)
    after = _device_tokens(into)
    gained = {pid: after.get(pid, 0) - before.get(pid, 0) for pid in rows}
    synced = {r[0] for r in into.conn.execute("SELECT id FROM devices WHERE state='synced'")}
    live = {pid: found for pid, found in puller.peer_live().items() if pid in rows and found}
    return Pulled("pulled", len(rows), len(synced & set(rows)), sum(rows.values()), live,
                  {pid: max(0, n) for pid, n in gained.items() if pid in synced})


class AgentMon(App):
    TITLE = "mntr"
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {C["bg0"]}; }}
    """

    def __init__(self, demo: bool = False, store: Store | None = None, collectors=None, live: dict | None = None,
                 clock: Callable[[], float] = time.time,
                 mono: Callable[[], float] = time.monotonic) -> None:
        """``clock`` gives the time of the frame and of the demo's batches; tests pass their own.
        ``mono`` is the steady clock all motion is timed by, in seconds; tests pass their own."""
        super().__init__()
        self.cfg = config.load()
        self.demo = demo
        self.clock = clock
        self.mono = mono
        self.demo_live = None
        if demo and store is None:
            from ..demo import DemoLive, build_demo_store

            now = clock()
            store, live = build_demo_store(now=now)
            collectors = []
            self.demo_live = DemoLive(store, live, now)
        self.store = store or Store()
        self.collectors = collectors if collectors is not None else build(self.cfg)
        self.q = Query(self.store.reader(), self._labels())
        self.live_map: dict[str, dict] = live or {}
        self.peer_live: dict[str, list[dict]] = {}      # the linked devices' live sessions, as last pulled
        self.pulling = False
        self._pull_asked = False                        # ``p`` waits for the pull under way: it gets a toast
        self._pull_status = "unlinked"                  # what the last pull came to; none yet is no link yet
        self.pull_log = pull_log()                      # the PullEvents of the last pulls, for the view model
        self._pull_store: Store | None = None           # the puller's own connection, never the scanner's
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
        self._roller = Roller()                         # the numbers on their way to a new value
        self._opened = False                            # whether the opening has started: it does with the first frame
        self._anim: Timer | None = None
        self._canvas: Canvas | None = None
        self.world: World | None = None                 # the water, once the canvas has a size
        self._water_key: tuple | None = None            # what the water was made for
        self._water_timer: Timer | None = None
        self._water_at = 0.0                            # when it was last moved on
        self._open: list[list[bool]] | None = None      # the open cells of the data frame on show
        self._open_of: Buffer | None = None             # the frame they were last checked against
        self._ground_key: tuple | None = None           # the rows and the dimming the canvas's ground is for
        self.toast = ""
        self._toast_timer: Timer | None = None

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        yield Canvas()

    def on_mount(self) -> None:
        self._canvas = self.query_one(Canvas)
        self.set_interval(1.0, self._tick)
        if self.collectors:
            self.set_interval(self.cfg.refresh_seconds, self.action_rescan)
        self._rebuild()
        if not self.still:
            self._water_timer = self.set_interval(1 / WATER_FPS, self._swim)
        if self.collectors:
            self.action_rescan()
        if not self.demo:
            self.set_interval(PULL_SECONDS, self._pull_due)
            self._pull_due()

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

    # ------------------------------------------------------------------ pulling
    def action_pull(self) -> None:
        """``p``: pull from the linked devices now, and say in a toast what came of it."""
        if self.demo:
            self._show_toast("the demo has nothing to pull")
            return
        self._pull_asked = True
        self._show_toast("pulling…")
        self._pull_due()

    def _pull_due(self) -> None:
        """Start a pull unless one is under way. Every ``PULL_SECONDS``, and at once for ``p``."""
        if self.demo or self.pulling:
            return
        self.pulling = True
        if self._pull_status in ("pulled", "serve"):    # linked, as far as the last pull knew: the devices say so
            self.st = pull_began(self.st, self._now())
            self._draw()
        self._pull()

    @work(thread=True, group="pull", exit_on_error=False)
    def _pull(self) -> None:
        try:
            result = pull_linked(self._puller_store, self.store.device_id)
        except Exception:  # noqa: BLE001 - never the detail: it could hold the key or a peer's data
            result = Pulled("failed")
        try:
            self.call_from_thread(self._pull_done, result)
        except Exception:  # noqa: BLE001 - the app is closing
            self.pulling = False

    def _puller_store(self) -> Store:
        """The puller's own ``Store`` on the app's index, opened in its thread at the first pull."""
        if self._pull_store is None:
            self._pull_store = Store(self.store.path, device_id=self.store.device_id)
        return self._pull_store

    def _pull_done(self, result: Pulled) -> None:
        """Back on the UI thread. A pull changes the rows, the devices' states and who is live
        there, so the data is read again, as after a scan; so it is while ``mntr serve`` pulls
        the rows in this app's place. Peers' live sessions are those just asked for: after a
        pull that failed, or with no link, they are not known and none is shown."""
        asked, self.pulling, self._pull_asked = self._pull_asked, False, False
        changed = (result.status in ("pulled", "serve") or result.status != self._pull_status
                   or result.live != self.peer_live)
        self._pull_status, self.peer_live = result.status, result.live
        was, self.st = self.st, pull_ended(self.st)
        if result.tokens:
            record_pulls(self.pull_log, result.tokens, self.clock())
            for device in result.tokens:                # what landed: the device's line lights up
                self.st = pulled(self.st, device, self._now())
        if changed:
            self._rebuild()
        elif self.st is not was:
            self._draw()
        if asked:
            self._show_toast(result.words())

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
        live = {**peer_live_map(self.peer_live), **self.live_map}       # this device's own win a clash of uids
        self.vm = build_view_model(self.q, self.st, live, self.tracker, self.demo, self.pull_log, self.clock())
        gone = self._scope_gone()
        if gone:                                        # read again, for every device
            self.vm = build_view_model(self.q, self.st, live, self.tracker, self.demo, self.pull_log, self.clock())
        batches = self.tracker.update({s["uid"]: s.get("tokens") or 0 for s in self.vm.live}, self.vm.now)
        self.vm.tokens_per_min = self.tracker.per_min
        self._keep_details()
        self._draw(batches)
        if gone:
            self._show_toast(SCOPE_GONE)

    def _scope_gone(self) -> bool:
        """The device in scope is not among the devices any more: it was unlinked since. The filter
        bar's devices could not show such a scope, so it goes back to all devices, and a toast says so."""
        st, vm = self.st, self.vm
        if st.device == "all" or any((d.get("id") or "") == st.device for d in vm.devices):
            return False
        self.st = replace(st, device="all", sel=0)
        return True

    def _keep_details(self) -> None:
        """Open details stay with their session when the list changes under them, and close when it has left the list."""
        st, vm = self.st, self.vm
        if st.detail is None or st.tab != SESSIONS:
            return
        at = next((i for i, s in enumerate(vm.sessions) if s["uid"] == st.detail), None)
        if at is None or vm.detail is None:
            self.st, vm.detail = replace(st, detail=None), None
        elif at != st.sel:
            self.st = replace(st, sel=at)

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

    def _draw(self, batches: dict[str, int] | None = None) -> None:
        """Draw the frame for the state and the view model and hand it to the canvas.

        ``batches`` is given when the data was just read again: the tokens each live session
        got since the read before, for the water.
        """
        vm, canvas = self.vm, self._canvas
        if vm is None or canvas is None:
            return
        flash, grow, moving, now = None, 1.0, False, self._now()
        if not self._opened and canvas.size.width > 0 and canvas.size.height > 0:
            self._opened = True                         # the first frame there is room for: the opening starts with
            self.st = opened(self.st, now)              # it, not with the work before it. Still, it is simply there
        if now is not None:
            key = self.st.data_key()
            flash = self._flash.update(hero_text(vm.alltime.get("tokens")), now, key)
            today = sum((row.get("series") or [0])[-1] or 0 for row in vm.models.get("rows") or [])
            grow = self._grow.update(today, now, key)
            moving = self.st.tab == 0 and (max(flash, default=0.0) > 0 or abs(grow - 1.0) > 1e-9)
        motion = Motion(self.st, now, self._roller)     # still: no time, so everything is at its end
        buf = Buffer(canvas.size.width, canvas.size.height)
        draw_screen(buf, vm, self.st, self.gs, self.hero_font, flash=flash, grow=grow, status=self._status(),
                    toast=self.toast, motion=motion)
        canvas.set_frame(buf)
        self._water_frame(buf, batches)
        moving = moving or motion.busy                  # a clock that has not run out: another frame is due
        if moving and self._anim is None:
            self._anim = self.set_interval(1 / MOTION_FPS, self._draw)
        elif not moving and self._anim is not None:
            self._anim.stop()
            self._anim = None

    # ------------------------------------------------------------------ the water
    def _water_frame(self, buf: Buffer, batches: dict[str, int] | None) -> None:
        """After a data frame: tell the water where it may be and, after a read of the data, who is
        live and how busy it is. Then draw it. The first frame, a terminal of another size and
        another glyph set start a new water."""
        canvas, vm = self._canvas, self.vm
        cols, rows = buf.cols, buf.rows
        if canvas is None or vm is None or cols <= 0 or rows <= 0:
            return
        key: tuple = (cols, rows, self.gs)
        if self.still:      # no fish can swim in or out: another tab or other sessions are another still frame
            key += (self.st.tab, tuple(sorted(s["uid"] for s in vm.live)))
        world = self.world
        fresh = world is None or key != self._water_key
        if fresh:
            world = self.world = World(cols, rows, self.gs)
            self._water_key = key
            if canvas.water is None or (canvas.water.cols, canvas.water.rows) != (cols, rows):
                canvas.water = Buffer(cols, rows)
        world.quiet = 1.0 if self.st.tab == DASHBOARD else QUIET_SCHOOL
        # Most data frames move no open cell: the clock, a digit that brightens, help over the tab.
        # Then the mask is not built again and the water is not told: it keeps the list it has.
        moved = False
        if self._open is None or not buf.same_open(self._open_of):
            mask = buf.open_mask()
            if mask != self._open:                      # help holds the tab's mask: an equal one
                self._open, moved = mask, True
        self._open_of = buf
        if moved or fresh:
            world.set_open(self._open)
        if fresh or batches is not None:
            world.sync_sessions(vm.live, {} if fresh or self.still or batches is None else batches)
            world.set_rate(vm.tokens_per_min)
        if fresh:
            world.warm(WATER_WARM)
            self._water_at = self.mono()
        self._paint_water()

    def _swim(self) -> None:
        """A frame of the water: move it on by the time that passed and repaint the rows that changed."""
        if self.world is None or self.still:
            return
        now = self.mono()
        self.world.step(now - self._water_at)
        self._water_at = now
        self._paint_water()

    def _paint_water(self) -> None:
        """Draw the water into its layer. Open help, or the dashboard's details, sinks it toward the
        ground with everything else, as far as it has unfolded. At the opening the tank fills from
        the bottom."""
        canvas, world = self._canvas, self.world
        if canvas is None or world is None or canvas.water is None or self._open is None:
            return
        water, st, now = canvas.water, self.st, self._now()
        veil = 1.0 if st.help and st.details else progress(st.overlay_at, now, 0, OVERLAY_MS)   # help over the details: sunk already
        dim = HELP_DIM * veil if st.help or st.details else 0.0
        fill = progress(st.opened_at, now, 0, FILL_MS, "inout")
        key = (water.rows, dim, surface(water.rows, fill))
        if self._ground_key != key:
            self._ground_key = key
            canvas.ground = ground_colors(water.rows, dim, fill)
        canvas.water_rows_changed(draw_water(water, world, self._open, self.gs, dim, fill))

    # ------------------------------------------------------------------ motion
    def _now(self) -> float | None:
        """The time on the steady clock that motion is drawn for, or ``None`` while it is still."""
        return None if self.still else self.mono()

    def _toggle_motion(self) -> None:
        """``M``: motion full or still, from now on and until the app closes. Still stops both timers
        and every clock; full starts the water again and plays the opening."""
        self.still = not self.still
        self._roller.clear()
        self._flash, self._grow = DigitFlash(), TodayGrow()
        if self.still:
            for timer in (self._water_timer, self._anim):
                if timer is not None:
                    timer.stop()
            self._water_timer = self._anim = None
            self.st = at_rest(self.st)
        else:
            self._water_timer = self.set_interval(1 / WATER_FPS, self._swim)
            self.st = opened(self.st, self.mono())
        self._show_toast("motion: still" if self.still else "motion: full")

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
            "keys": [r[1] for r in rows],
            "span": day_span(vm.daily, calendar[2]) if calendar else None,
            "now": self._now(),
        }

    def on_key(self, event: events.Key) -> None:
        """Every key the state has a use for is taken here, ahead of Textual's own bindings (tab, the arrows)."""
        st, effect = apply_key(self.st, event.key, self._ctx())
        if st is self.st and effect is None:
            return
        event.prevent_default()
        event.stop()
        self._apply(st, effect)

    def on_paste(self, event: events.Paste) -> None:
        """A paste goes into the open input line. With none open it is ignored."""
        st = apply_paste(self.st, event.text)
        if st is not self.st:
            event.stop()
            self._apply(st, None)

    def on_canvas_hit(self, message: Canvas.Hit) -> None:
        self._apply(*apply_action(self.st, message.action, self._ctx()))

    def _apply(self, st: UiState, effect) -> None:
        old, self.st = self.st, st
        if effect == "quit":
            self.exit()
            return
        if isinstance(effect, tuple) and effect[0] == "rename":
            self._rename(effect[1], effect[2])
            return
        if effect == "rescan":
            self.action_rescan()
        elif effect == "pull":
            self.action_pull()
        elif effect == "copy":
            self._copy_resume()
        elif effect == "motion":
            self._toggle_motion()
            return
        if effect == "replay":                          # the opening again: every figure counts up, and no digit
            self._roller.clear()                        # is lit for it
            self._flash = DigitFlash()
        elif st.tab != old.tab:                         # another tab comes in: its own figures count up again
            self._roller.enter()
        if st.data_key() != old.data_key():
            self._rebuild()
        elif st != old:
            self._draw()

    def _rename(self, key: str, label: str) -> None:
        """Give the account ``key`` the name ``label`` (none: its own name again) and show it at once.

        A label that cannot be written to the config directory is not applied either: the
        screen would show a name that is gone at the next start.
        """
        labels = self.cfg.labels
        before = dict(labels)
        try:
            self.cfg.set_label(key, label)
        except OSError:
            labels.clear()
            labels.update(before)
            self._show_toast("couldn't save the label")
            return
        self.q.labels = self._labels()
        self._rebuild()

    def _labels(self) -> dict[str, str]:
        """The names the accounts were given. The demo's accounts have names of their own under them."""
        if not self.demo:
            return self.cfg.labels
        from ..demo import LABELS

        return {**LABELS, **self.cfg.labels}

    def _copy_resume(self) -> None:
        """Copy the selected session's resume command, the one whose details may be open, and say so.

        Only a session of this device can be resumed here. For one of another device the
        toast says which.
        """
        vm = self.vm
        if vm is None or self.st.tab != SESSIONS or not vm.sessions:
            return
        s = vm.sessions[min(self.st.sel, len(vm.sessions) - 1)]
        if s.get("device"):
            self._show_toast(f"resume is on {device_name(vm, s['device'])}")
        elif s.get("resume"):
            self.copy_to_clipboard(s["resume"])
            self._show_toast(f"copied: {s['resume']}")
        else:
            self._show_toast("this session has no resume command")

    # ------------------------------------------------------------------ toast
    def _show_toast(self, text: str) -> None:
        """Show ``text`` at the bottom right for ``TOAST_SECONDS``, in place of a toast that is still up."""
        if self._toast_timer is not None:
            self._toast_timer.stop()
        self.toast = text
        self._toast_timer = self.set_timer(TOAST_SECONDS, self._hide_toast)
        self._draw()

    def _hide_toast(self) -> None:
        self.toast, self._toast_timer = "", None
        self._draw()


def run(demo: bool = False) -> None:
    AgentMon(demo=demo).run()
