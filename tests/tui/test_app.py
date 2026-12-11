"""UI state and its keys, the Canvas widget, and the app shell around them.

Only made-up data: the demo store, or an empty one in a temporary folder.
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from textual.geometry import Region
from textual.strip import Strip

from agentmon import config
from conftest import demo_app, demo_store, demo_vm_of, pinned_now

from agentmon.demo import DemoLive
from agentmon.query import Filters, Query, fmt_tokens
from agentmon.store import Store
from agentmon.tui.app import AgentMon
from agentmon.tui.canvas import Canvas
from agentmon.tui.cells import Buffer
from agentmon.tui.inputline import InputLine
from agentmon.tui.layout import dashboard_layout
from agentmon.tui.palette import C
from agentmon.tui import app as app_module
from agentmon.tui.state import DASHBOARD, SESSIONS, UiState, apply_action, apply_key, at_rest, pull_began, pull_ended

DEMO_GAP = DemoLive.GAP


@pytest.fixture(autouse=True)
def demo_holds_still(monkeypatch):
    """No batch of demo tokens lands in the middle of a test. The tests of the batches put ``DEMO_GAP`` back."""
    monkeypatch.setattr(DemoLive, "GAP", (1e9, 2e9))


# ── the brief's tests ──

def test_apply_key_cycles():
    st, _ = apply_key(UiState(range="30d"), "t", {}); assert st.range == "90d"
    st, _ = apply_key(UiState(range="30d"), "h", {"harnesses": ["claude", "opencode"]}); assert st.harness == "claude"
    st, eff = apply_key(UiState(range="30d"), "escape", {}); assert eff == "quit"
    st, eff = apply_key(UiState(range="30d", day=date(2026, 1, 1)), "escape", {}); assert st.day is None and eff is None
    st, _ = apply_key(UiState(range="30d"), "m", {}); assert st.metric == "cost"
    st, _ = apply_key(UiState(range="30d", tab=4, sel=0), "enter", {"row": ("model", "claude-opus-5-5")})
    assert ("model", "claude-opus-5-5") in st.chips and st.filters().models == frozenset({"claude-opus-5-5"})
    st, _ = apply_key(st, "c", {}); assert st.chips == () and st.search == ""
    st, eff = apply_key(UiState(range="30d"), "p", {}); assert eff == "pull"


def test_search_input_flow():
    st, _ = apply_key(UiState(tab=1), "slash", {})
    for k in "retry":
        st, _ = apply_key(st, k, {})
    assert st.input is not None and st.search == "retry"      # live filter while typing
    st, _ = apply_key(st, "escape", {}); assert st.input is None and st.search == ""


async def test_dashboard_demo_renders(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        text = app.query_one(Canvas).text_dump()
        assert "all time" in text and "activity" in text and "models" in text and "live" in text
        for k in "123456":
            await pilot.press(k)
        await pilot.press("1", "t", "d", "h", "left", "escape")


async def test_dashboard_empty_store(tmp_path):
    app = AgentMon(store=Store(tmp_path / "e.sqlite"), collectors=[])
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert "no usage in this range" in app.query_one(Canvas).text_dump()


# ── state: every key ──

def keys(st, *names, ctx=None):
    eff = None
    for k in names:
        st, eff = apply_key(st, k, ctx or {})
    return st, eff


def test_state_defaults_and_what_the_view_model_reads():
    st = UiState(range="30d")
    assert (st.tab, st.harness, st.range, st.view, st.metric, st.day, st.sel) == (0, "all", "30d", "daily", "tokens", None, 0)
    assert (st.help, st.detail, st.device, st.chips, st.search, st.input) == (False, None, "all", (), "", None)
    f = st.filters()                                          # R23: filters(), view, device, search, metric
    assert f.range == "30d" and f.since and f.until is None and f.metric == "tokens"
    assert f.harnesses is None and f.accounts is None and f.models is None and f.projects is None
    assert f.devices is None and f.search == ""


def test_the_app_and_the_query_open_on_all_time():
    """All time is what opencode stats and Claude Code's /usage count, so the totals match them at first."""
    assert UiState().range == "all" and Filters().range == "all"
    assert UiState().filters().since is None and Filters().since is None


def test_filters_from_every_field():
    st = UiState(harness="codex", range="7d", metric="cost", device="win-desk", search="retry",
                 chips=(("account", "codex:default"), ("model", "gpt-5.5"), ("project", "~/code/infra")))
    f = st.filters(pinned_now())
    assert f.harnesses == frozenset({"codex"}) and f.devices == frozenset({"win-desk"}) and f.search == "retry"
    assert f.accounts == frozenset({"codex:default"}) and f.models == frozenset({"gpt-5.5"})
    assert f.projects == frozenset({"~/code/infra"}) and f.metric == "cost" and f.range == "7d"
    assert f.since == pinned_now() - 7 * 86400                              # counted back from the time it is handed
    assert abs(st.filters().since - (time.time() - 7 * 86400)) < 5          # and from the time it is, when handed none
    assert UiState(device="").filters().devices == frozenset({""})          # "" is this device
    assert UiState(range="all").filters().since is None

    day = UiState(chips=(("day", "2026-12-03"),)).filters()                 # a day chip is that day, whatever the range
    start = datetime(2026, 12, 3).timestamp()
    assert day.since == start and day.until == (datetime(2026, 12, 3) + timedelta(days=1)).timestamp()
    assert UiState(chips=(("day", "not a day"),)).filters().until is None


def test_tabs_harness_range_view_metric_device():
    for i, k in enumerate("123456"):
        assert apply_key(UiState(range="30d", tab=3, sel=4, detail="x"), k, {})[0].tab == i
    st = apply_key(UiState(range="30d", tab=1, sel=4, detail="x"), "3", {})[0]
    assert st.sel == 0 and st.detail is None                                # a new tab starts at its top
    assert apply_key(UiState(range="30d", tab=1, sel=4), "2", {})[0].sel == 4            # the same tab keeps its place
    assert apply_key(UiState(range="30d", tab=5), "tab", {})[0].tab == 0 and apply_key(UiState(range="30d"), "shift+tab", {})[0].tab == 5

    ctx = {"harnesses": ["claude", "opencode"]}
    st, _ = keys(UiState(range="30d"), "h", "h", ctx=ctx); assert st.harness == "opencode"
    st, _ = apply_key(st, "h", ctx); assert st.harness == "all"
    st, _ = apply_key(st, "H", ctx); assert st.harness == "opencode"
    assert apply_key(UiState(range="30d", harness="gone"), "h", ctx)[0].harness == "all"  # a harness no longer there
    assert apply_key(UiState(range="30d", harness="claude"), "a", ctx)[0].harness == "all"
    assert apply_key(UiState(range="30d"), "h", {})[0].harness == "all"

    order = []
    st = UiState(range="30d")
    for _ in range(5):
        st, _ = apply_key(st, "t", {}); order.append(st.range)
    assert order == ["90d", "all", "24h", "7d", "30d"]
    assert apply_key(UiState(range="30d"), "T", {})[0].range == "7d"
    assert apply_key(UiState(range="30d"), "d", {})[0].view == "hourly" and apply_key(UiState(range="30d", view="hourly"), "d", {})[0].view == "daily"
    order = []
    for _ in range(4):
        st, _ = apply_key(st, "m", {}); order.append(st.metric)
    assert order == ["cost", "output", "sessions", "tokens"]

    ctx = {"devices": ["", "win-desk"]}                                     # R7: v goes through all and the ids
    seen = []
    st = UiState(range="30d")
    for _ in range(4):
        st, _ = apply_key(st, "v", ctx); seen.append(st.device)
    assert seen == ["", "win-desk", "all", ""]


