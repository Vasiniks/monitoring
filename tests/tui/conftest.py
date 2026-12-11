"""What the tests of the tabs share: a view model of the demo data.

The demo store is built once for the run and only read; every test gets a view model of its own.

Most tests look at the screen as it stands once nothing moves any more. So by default no clock of
the motion is ever started here (``clocks_stay_off``): the app opens complete, a tab switch and
help are there at once, and the water and its timer run as always. A test of the motion itself
asks for the ``moving`` fixture and gets the clocks as the app has them.
"""

from __future__ import annotations

import pytest

from agentmon.demo import LABELS, build_demo_store
from agentmon.query import Query
from agentmon.tui.model import LiveTracker, ViewModel, build_view_model
from agentmon.tui.state import UiState

_demo: tuple[Query, dict] | None = None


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


def demo_query() -> tuple[Query, dict]:
    """The demo store's query, with the demo's account names, and its live sessions."""
    global _demo
    if _demo is None:
        store, live = build_demo_store()
        _demo = Query(store.reader(), dict(LABELS)), live
    return _demo


def vm_with(st: UiState) -> ViewModel:
    """The fixture's view model, built again for the state ``st``: its filters, its search, its open details."""
    q, live = demo_query()
    return build_view_model(q, st, live, LiveTracker(), True)


@pytest.fixture
def vm_fixture() -> ViewModel:
    """The demo data as the app first shows it: ``UiState()`` and a fresh ``LiveTracker``."""
    return vm_with(UiState())


def demo_frame_180x52():
    """The demo dashboard as the app first draws it, in a 180 x 52 ``Buffer``: the data layer the water swims behind."""
    from agentmon.tui.cells import Buffer
    from agentmon.tui.views import draw_screen

    buf = Buffer(180, 52)
    draw_screen(buf, vm_with(UiState()), UiState(), "octant", "blocks")
    return buf
