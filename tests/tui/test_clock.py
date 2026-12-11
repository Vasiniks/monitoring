"""The tests do not read the time of day.

The demo's data follows the clock, so a test of it used to pass at some hours and fail at others.
Now the demo store and every view model of the tests are made for one pinned moment that is
handed to them (conftest's ``pinned_now``), and nothing in them asks what time it is.

Three things are checked here:

- the pin is what the fixtures get, whatever the wall clock says: with ``time.time`` moved by
  days and hours the demo's view model and its screens are the same, cell for cell;
- the five tests that failed at some hours pass at 00:05, 09:00, 14:00 and 23:30, the pin moved
  with ``clock_at``;
- the app and the queries still follow the real time when they are handed none, so a user sees
  what they saw.
"""

from __future__ import annotations

import inspect
import time
from datetime import datetime

import pytest
import test_tabs
from conftest import PINNED_DAY, clock_at, demo_app, demo_query, demo_store, demo_vm_of, pinned_now, vm_with

from agentmon.query import Filters, Query
from agentmon.store import Store
from agentmon.tui.app import AgentMon
from agentmon.tui.cells import Buffer
from agentmon.tui.model import LiveTracker, build_view_model
from agentmon.tui.state import ACCOUNTS, DASHBOARD, DEVICES, MODELS, PROJECTS, SESSIONS, UiState
from agentmon.tui.views import draw_screen

HOURS = ("00:05", "09:00", "14:00", "23:30")
# The tests that followed the wall clock: each failed at one of these hours or more before the pin.
ONCE_FRAGILE = (
    test_tabs.test_view_model_counts_sessions_with_and_without_the_search,
    test_tabs.test_accounts_are_a_card_per_device_and_a_table,
    test_tabs.test_selected_account_is_marked_in_the_table_and_on_the_cards,
    test_tabs.test_one_project_fills_the_treemap,
    test_tabs.test_details_come_with_the_view_model,
)


def frame(vm, st) -> list[tuple]:
    b = Buffer(180, 52)
    draw_screen(b, vm, st, "octant", "blocks")
    return [b.get(x, y) for y in range(52) for x in range(180)]


def test_the_pin_is_one_afternoon_and_it_can_be_moved():
    at = datetime.fromtimestamp(pinned_now())
    assert (at.year, at.month, at.day) == PINNED_DAY
    before = pinned_now()
    with clock_at("00:05") as now:
        moved = datetime.fromtimestamp(pinned_now())
        assert now == pinned_now() and (moved.hour, moved.minute) == (0, 5) and moved.date() == at.date()
        assert vm_with(UiState()).now == now                             # the fixtures follow it
        assert demo_app().clock() == now
    assert pinned_now() == before and vm_with(UiState()).now == before   # and it is put back


@pytest.mark.parametrize("shift_hours", (-9.0, -15.0, 6.5, 24.0 * 40 + 11))
def test_the_demo_fixtures_do_not_follow_the_wall_clock(monkeypatch, shift_hours):
    """Whatever ``time.time`` says, a demo store made for the pin holds the same data, the view models
    read at the pin are the same, and so is every tab drawn from them."""
    store, live = demo_store(days=60)
    q = Query(store.reader())
    states = [UiState(tab=tab) for tab in (DASHBOARD, SESSIONS, DEVICES, ACCOUNTS, MODELS, PROJECTS)]
    states += [UiState(range="24h"), UiState(tab=SESSIONS, search="websocket"), UiState(device="win-desk")]
    want = [(vm := demo_vm_of(q, st, live), frame(vm, st)) for st in states]

    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + shift_hours * 3600)
    assert abs(time.time() - real() - shift_hours * 3600) < 5            # the wall clock is somewhere else now
    other, other_live = demo_store(days=60)                              # made again, at another time of day
    oq = Query(other.reader())
    assert other_live == live
    for st, (vm, cells) in zip(states, want):
        assert demo_vm_of(q, st, live) == vm                             # the same store, read again
        again = demo_vm_of(oq, st, other_live)                           # and the store made again
        assert again == vm and frame(again, st) == cells, st


@pytest.mark.parametrize("hhmm", HOURS)
@pytest.mark.parametrize("test", ONCE_FRAGILE, ids=lambda t: t.__name__)
def test_the_once_fragile_tests_pass_at_any_time_of_day(test, hhmm):
    """Just after midnight, in the morning, in the afternoon and late at night: the demo's ranking is
    another at each (which account leads, how many are used in the range, which session is live), and
    the tests hold at all of them."""
    with clock_at(hhmm):
        assert datetime.fromtimestamp(pinned_now()).strftime("%H:%M") == hhmm
        test(vm_with(UiState(range="30d")))


def test_the_demo_is_another_at_another_time_of_day():
    """What made the tests fragile: the demo store is not the same one an hour or a day part later."""
    q, live = demo_query()
    pinned = datetime.fromtimestamp(pinned_now()).strftime("%H:%M")      # 15:00, or where AGENTMON_TEST_CLOCK put it
    totals = {pinned: vm_with(UiState()).alltime["tokens"]}
    for hhmm in (h for h in (*HOURS, "15:00") if h != pinned):
        with clock_at(hhmm):
            oq, _ = demo_query()
            assert oq is not q                                           # a store of its own for that time
            totals[hhmm] = vm_with(UiState()).alltime["tokens"]
            assert demo_query()[0] is oq                                 # built once, then kept
    assert len(set(totals.values())) == len(totals)


def test_a_range_is_counted_back_from_the_time_it_is_handed():
    now = pinned_now()
    assert Filters.for_range("7d", now).since == now - 7 * 86400 == Filters().with_range("7d", now).since
    assert UiState(range="24h").filters(now).since == now - 86400
    assert Filters.for_range("all", now).since is None
    assert abs(Filters.for_range("7d").since - (time.time() - 7 * 86400)) < 5       # none handed: the time it is


def test_with_no_time_handed_the_app_follows_the_real_clock(tmp_path):
    """Nothing changed for a user: the app's clock is ``time.time`` unless a test passes its own, and a
    view model built with no ``now`` is read at the time it is."""
    assert inspect.signature(AgentMon.__init__).parameters["clock"].default is time.time
    assert inspect.signature(build_view_model).parameters["now"].default is None
    store = Store(tmp_path / "s.sqlite", device_id="me")
    store.add_usage("claude:s1", "claude", "claude:work", "claude-opus-5-5", time.time() - 60, input=1000)
    store.upsert_session("claude:s1", harness="claude", sid="s1", account="claude:work", title="Made-up session",
                         started=time.time() - 120, updated=time.time() - 60)
    store.recompute_sessions(["claude:s1"])
    store.commit()
    vm = build_view_model(Query(store.reader()), UiState(range="24h"), {}, LiveTracker(), False)
    assert abs(vm.now - time.time()) < 5 and vm.alltime["tokens"] == 1000 and len(vm.sessions) == 1
    old = build_view_model(Query(store.reader()), UiState(range="24h"), {}, LiveTracker(), False,
                           now=time.time() + 3 * 86400)                  # read three days on: out of the last 24 hours
    assert old.sessions == [] and old.alltime["tokens"] == 1000