def test_arrows_inspect_a_day_on_the_dashboard():
    span = (date(2025, 11, 24), date(2026, 12, 9))
    ctx = {"span": span}
    st, _ = apply_key(UiState(), "left", ctx); assert st.day == date(2026, 12, 9)   # the first key brings up the cursor
    st, _ = apply_key(st, "left", ctx); assert st.day == date(2026, 12, 2)
    st, _ = apply_key(st, "up", ctx); assert st.day == date(2026, 12, 1)
    st, _ = apply_key(st, "down", ctx); assert st.day == date(2026, 12, 2)
    st, _ = keys(st, "right", "right", ctx=ctx); assert st.day == date(2026, 12, 9)  # never past today
    st, _ = apply_key(UiState(day=span[0]), "left", ctx); assert st.day == span[0]   # nor before the first square
    assert apply_key(UiState(), "left", {})[0].day is None                           # no calendar on screen
    assert apply_key(UiState(), "k", ctx)[0].day == date(2026, 12, 9)


def test_arrows_select_a_row_on_the_other_tabs():
    ctx = {"rows": 3}
    st, _ = keys(UiState(tab=1), "down", "down", ctx=ctx); assert st.sel == 2 and st.day is None
    st, _ = apply_key(st, "down", ctx); assert st.sel == 2
    st, _ = keys(st, "up", "up", "up", ctx=ctx); assert st.sel == 0
    assert apply_key(UiState(tab=4), "j", ctx)[0].sel == 1 and apply_key(UiState(tab=4, sel=1), "k", ctx)[0].sel == 0
    assert apply_key(UiState(tab=2, sel=9), "down", {"rows": 0})[0].sel == 0
    assert apply_key(UiState(tab=2), "left", ctx)[0] == UiState(tab=2)


def test_enter():
    st, _ = apply_key(UiState(tab=1, sel=2), "enter", {"row": ("session", "claude:abc")})
    assert st.detail == "claude:abc" and st.chips == ()                              # sessions: details
    assert apply_key(st, "enter", {"row": ("session", "claude:abc")})[0].detail is None
    for tab, row, attr in ((2, ("account", "claude:work"), "accounts"), (4, ("model", "gpt-5.5"), "models"),
                           (5, ("project", "~/code/infra"), "projects")):
        st, _ = apply_key(UiState(tab=tab), "enter", {"row": row})
        assert st.chips == (row,) and getattr(st.filters(), attr) == frozenset({row[1]})
        assert apply_key(st, "enter", {"row": row})[0].chips == ()                   # again takes it off
    st, _ = apply_key(UiState(tab=4, chips=(("model", "a"), ("project", "p"))), "enter", {"row": ("model", "b")})
    assert st.chips == (("project", "p"), ("model", "b"))                            # one chip of a kind
    st, _ = apply_key(UiState(tab=2), "enter", {"row": ("device", "win-desk")})      # R7: a device is st.device
    assert st.device == "win-desk" and st.chips == ()
    assert apply_key(st, "enter", {"row": ("device", "win-desk")})[0].device == "all"
    assert apply_key(UiState(tab=4), "enter", {})[0] == UiState(tab=4)

    st, _ = apply_key(UiState(day=date(2026, 12, 3)), "enter", {})                   # the calendar's day: its sessions
    assert st.tab == 1 and st.chips == (("day", "2026-12-03"),) and st.day == date(2026, 12, 3)


def test_enter_opens_the_dashboards_details_and_enter_or_escape_closes_them():
    st, effect = apply_key(UiState(range="30d"), "enter", {})
    assert st == UiState(range="30d", details=True) and effect is None
    assert apply_key(st, "enter", {})[0] == UiState(range="30d") and apply_key(st, "escape", {}) == (UiState(range="30d"), None)
    held = UiState(range="30d", details=True, device="win-desk", chips=(("model", "m"),))
    assert apply_key(held, "escape", {})[0] == replace(held, details=False)          # escape closes them first, alone
    assert apply_key(st, "down", {"span": (date(2026, 1, 1), date(2026, 12, 3))})[0] == st     # the arrows wait
    assert apply_key(st, "t", {})[0] == UiState(details=True, range="90d")           # the filters still answer
    assert apply_key(st, "v", {"devices": ["", "win-desk"]})[0] == UiState(range="30d", details=True, device="")
    assert apply_key(st, "2", {})[0] == UiState(range="30d", tab=SESSIONS) and apply_key(st, "tab", {})[0] == UiState(range="30d", tab=SESSIONS)   # a tab closes them
    assert apply_key(st, "slash", {})[0].details is False
    assert apply_action(st, "tab:2", {}) == (UiState(range="30d"), None)                        # a click closes them, and does no more
    assert apply_action(st, "details:close", {}) == (UiState(range="30d"), None)
    over, _ = apply_key(st, "question_mark", {})                                     # help opens over them,
    assert over.help and over.details
    back, _ = apply_key(over, "escape", {})
    assert back.details and not back.help                                            # and closes back to them


def test_v_cycles_the_device_scope_and_escape_clears_it():
    ctx = {"devices": ["", "win-desk", "win-laptop"]}
    seen, st = [], UiState()
    for _ in range(4):
        st, effect = apply_key(st, "v", ctx)
        seen.append(st.device)
        assert effect is None
    assert seen == ["", "win-desk", "win-laptop", "all"]                              # this machine first, then round again
    for tab in range(6):                                                             # on every tab
        assert apply_key(UiState(tab=tab), "v", ctx)[0].device == ""
    assert apply_key(UiState(), "v", {})[0].device == "all"                          # no devices known: nothing to step to
    scoped = UiState(device="win-desk")
    assert apply_key(scoped, "escape", {}) == (UiState(), None) and apply_key(scoped, "c", {})[0] == UiState()
    assert apply_key(scoped, "v", ctx)[0].data_key() != scoped.data_key()            # another scope is other data


def test_pulls_are_noted_in_the_state_and_are_no_data():
    st = pull_began(UiState(), 5.0)
    assert st.pulling and st.pulling_at == 5.0 and st.data_key() == UiState().data_key()
    assert pull_began(UiState(), None).pulling and pull_began(UiState(), None).pulling_at is None    # still: no clock
    assert pull_ended(st) == UiState() and pull_ended(UiState()) is not None
    idle = UiState()
    assert pull_ended(idle) is idle                                                  # nothing under way: the same state
    assert at_rest(st).pulling and at_rest(st).pulling_at is None                    # still stops the clock, not the pull


