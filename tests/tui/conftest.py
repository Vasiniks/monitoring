"""What the tests of the tabs share: a view model of the demo data, read at one fixed time.

The demo store is built once for the run and only read; every test gets a view model of its own.

The demo's data follows the clock: which sessions are today's, how many fall in a range, which
account leads on a device. So the tests do not read the time of day. ``pinned_now()`` is the one
moment the demo store is made for and every view model is read at, 15:00 local on 9 December 2026,
and it is handed to them as their ``now``: ``demo_store``, ``demo_query``, ``vm_with``,
``demo_vm_of`` and ``demo_app`` all pass it on. Nothing here patches ``time.time``.
``clock_at("00:05")`` moves the pin to another time of that day for a ``with`` block, with a demo
store of its own; ``AGENTMON_TEST_CLOCK=23:30`` moves it for a whole run. test_clock.py uses the
first to run the tests that once failed at some hours at four times of day.

Most tests look at the screen as it stands once nothing moves any more. So by default no clock of
the motion is ever started here (``clocks_stay_off``): the app opens complete, a tab switch and
help are there at once, and the water and its timer run as always. A test of the motion itself
asks for the ``moving`` fixture and gets the clocks as the app has them.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime

import pytest

from agentmon.demo import LABELS, build_demo_store
from agentmon.query import Query
from agentmon.tui.model import LiveTracker, ViewModel, build_view_model
from agentmon.tui.state import UiState

PINNED_DAY = (2026, 12, 9)      # a Wednesday
PINNED_TIME = "15:00"           # local time


def time_of_pinned_day(hhmm: str) -> float:
    """``hhmm`` (``"15:00"``) on the pinned day, local time, as a timestamp."""
    hour, minute = (int(n) for n in hhmm.split(":"))
    return datetime(*PINNED_DAY, hour, minute).timestamp()


_now: float = time_of_pinned_day(os.environ.get("AGENTMON_TEST_CLOCK") or PINNED_TIME)
_demos: dict[float, tuple[Query, dict]] = {}     # a demo store per pinned time, built when first asked for


def pinned_now() -> float:
    """The time the tests' demo data is made for and read at. Never the time of day the tests run at."""
    return _now


@contextmanager
def clock_at(hhmm: str):
    """Inside the block the pin is ``hhmm`` on the pinned day: the demo store is one made for that
    time, and the view models and apps of this module are read at it."""
    global _now
    was, _now = _now, time_of_pinned_day(hhmm)
    try:
        yield _now
    finally:
        _now = was


@pytest.fixture
def moving() -> None:
    """For a test of the motion itself: the clocks start as they do in the app."""


@pytest.fixture(autouse=True)
def clocks_stay_off(request, monkeypatch) -> None:
    """No opening, no nudge and no unfolding in the middle of a test that is about something else."""
    if "moving" in request.fixturenames:
        return
    monkeypatch.setattr("agentmon.tui.app.opened", lambda st, now: st)
    monkeypatch.setattr("agentmon.tui.state._clocked", lambda old, new, now: new)


def demo_store(**kw):
    """A demo store of the test's own, made for the pinned time: ``(store, live)``, as ``build_demo_store``."""
    return build_demo_store(now=pinned_now(), **kw)


def demo_query() -> tuple[Query, dict]:
    """The demo store's query, with the demo's account names, and its live sessions."""
    if _now not in _demos:
        store, live = demo_store()
        _demos[_now] = Query(store.reader(), dict(LABELS)), live
    return _demos[_now]


def demo_vm_of(q: Query, st, live: dict, **kw) -> ViewModel:
    """A view model of demo data in ``q`` for the state ``st``, read at the pinned time."""
    return build_view_model(q, st, live, LiveTracker(), True, now=pinned_now(), **kw)


def vm_with(st: UiState) -> ViewModel:
    """The fixture's view model, built again for the state ``st``: its filters, its search, its open details."""
    q, live = demo_query()
    return demo_vm_of(q, st, live)


def demo_app(**kw):
    """The app on demo data whose clock stands at the pinned time: ``AgentMon(demo=True, clock=...)``.
    A test that moves the time passes its own ``clock``."""
    from agentmon.tui.app import AgentMon

    kw.setdefault("clock", pinned_now)
    return AgentMon(demo=True, **kw)


@pytest.fixture
def vm_fixture() -> ViewModel:
    """The demo data as the app shows it on the last 30 days: ``UiState(range="30d")`` and a fresh ``LiveTracker``."""
    return vm_with(UiState(range="30d"))


def demo_frame_180x52():
    """The demo dashboard as the app first draws it, in a 180 x 52 ``Buffer``: the data layer the water swims behind."""
    from agentmon.tui.cells import Buffer
    from agentmon.tui.views import draw_screen

    buf = Buffer(180, 52)
    draw_screen(buf, vm_with(UiState()), UiState(), "octant", "blocks")
    return buf