def test_escape_closes_one_thing_at_a_time():
    st = UiState(tab=1, detail="u", day=date(2026, 12, 3), chips=(("model", "m"),), device="win-desk", search="x")
    st, eff = apply_key(st, "escape", {}); assert st.detail is None and st.chips and eff is None
    st, eff = apply_key(st, "escape", {})                                            # the day is not on this tab
    assert (st.chips, st.device, st.search) == ((), "all", "") and st.day and eff is None
    st, eff = apply_key(st, "escape", {}); assert eff == "quit"
    st = UiState(day=date(2026, 12, 3), chips=(("model", "m"),))
    st, eff = apply_key(st, "escape", {}); assert st.day is None and st.chips and eff is None
    st, eff = apply_key(st, "escape", {}); assert st.chips == () and eff is None
    assert apply_key(UiState(harness="claude"), "escape", {}) == (UiState(harness="claude"), "quit")


def test_help_takes_the_keys_until_it_closes():
    st, _ = apply_key(UiState(tab=1, detail="u"), "question_mark", {}); assert st.help
    for k in ("2", "t", "h", "enter", "down", "c", "r", "p"):
        assert apply_key(st, k, {"rows": 5}) == (st, None)
    for k in ("question_mark", "escape", "q"):
        after, eff = apply_key(st, k, {})
        assert not after.help and after.detail == "u" and eff is None                # help first: it is on top


def test_clear_copy_pull_rescan_quit():
    full = UiState(tab=2, harness="claude", device="win-desk", search="x", chips=(("model", "m"), ("day", "2026-12-03")),
                   range="7d", view="hourly", metric="cost", day=date(2026, 12, 3), sel=2)
    st, eff = apply_key(full, "c", {})
    assert (st.harness, st.device, st.search, st.chips) == ("all", "all", "", ()) and eff is None
    assert (st.range, st.view, st.metric, st.day, st.tab, st.sel) == ("7d", "hourly", "cost", date(2026, 12, 3), 2, 2)
    assert apply_key(UiState(tab=1), "y", {"row": ("session", "u")}) == (UiState(tab=1), "copy")
    assert apply_key(UiState(), "y", {}) == (UiState(), None)                        # sessions only
    assert apply_key(UiState(tab=2), "p", {})[1] == "pull" and apply_key(UiState(), "R", {})[1] == "rescan"
    assert apply_key(UiState(), "r", {}) == (UiState(), None)                        # r7: r replays the opening
    assert apply_key(UiState(tab=4), "q", {})[1] == "quit"
    assert apply_key(UiState(), "f5", {}) == (UiState(), None)


def test_search_input():
    st, _ = apply_key(UiState(sel=3), "slash", {})                                   # from any tab: to the sessions
    assert st.tab == 1 and st.sel == 0 and st.input == InputLine("/", "", 0) and st.searching
    st, _ = keys(st, "q", "space", "c", "1", "question_mark")                        # keys type, they do not act
    assert st.search == "q c1?" and st.tab == 1 and not st.help
    st, _ = keys(st, "left", "backspace"); assert st.search == "q c?" and st.input.cursor == 3
    st, eff = apply_key(st, "enter", {}); assert st.input is None and st.search == "q c?" and eff is None
    st, _ = apply_key(st, "slash", {}); assert st.input == InputLine("/", "q c?", 4)   # opens on what is there
    st, _ = apply_key(st, "ctrl+u", {}); assert st.search == "" and st.input is not None
    assert apply_action(st, "tab:3", {}) == (st, None)                               # no clicks while typing


def test_rename_input():
    ctx = {"row": ("account", "claude:work"), "label": "dev@acme.example"}
    st, _ = apply_key(UiState(tab=3), "e", ctx)
    assert st.input == InputLine("rename dev@acme.example ▸", "dev@acme.example", 16) and not st.searching
    st, _ = keys(st, "ctrl+u", *"Work", "space", "A")
    assert st.search == "" and st.input.text == "Work A"                             # not a search
    done, eff = apply_key(st, "enter", {})
    assert eff == ("rename", "claude:work", "Work A") and done.input is None and done.rename is None
    gone, eff = apply_key(st, "escape", {}); assert eff is None and gone.input is None and gone.tab == 3
    assert apply_key(UiState(tab=1), "e", ctx)[0].input is None                      # accounts only
    assert apply_key(UiState(tab=3), "e", {})[0].input is None                       # and only on a row
    assert apply_key(UiState(tab=2), "e", ctx)[0].input is None                      # and only on the accounts tab
    st, _ = apply_key(UiState(tab=3, search="keep"), "e", ctx)
    assert apply_key(st, "escape", {})[0].search == "keep"


def test_apply_action_maps_every_click_target():
    act = lambda st, a, ctx=None: apply_action(st, a, ctx or {})[0]
    assert act(UiState(sel=3), "tab:4").tab == 4 and act(UiState(sel=3), "tab:4").sel == 0
    assert act(UiState(), "harness:codex").harness == "codex" and act(UiState(harness="codex"), "harness:all").harness == "all"
    assert act(UiState(), "view:hourly").view == "hourly" and act(UiState(), "range:90d").range == "90d"
    assert act(UiState(), "metric:cost").metric == "cost"
    assert act(UiState(), "day:2026-12-03").day == date(2026, 12, 3)
    assert act(UiState(), "device:win-desk").device == "win-desk"
    assert act(UiState(device="win-desk"), "device:win-desk").device == "all"        # a second click takes it off
    assert act(UiState(), "device:").device == ""                                    # this device
    st = UiState(chips=(("model", "m"), ("day", "2026-12-03")), device="win-desk", search="x")
    assert act(st, "chip:model").chips == (("day", "2026-12-03"),)
    assert act(st, "chip:day").chips == (("model", "m"),)
    assert act(st, "chip:device").device == "all" and act(st, "chip:search").search == ""
    for bad in ("", "nothing", "tab:x", "tab:9", "day:soon", "range:1y", "metric:joy", "view:weekly", "chip:"):
        assert apply_action(UiState(), bad, {}) == (UiState(), None)
    assert not act(UiState(help=True), "tab:4").help and act(UiState(help=True), "tab:4").tab == 0   # a click closes help


def test_data_key_changes_only_with_what_the_queries_read():
    base = UiState()
    for same in (UiState(tab=3), UiState(day=date(2026, 12, 3)), UiState(sel=4), UiState(help=True),
                 UiState(input=InputLine("rename x ▸", "y", 1), rename="k")):
        assert same.data_key() == base.data_key()
    for other in (UiState(harness="codex"), UiState(range="7d"), UiState(view="hourly"), UiState(metric="cost"),
                  UiState(device=""), UiState(search="x"), UiState(chips=(("model", "m"),)),
                  UiState(detail="u")):                                  # open details are read from the index
        assert other.data_key() != base.data_key()


def test_any_keys_at_any_size_draw_without_error():
    """A long random walk through the keys, drawn at every size: no exception, and the bars stay put."""
    import random

    from agentmon.query import Query
    from agentmon.tui.calendar import day_span
    from agentmon.tui.model import LiveTracker, build_view_model
    from agentmon.tui.palette import mix
    from agentmon.tui.views import draw_screen, tab_rows

    store, live = demo_store(days=120)
    q = Query(store.reader())
    rng = random.Random(10)
    pool = (list("123456htdmvcaeyHTjk") + ["left", "right", "up", "down", "enter", "enter", "escape", "slash", "tab",
            "question_mark", "x", "space", "backspace", "left", "down", "down"])
    sizes = [(180, 52), (140, 45), (120, 40), (100, 30), (80, 24), (64, 18), (200, 60)]
    st, vms, seen, details = UiState(), {}, set(), set()
    for step in range(400):
        key = st.data_key()
        if key not in vms:
            if len(vms) > 60:
                vms.clear()
            vms[key] = demo_vm_of(q, st, live)
        vm = vms[key]
        cols, rows = sizes[step % len(sizes)]
        buf = Buffer(cols, rows)
        draw_screen(buf, vm, st, ("octant", "sextant", "half")[step % 3], ("blocks", "lines")[step % 2],
                    flash=[rng.random()] * 8, grow=rng.random(), toast="copied: x" if step % 5 == 0 else "")
        bar = C["bg1"]
        for veil in (st.details and st.tab == DASHBOARD, st.help):               # the details and help dim the bars with the rest
            bar = mix(bar, C["bg0"], 0.66) if veil else bar
        assert buf.row_text(0).lstrip().startswith("mntr") and buf.get(0, rows - 1).bg == bar
        listed = tab_rows(vm, st.tab)
        row = listed[min(st.sel, len(listed) - 1)] if listed else None
        calendar = dashboard_layout(cols, rows)["calendar"]
        ctx = {"harnesses": vm.harnesses, "devices": [d["id"] for d in vm.devices], "row": row[:2] if row else None,
               "label": row[2] if row else "", "rows": len(listed), "keys": [r[1] for r in listed],
               "span": day_span(vm.daily, calendar[2]) if calendar else None}
        st, effect = apply_key(st, rng.choice(pool), ctx)
        assert effect in (None, "quit", "copy", "pull", "rescan", "replay", "motion") or effect[0] == "rename"
        assert 0 <= st.tab <= 5 and st.sel >= 0
        seen.add((st.tab, bool(st.chips), st.device != "all", st.input is not None, st.help, st.day is not None,
                  st.detail is not None))
        details.add((st.details, st.device != "all", st.help))
    assert len(seen) > 25 and {t for t, *_ in seen} == set(range(6))        # the walk went places
    assert {(tab, help_, detail) for tab, _, _, _, help_, _, detail in seen} >= {(1, False, True), (2, True, False)}
    assert {d[0] for d in details} == {False, True}                         # and into the dashboard's details


# ── the canvas ──

def frame(text="hello", cols=20, rows=4):
    buf = Buffer(cols, rows)
    buf.put(1, 1, text, C["fg0"])
    return buf


def test_canvas_text_dump_and_hits():
    canvas = Canvas()
    assert canvas.text_dump() == "" and canvas.hit_at(0, 0) is None
    buf = frame()
    buf.put(8, 2, "日本", C["fg0"])
    buf.hit(1, 1, 5, 1, "tab:2")
    canvas.set_frame(buf)
    lines = canvas.text_dump().split("\n")
    assert len(lines) == 4 and lines[1] == " hello" + " " * 14 and lines[2].rstrip() == "        日本"
    assert canvas.hit_at(3, 1) == "tab:2" and canvas.hit_at(3, 2) is None


def test_canvas_keeps_the_strips_of_rows_that_did_not_change():
    canvas = Canvas()
    canvas.set_frame(frame("12:00"))
    before = [canvas.render_line(y) for y in range(4)]
    assert all(isinstance(s, Strip) and s.cell_length == 20 for s in before)
    assert [canvas.render_line(y) for y in range(4)] == before and canvas.render_line(1) is before[1]

    marked: list[Region] = []
    canvas.refresh = lambda *regions, **kw: marked.extend(regions)       # what it asks Textual to repaint
    canvas.set_frame(frame("12:01"))                                     # the clock tick: one row
    after = [canvas.render_line(y) for y in range(4)]
    assert [a is b for a, b in zip(after, before)] == [True, False, True, True]
    assert marked == [Region(0, 1, 20, 1)]
    assert "12:01" in after[1].text

    marked.clear()
    canvas.set_frame(frame("12:01"))                                     # the same frame: nothing to repaint
    assert marked == [] and canvas.render_line(1) is after[1]

    buf = frame("12:01")
    buf.put(0, 0, "a")
    buf.put(0, 2, "b")
    buf.put(0, 3, "c")
    canvas.set_frame(buf)
    assert marked == [Region(0, 0, 20, 1), Region(0, 2, 20, 2)]          # neighbouring rows go as one region
    canvas.set_frame(frame("x", cols=30, rows=6))                        # another size: everything
    assert canvas.render_line(5).cell_length == 30


def test_canvas_shows_the_water_where_nothing_is_claimed():
    canvas = Canvas()
    data = Buffer(6, 2)
    data.put(1, 0, "ab", C["fg0"], C["bg1"])
    data.claim(4, 0, 1, 1)                                               # claimed, never written
    canvas.set_frame(data)
    plain = canvas.render_line(0)
    assert plain.text == " ab   " and plain is canvas.render_line(0)     # until Task 14: bg0 spaces

    water = Buffer(6, 2)
    for x in range(6):
        for y in range(2):
            water.set(x, y, "~", C["fish"], C["water"])
    canvas.water = water
    marked: list[Region] = []
    canvas.refresh = lambda *regions, **kw: marked.extend(regions)
    canvas.water_rows_changed({0, 1, 7, -1})
    assert marked == [Region(0, 0, 6, 2)]
    row = canvas.render_line(0)
    assert row.text == "~ab~ ~" and canvas.render_line(1).text == "~~~~~~"
    cells = [(seg.text, seg.style.color.name, seg.style.bgcolor.name) for seg in row]
    assert cells[0] == ("~", C["fish"].lower(), C["water"].lower())
    assert cells[1] == ("ab", C["fg0"].lower(), C["bg1"].lower())
    assert canvas.text_dump().split("\n")[0] == " ab   "                 # the dump is the data layer only

    water.set(0, 1, "o", C["bubble"], C["water"])
    marked.clear()
    canvas.water_rows_changed({1})
    assert marked == [Region(0, 1, 6, 1)] and canvas.render_line(1).text == "o~~~~~"
    assert canvas.render_line(0) is row                                  # the other row's strip is kept
    assert canvas.render_line(9).cell_length == canvas.size.width        # a row past the frame


# ── the app ──

async def test_every_size_renders_and_resizes(tmp_path):
    app = demo_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        text = canvas.text_dump().split("\n")
        assert len(text) == 24 and all(len(row) == 80 for row in text)
        assert text[0].lstrip().startswith("mntr") and "all time" in text[3] and "activity" not in "\n".join(text)
        for cols, rows in ((100, 30), (120, 40), (140, 45), (180, 52), (30, 6)):
            await pilot.resize_terminal(cols, rows)
            await pilot.pause()
            text = canvas.text_dump().split("\n")
            assert len(text) == rows and all(len(row) == cols for row in text)
            L = dashboard_layout(cols, rows)
            assert ("activity" in "\n".join(text)) == (L["calendar"] is not None)
            assert ("── live" in "\n".join(text)) == (L["side"] is not None)


async def test_keys_change_the_state_and_the_frame(tmp_path):
    app = demo_app()
    app.st = UiState(range="30d")                      # the app opens on the last 30 days
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert app.st == UiState(range="30d") and "range 30d" in canvas.text_dump()
        await pilot.press("t")
        assert app.st.range == "90d" and "range 90d" in canvas.text_dump()
        await pilot.press("m", "d")
        assert app.st.metric == "cost" and "cost per hour" in canvas.text_dump()
        await pilot.press("m", "m", "m", "d", "h")
        assert app.st.harness == "claude"                                # the first harness the data has
        await pilot.press("H")
        assert app.st.harness == "all"
        await pilot.press("v")                                           # the scope: named in the title rule, lit in the bar
        assert app.st.device == "" and "── all time · macbook · this machine ─" in canvas.text_dump()
        assert "device:" not in canvas.text_dump()                       # no chip: the filter bar's devices say it
        await pilot.press("c")
        assert app.st.device == "all" and "── all time · all 3 devices ─" in canvas.text_dump()
        await pilot.press("enter")                                       # the details of the range, over the dashboard
        assert app.st.details and "by device, then account" in canvas.text_dump()
        await pilot.press("escape")
        assert not app.st.details and "by device, then account" not in canvas.text_dump() and app.is_running

        await pilot.press("left", "left", "up")                          # arrows reach the calendar
        today = date.fromtimestamp(app.vm.now)
        assert today == date.fromtimestamp(pinned_now()) and app.st.day == today - timedelta(days=8)
        assert f"{app.st.day.day} {app.st.day:%b %Y}" in canvas.text_dump().split("\n")[19]
        await pilot.press("enter")                                       # that day's sessions
        assert app.st.tab == 1 and app.st.chips == (("day", app.st.day.isoformat()),)
        assert "day: " in canvas.text_dump().split("\n")[1]
        await pilot.press("escape", "1", "escape")
        assert app.st.chips == () and app.st.day is None and app.is_running

        for i, k in enumerate("23456"):
            await pilot.press(k)
            shows = ("── sessions ─", "── devices ─", "tokens, all time", "── models ─", "── projects ─")[i]
            assert app.st.tab == i + 1 and shows in canvas.text_dump()
        await pilot.press("tab")                                         # Textual's own tab binding does not take it
        assert app.st.tab == 0
        await pilot.press("shift+tab", "up", "down", "down")
        assert app.st.tab == 5 and app.st.sel == 2 and app.st.day is None
        await pilot.press("slash", *"retry")
        assert app.st.search == "retry" and app.st.tab == 1
        bar = canvas.text_dump().split("\n")[51]
        assert bar.lstrip().startswith("/ retry") and "enter keep · esc clear" in bar
        await pilot.press("enter")
        assert "search: retry ×" in canvas.text_dump().split("\n")[1]
        await pilot.press("escape")
        assert app.st.search == "" and app.is_running
        await pilot.press("escape")                                      # nothing left to close
        await pilot.pause()
    assert not app.is_running


async def test_q_quits(tmp_path):
    app = demo_app()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("q")
        await pilot.pause()
    assert not app.is_running


async def test_clicks_go_through_the_hit_map(tmp_path):
    app = demo_app()
    app.st = UiState(range="30d")                      # the app opens on the last 30 days
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        bar = canvas.text_dump().split("\n")
        await pilot.click(offset=(bar[0].index("2 sessions") + 3, 0))
        assert app.st.tab == 1
        await pilot.click(offset=(bar[0].index("1 dashboard") + 3, 0))
        assert app.st.tab == 0
        await pilot.click(offset=(bar[1].index("codex") + 1, 1))
        assert app.st.harness == "codex"
        await pilot.click(offset=(bar[1].index("all harnesses"), 1))
        await pilot.click(offset=(bar[1].index("hourly") + 1, 1))
        assert app.st.harness == "all" and app.st.view == "hourly"
        await pilot.click(offset=(bar[1].index("range") + 1, 1))
        assert app.st.range == "90d"
        x, y, _, _ = dashboard_layout(180, 52)["calendar"]
        await pilot.click(offset=(x + 18 + 54 * 2, y + 2))               # Monday of the last week
        today = date.fromtimestamp(pinned_now())
        monday = today - timedelta(days=today.weekday())
        assert app.st.day == monday
        row = next(y for y in range(38, 46) if "win-desk" in bar[y][136:])
        await pilot.click(offset=(bar[row].index("win-desk", 136) + 2, row))    # its line among the devices
        assert app.st.device == "win-desk"
        await pilot.click(offset=(bar[1].index("win-desk") + 3, 1))      # again, in the filter bar, takes the scope off
        assert app.st.device == "all"
        await pilot.click(offset=(bar[1].index("win-laptop") + 3, 1))
        assert app.st.device == "win-laptop"
        await pilot.click(offset=(bar[1].index("all devices") + 3, 1))
        assert app.st.device == "all"
        await pilot.click(offset=(bar[17].index("win-desk") + 1, 17))    # its label under the number's strip
        assert app.st.device == "win-desk"
        await pilot.click(offset=(bar[16].index("▄") + 1, 16))           # the strip's first segment: this machine
        assert app.st.device == ""
        await pilot.click(offset=(bar[1].index("all devices") + 3, 1))
        assert app.st.device == "all"
        mx, my, _, _ = dashboard_layout(180, 52)["models"]
        await pilot.click(offset=(mx + 40, my + 2))                      # a chart opens the models tab
        assert app.st.tab == 4
        before = app.st
        await pilot.click(offset=(90, 48))                               # open water: nothing
        assert app.st == before


async def test_rename_effect_writes_the_label(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        key = app.vm.accounts[0]["key"]
        await pilot.press("4", "e")
        assert app.st.input is not None and app.st.rename == key
        assert "enter save · esc cancel" in app.query_one(Canvas).text_dump().split("\n")[51]
        await pilot.press("ctrl+u", *"Work", "enter")
        assert app.st.input is None and app.vm.accounts[0]["label"] == "Work"
    assert config.load().labels[key] == "Work"


async def test_copy_takes_the_selected_sessions_resume_command(tmp_path):
    app = demo_app()
    copied = []
    app.copy_to_clipboard = copied.append
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        rows = app.vm.sessions
        local = next(i for i, s in enumerate(rows) if not s["device"])
        peer = next(i for i, s in enumerate(rows) if s["device"])
        await pilot.press(*["down"] * local, "y")
        assert copied == [rows[local]["resume"]] and "demo-" in copied[0]
        await pilot.press(*["up"] * local, *["down"] * peer, "y")        # another device's session: nothing to resume here
        assert len(copied) == 1


async def test_clock_tick_repaints_one_row(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        before = [canvas.render_line(y) for y in range(52)]
        marked: list[Region] = []
        canvas.refresh = lambda *regions, **kw: marked.extend(regions)
        app.vm.now += 60                                                 # a minute on: only the clock moves
        app._draw()
        after = [canvas.render_line(y) for y in range(52)]
        changed = [y for y in range(52) if after[y] is not before[y]]
        assert changed and changed[0] == 0 and marked and marked[0] == Region(0, 0, 180, 1)
        assert len(changed) <= 12                                        # the bar, and the ago and reset texts
        assert all(after[y] is before[y] for y in (1, 3, 19, 29, 51))


async def test_scan_done_rebuilds_the_frame(tmp_path):
    app = AgentMon(store=Store(tmp_path / "e.sqlite"), collectors=[])
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert "no usage yet" in canvas.text_dump() and "0 live" in canvas.text_dump().split("\n")[0]
        assert canvas.text_dump().split("\n")[51].rstrip().endswith("nothing running   motion full")   # no live session, no rate
        writer = Store(app.store.path)
        writer.add_usage("claude:s1", "claude", "claude:work", "claude-opus-5-5", time.time() - 60, input=1_500_000)
        writer.upsert_session("claude:s1", harness="claude", sid="s1", account="claude:work", project="~/code/demo",
                              title="Made-up session", started=time.time() - 120, updated=time.time() - 60)
        writer.recompute_sessions(["claude:s1"])
        writer.commit()
        app._scan_done({"touched": 1, "errors": {"codex": "boom"}}, {"claude:s1": {"harness": "claude"}})
        text = canvas.text_dump()
        rows = text.split("\n")
        assert "1 live" in rows[0] and "codex scan failed" in rows[3] and "Made-up session" in text
        assert rows[51].rstrip().endswith(" tokens/min   motion full")   # a live session: a rate
        app.tracker.per_min = 0.0                                        # and when it is idle, a rate of 0
        app._rebuild()
        assert canvas.text_dump().split("\n")[51].rstrip().endswith("   0 tokens/min   motion full")
        assert "opus-5-5" in text and "no usage in this range" not in text
        assert app.vm.harnesses == ["claude"] and not app.scanning
        app._scan_done({"touched": 0, "errors": {}}, {})
        assert "scan failed" not in canvas.text_dump() and "0 live" in canvas.text_dump().split("\n")[0]
        assert canvas.text_dump().split("\n")[51].rstrip().endswith("nothing running   motion full")


# ── the demo's live sessions at work ──

class NoStore:
    """Takes the writes and keeps nothing."""

    def get_session(self, uid):
        return None

    def recompute_sessions(self, uids):
        pass

    def commit(self):
        pass


@pytest.fixture
def demo_runs(monkeypatch):
    monkeypatch.setattr(DemoLive, "GAP", DEMO_GAP)


def test_demo_batches_are_the_same_for_the_same_seed_and_times(demo_runs):
    def run(seed):
        demo = DemoLive(NoStore(), {"a": {}, "b": {}, "c": {}}, 100.0, seed)
        return [(now, sorted(demo.step(float(now)).items())) for now in range(100, 160)], demo.next_at

    assert run(11) == run(11) and run(11) != run(12)
    steps, _ = run(11)
    batches = [n for _, got in steps for _, n in got]
    assert 12 <= len(batches) <= 30                                      # one every two to five seconds
    assert all(20_000 <= n <= 400_000 for n in batches) and len(set(batches)) > 8
    assert {uid for _, got in steps for uid, _ in got} == {"a", "b", "c"}
    assert all(len(got) <= 1 for _, got in steps)                        # never two in one second
    assert DemoLive(NoStore(), {}, 100.0).step(1e6) == {}                # nothing live: nothing to do


def test_demo_batch_times_and_catching_up(demo_runs):
    demo = DemoLive(NoStore(), {"a": {}}, 100.0)
    first = demo.next_at
    assert 102.0 <= first <= 105.0
    assert demo.step(first - 0.01) == {} and demo.next_at == first       # not due yet
    assert list(demo.step(first)) == ["a"] and 2.0 <= demo.next_at - first <= 5.0
    got = demo.step(demo.next_at + 3600)                                 # after an hour asleep: not an hour's worth
    assert 20_000 <= got["a"] <= 400_000
    assert 4e5 < demo.typical_rate < 2e7                                 # 3.6M tokens a minute, about


def test_demo_batches_land_in_the_store():
    store, live = demo_store(days=20)
    q = Query(store.reader())
    before = {uid: q.session(uid) for uid in live}
    t0 = pinned_now()
    demo = DemoLive(store, live, t0)
    assert demo.step(t0 + 20) == {}                                      # held still by the fixture: nothing is due
    demo.next_at = t0 + 1
    got = demo.step(t0 + 1)
    (uid, tokens), = got.items()
    s = q.session(uid)
    assert s["tokens"] == before[uid]["tokens"] + tokens and s["updated"] == t0 + 1
    assert s["cost"] >= before[uid]["cost"] and s["requests"] == before[uid]["requests"] + 1
    assert s["model"] == before[uid]["model"] and s["account"] == before[uid]["account"]
    for other in set(live) - {uid}:
        assert q.session(other)["tokens"] == before[other]["tokens"]


async def test_demo_live_sessions_advance(tmp_path, demo_runs):
    now = [pinned_now()]
    app = demo_app(clock=lambda: now[0])
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        rate = app.vm.tokens_per_min                                     # the demo opens with work under way
        assert rate == app.demo_live.typical_rate and len(app.vm.live) == 3
        assert canvas.text_dump().split("\n")[51].rstrip().endswith(f"   {fmt_tokens(rate)} tokens/min   motion full")
        before = {s["uid"]: s["tokens"] for s in app.vm.live}
        total, frames = app.vm.alltime["tokens"], set()
        for _ in range(30):                                              # half a minute, a second at a time
            now[0] += 1.0
            app._tick()
            frames.add(canvas.text_dump().split("\n")[51])
        after = {s["uid"]: s["tokens"] for s in app.vm.live}
        grown = {uid: after[uid] - before[uid] for uid in before}
        assert all(n >= 0 for n in grown.values()) and sum(n > 0 for n in grown.values()) >= 2
        assert 6 * 20_000 <= sum(grown.values()) <= 15 * 400_000         # six to fifteen batches
        assert app.vm.alltime["tokens"] == total + sum(grown.values())   # the big number counts them
        assert app.vm.now == now[0] and app.vm.tokens_per_min != rate and app.vm.tokens_per_min > 0
        assert len(frames) >= 6                                          # the rate moved on the key bar
        text = canvas.text_dump()
        assert text.split("\n")[51].rstrip().endswith(f"   {fmt_tokens(app.vm.tokens_per_min)} tokens/min   motion full")
        for uid, n in after.items():                                     # and the live rows show the new counts
            assert f" {fmt_tokens(n)} tokens · " in text, uid
        assert "3 live" in text.split("\n")[0] and "3 running" in text


async def test_a_scope_on_a_device_that_was_unlinked_goes_back_to_all_devices(tmp_path, monkeypatch):
    """The filter bar's devices are how the scope is shown. A device that is unlinked while it is in scope is
    not among them any more, so nothing would show the scope: it is reset, and a toast says so."""
    monkeypatch.setattr(app_module, "TOAST_SECONDS", 30.0)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        await pilot.press("v", "v")
        assert app.st.device == "win-desk" and "── all time · win-desk ─" in canvas.text_dump()
        scoped = app.vm.alltime["tokens"]
        app._rebuild()                                                   # the data read again: a device that is there stays in scope
        assert app.st.device == "win-desk" and app.toast == ""
        await pilot.press("2", "down", "down")
        assert app.st.sel == 2
        app.store.conn.execute("DELETE FROM devices WHERE id='win-desk'")           # ``mntr unlink``, from another terminal
        app.store.commit()
        app._rebuild()                                                   # the next read of the data: a scan or a pull
        assert app.st.device == "all" and app.st.sel == 0 and app.st.tab == SESSIONS
        assert [d["id"] for d in app.vm.devices] == ["", "win-laptop"] and app.vm.alltime["tokens"] > scoped
        rows = canvas.text_dump().split("\n")
        assert rows[1].startswith("  all devices   █ macbook   █ win-laptop ") and "win-desk" not in rows[1]
        frame = canvas.frame
        assert {(frame.get(x, 1).fg, frame.get(x, 1).bold) for x in range(2, 13)} == {(C["accent"], True)}   # all devices
        assert "device:" not in rows[1] and app.toast == app_module.SCOPE_GONE
        assert rows[48].rstrip().endswith("│ that device is no longer linked · showing all devices │")
        await pilot.press("1")
        assert "── all time · all 2 devices ─" in canvas.text_dump()
        app._rebuild()
        assert app.st.device == "all"                                    # and it stays so


async def test_a_scope_on_this_machine_outlives_every_unlink(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("v")
        assert app.st.device == ""
        app.store.conn.execute("DELETE FROM devices")
        app.store.commit()
        app._rebuild()
        assert app.st.device == "" and app.toast == "" and [d["id"] for d in app.vm.devices] == [""]


async def test_demo_without_batches_keeps_its_clock(tmp_path):
    app = demo_app()                                            # held still by the fixture
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        total = app.vm.alltime["tokens"]
        app._tick()
        assert app.vm.alltime["tokens"] == total and app.vm.now == pinned_now()


async def test_an_app_on_a_store_has_no_demo_batches(tmp_path):
    app = AgentMon(store=Store(tmp_path / "e.sqlite"), collectors=[])
    assert app.demo_live is None and app.tracker.per_min == 0.0
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        app._tick()
        assert app.query_one(Canvas).text_dump().split("\n")[39].rstrip().endswith("nothing running")


async def test_key_bar_offers_the_day_keys_only_with_a_calendar(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 30)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert "inspect a day" in canvas.text_dump().split("\n")[29]     # 30 rows: the calendar shows
        await pilot.resize_terminal(180, 29)
        await pilot.pause()
        assert len(canvas.text_dump().split("\n")) == 29 and "── activity" not in canvas.text_dump()
        bar = canvas.text_dump().split("\n")[28]
        assert "inspect a day" not in bar and "d daily/hourly    enter details" in bar
        await pilot.press("left", "down")                                # and the arrows select no day there
        assert app.st.day is None
        await pilot.press("2")
        assert "↑ ↓ select" in canvas.text_dump().split("\n")[28]


async def test_rescan_and_pull_keys_do_not_break_without_collectors(tmp_path):
    app = demo_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("R", "p")
        await pilot.pause()
        assert not app.scanning and app.is_running


async def test_motion_runs_only_while_something_moves(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        assert not app.still and app._anim is None                       # a first number starts still
        app.vm.alltime["tokens"] += 10 ** 9                              # tokens land: digits change
        for row in app.vm.models["rows"]:
            row["series"][-1] *= 2
        app._draw()
        assert app._anim is not None
        lit = app.query_one(Canvas).render_line(6)
        await pilot.pause(0.5)
        assert app._anim is None                                         # 180 ms later the timer is gone
        assert app.query_one(Canvas).render_line(6) is not lit           # and the digits are back to rest


async def test_still_motion_never_animates(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_MOTION", "still")
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        rest = [canvas.render_line(y) for y in range(2, 51)]
        app.vm.alltime["tokens"] += 1
        app._draw()
        assert app.still and app._anim is None
        app.vm.alltime["tokens"] -= 1
        app._draw()
        assert [canvas.render_line(y) for y in range(2, 51)] == rest


def test_motion_setting_comes_from_config_or_the_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    assert not demo_app().still
    monkeypatch.setenv("AGENTMON_MOTION", "Still")
    assert demo_app().still
    monkeypatch.delenv("AGENTMON_MOTION")
    (tmp_path / "config.toml").write_text('motion = "still"\nglyphs = "sextant"\n')
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()
    assert app.still and app.gs == "sextant"


def test_cli_still_launches_the_app(monkeypatch):
    from agentmon import cli
    from agentmon.tui import app as app_module

    started = []
    monkeypatch.setattr(app_module.AgentMon, "run", lambda self, *a, **kw: started.append(self.demo))
    assert cli.main(["--demo"]) == 0 and cli.main(["--demo", "tui"]) == 0
    app_module.run(demo=True)
    assert started == [True, True, True]


# ── the water ──

async def test_still_mode_has_no_timer(monkeypatch):
    monkeypatch.setenv("AGENTMON_MOTION", "still")
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause(); a = app.query_one(Canvas).water_text_dump()
        await pilot.pause(0.5); assert app.query_one(Canvas).water_text_dump() == a
        assert app._water_timer is None and app._anim is None and a.strip()      # drawn once, and something swims
        world = app.world
        assert world.t == pytest.approx(6.0) and len(world.fish) == 3            # six seconds in, the fish in place
        uid = app.vm.live[0]["uid"]
        app._draw({uid: 80_000})                                                 # a batch: no bubbles without motion
        app._tick()
        assert app.world is world and world.t == pytest.approx(6.0) and not world.bubbles
        assert app.query_one(Canvas).water_text_dump() == a
        await pilot.press("2")                                                   # another tab: another still frame
        assert app.world is not world and app.world.t == pytest.approx(6.0) and app.world.quiet == 0.55


async def test_the_water_swims_behind_the_data(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas, world = app.query_one(Canvas), app.world
        assert app._water_timer is not None and world is not None and world.gs == app.gs
        assert (world.cols, world.rows) == (180, 52) and {f.live for f in world.fish} == {s["uid"] for s in app.vm.live}
        assert world.rate == app.vm.tokens_per_min > 0 and world.quiet == 1.0
        a, t = canvas.water_text_dump(), world.t
        await pilot.pause(0.5)
        assert canvas.water_text_dump() != a and world.t > t + 0.2               # it moves, in real time
        mask, water = canvas.frame.open_mask(), canvas.water
        assert all(water.get(x, y).ch == " " for y in range(52) for x in range(180) if not mask[y][x])
        wet = [(x, y) for y in range(52) for x in range(180) if water.get(x, y).ch != " "]
        assert wet and all(2 <= y < 51 for _, y in wet)
        x, y = wet[0]
        assert canvas.render_line(y).text[x] == water.get(x, y).ch               # and it is on show
        assert app.world is world                                                # one water all along


async def test_the_water_is_painted_a_row_at_a_time(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        app._water_timer.stop()                                                  # the frames are stepped by hand
        before = [canvas.render_line(y) for y in range(52)]
        marked: list[Region] = []
        canvas.refresh = lambda *regions, **kw: marked.extend(regions)
        app._paint_water()                                                       # nothing swam: nothing to repaint
        assert marked == [] and all(canvas.render_line(y) is before[y] for y in range(52))
        app.world.step(1 / 15)
        app._paint_water()
        after = [canvas.render_line(y) for y in range(52)]
        changed = {y for y in range(52) if after[y] is not before[y]}
        assert changed and changed == {y for r in marked for y in range(r.y, r.y + r.height)}
        assert len(changed) < 30 and not changed & {0, 1, 51}                    # where something swims, not the bars
        assert all(r.x == 0 and r.width == 180 for r in marked)


async def test_data_on_the_ground_colour_stands_in_the_water(monkeypatch):
    from agentmon.tui.views.tabs import HELP_DIM
    from agentmon.tui.water import ground_colors

    monkeypatch.setenv("AGENTMON_MOTION", "still")
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas, ground = app.query_one(Canvas), ground_colors(52)
        assert canvas.ground == ground and canvas.water.get(0, 3).bg == ground[3] != C["bg0"]
        backgrounds = lambda y: {seg.style.bgcolor.name for seg in canvas.render_line(y)}
        assert backgrounds(3) == {ground[3].lower()}                             # the title rule: no box around the text
        assert C["bg0"].lower() not in backgrounds(8) and C["bg1"].lower() in backgrounds(0)
        await pilot.press("question_mark")                                       # help sinks the water with the rest
        dim = ground_colors(52, HELP_DIM)
        assert app.st.help and canvas.ground == dim and canvas.water.get(0, 3).bg == dim[3]
        assert dim[3].lower() in backgrounds(3) and ground[3].lower() not in backgrounds(3)
        swims = lambda: {(x, y) for y in range(52) for x in range(180) if canvas.water.get(x, y).ch != " "}
        mask = canvas.frame.open_mask()
        assert swims() and all(mask[y][x] for x, y in swims())                   # the water is still there, in open cells
        await pilot.press("question_mark")
        assert canvas.ground == ground and backgrounds(3) == {ground[3].lower()} and swims()


async def test_the_water_follows_the_terminal_the_tab_and_the_batches(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas, world = app.query_one(Canvas), app.world
        app._water_timer.stop()
        await pilot.press("2")
        assert app.world is world and world.quiet == 0.55                        # a thinner school off the dashboard
        await pilot.press("1")
        assert world.quiet == 1.0
        uid = max(app.vm.live, key=lambda s: s["tokens"])["uid"]
        app._draw({uid: 80_000})                                                 # a read of the data with a big batch
        app._swim()
        assert len(world.bubbles) == 3                                           # bubbles at that session's fish
        await pilot.resize_terminal(120, 40)
        await pilot.pause()
        assert app.world is not world and (app.world.cols, app.world.rows) == (120, 40)
        assert (canvas.water.cols, canvas.water.rows) == (120, 40) and len(canvas.ground) == 40
        assert canvas.render_line(39).cell_length == 120


async def test_help_dims_the_water_and_leaves_it_open(monkeypatch):
    """R60: under help the tab's open cells stay open, and the fish show there dimmed by ``HELP_DIM``."""
    from agentmon.tui.palette import mix
    from agentmon.tui.views.tabs import HELP_DIM

    monkeypatch.setenv("AGENTMON_MOTION", "still")
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas, world = app.query_one(Canvas), app.world
        tab_mask = canvas.frame.open_mask()
        fish = lambda: {(x, y): canvas.water.get(x, y) for y in range(52) for x in range(180) if canvas.water.get(x, y).ch != " "}
        lit = fish()
        await pilot.press("question_mark")
        assert app.st.help and app.world is world
        frame, help_mask = canvas.frame, canvas.frame.open_mask()
        box = lambda x, y: 48 <= x < 132 and 4 <= y < 48
        outside = [(x, y) for y in range(52) for x in range(180) if tab_mask[y][x] and not box(x, y)]
        assert len(outside) > 1000 and all(help_mask[y][x] and not frame.claimed(x, y) for x, y in outside)
        assert all(frame.claimed(x, y) for y in range(4, 48) for x in range(48, 132))            # only the box is help's
        dim = fish()
        assert dim.keys() == lit.keys() and len([k for k in dim if not box(*k)]) > 60            # the same fish
        assert all(dim[k].ch == lit[k].ch and dim[k].fg == mix(lit[k].fg, C["bg0"], HELP_DIM) for k in lit)
        for (x, y), cell in dim.items():                                                         # on show beside the box,
            strip = canvas.render_line(y)                                                        # covered under it
            shown = strip.crop(x, x + 1)
            seg = next(iter(shown))
            if box(x, y):
                assert seg.text == frame.get(x, y).ch and seg.style.bgcolor.name == C["bg1"].lower()
            else:
                assert (seg.text, seg.style.color.name) == (cell.ch, cell.fg.lower()), (x, y)
        await pilot.press("question_mark")
        assert fish() == lit and canvas.frame.open_mask() == tab_mask


async def test_a_data_frame_that_moves_no_open_cell_leaves_the_mask_alone(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        app._water_timer.stop()
        canvas, world, mask = app.query_one(Canvas), app.world, app._open
        calls, built = [], []
        set_open, open_mask = world.set_open, Buffer.open_mask
        world.set_open = lambda m: (calls.append(1), set_open(m))[1]
        monkeypatch.setattr(Buffer, "open_mask", lambda self: (built.append(1), open_mask(self))[1])
        app._draw()                                                              # a motion-only draw: the same frame
        assert app._open is mask and calls == [] and built == []                 # the mask is not even built
        app.vm.alltime["tokens"] += 10 ** 9                                      # other digits in the number's block
        app._draw()
        same = open_mask(canvas.frame) == mask                                   # the water is told only if a cell moved
        assert (app._open is mask) == same and len(calls) == (0 if same else 1) and app._open == open_mask(canvas.frame)
        calls.clear()
        await pilot.press("2")                                                   # another tab: other open cells
        tab = app._open
        assert tab is not mask and tab != mask and calls == [1] and tab == open_mask(canvas.frame)
        await pilot.press("question_mark")                                       # help lies over the water: the same cells
        assert app._open is tab and calls == [1] and tab == open_mask(canvas.frame)
        built.clear()
        app._draw()                                                              # a frame under help: built once, for the
        assert app._open is tab and calls == [1] and built == [1]                # hold, and the water is not told
        await pilot.press("question_mark")
        assert app._open is tab and calls == [1]
