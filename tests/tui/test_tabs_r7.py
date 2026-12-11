"""R7: the tabs, made device first.

The order of the tabs, each tab's parts at three sizes with no overlap, the tabs in still mode and
while they draw themselves in, with one device and with none, and what is new on each: the devices'
table, days and pulls, the models' devices and charts, the projects' split.

Only made-up data: the demo store. The parts are checked with test_layout's ``overlaps``, and then
against the screen: whatever a tab draws lies in one of the parts its layout names.
"""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from conftest import demo_app, vm_with
from test_layout import overlaps
from test_motion import cells       # every cell but the end of the key bar, which says how motion is set

from agentmon.query import fmt_approx, fmt_cost, fmt_tokens
from agentmon.tui import ring as ring_module
from agentmon.tui import state as tabs_of
from agentmon.tui.canvas import Canvas
from agentmon.tui.cells import Buffer
from agentmon.tui.model import PullEvent, quota_names
from agentmon.tui.modelchart import ESTIMATED_DIM
from agentmon.tui.motion import REST, Motion, Roller
from agentmon.tui.palette import HARNESS, C, mix
from agentmon.tui.side import TAB_KEYS, TABS, quota_color
from agentmon.tui.state import ACCOUNTS, DASHBOARD, DEVICES, MODELS, PROJECTS, SESSIONS, UiState, apply_key, pulled
from agentmon.tui.views import BODY_TOP, draw_screen, tab_rows
from agentmon.tui.views.tabs import (
    CARD_RING,
    DEVICES_ALONE,
    RING_MS,
    RINGS,
    account_book,
    account_windows,
    accounts_plan,
    body_rows,
    device_shares,
    device_tones,
    devices_layout,
    model_colors,
    models_layout,
    next_pull,
    pick_ring,
    projects_layout,
    session_rows,
)

SIZES = ((180, 52), (140, 40), (120, 36))                   # the three the brief names
SMALLER = ((100, 30), (80, 24), (64, 18), (40, 12))
THE_TABS = (SESSIONS, DEVICES, ACCOUNTS, MODELS, PROJECTS)
GREYS = (C["fg1"], mix(C["fg1"], C["bg0"], 0.42), mix(C["fg1"], C["bg0"], 0.68))     # the devices, this machine first


def text_of(b: Buffer) -> str:
    return "\n".join(b.row_text(y) for y in range(b.rows))


def screen(vm, st, cols=180, rows=52, motion=REST) -> Buffer:
    b = Buffer(cols, rows)
    draw_screen(b, vm, st, "octant", "blocks", motion=motion)
    return b


_VMS: dict = {}


def vm_of(tab: int):
    """One view model per tab for the whole run, for the tests that only read it."""
    if tab not in _VMS:
        _VMS[tab] = vm_with(UiState(tab=tab))
    return _VMS[tab]


def alone(vm):
    """The view model of a device that is linked to no other: its own rows only."""
    vm.demo = False
    vm.devices = vm.devices[:1]
    vm.devices[0]["share"] = 1.0
    vm.matrix = [m for m in vm.matrix if m.device_id == ""]
    vm.sessions = [s for s in vm.sessions if not s["device"]]
    vm.live = [s for s in vm.live if not s.get("device")]
    vm.account_daily = {k: v for k, v in vm.account_daily.items() if k == ""}
    vm.pull_log = []
    vm.sessions_matched = vm.sessions_total = len(vm.sessions)
    return vm


# ── the order ──

def test_devices_come_before_accounts():
    assert (DASHBOARD, SESSIONS, DEVICES, ACCOUNTS, MODELS, PROJECTS) == tuple(range(6))
    assert TABS == ("dashboard", "sessions", "devices", "accounts", "models", "projects")
    assert [k for k, _ in TAB_KEYS[DEVICES]] == ["↑ ↓", "enter", "v", "p"] and [k for k, _ in TAB_KEYS[ACCOUNTS]] == ["↑ ↓", "enter", "e"]
    for key, tab in zip("123456", range(6)):
        assert apply_key(UiState(tab=5 if tab == 0 else 0), key, {})[0].tab == tab
    vm = vm_of(DEVICES)
    kinds = {tab: tab_rows(vm, tab)[0][0] for tab in THE_TABS}
    assert kinds == {SESSIONS: "session", DEVICES: "device", ACCOUNTS: "account", MODELS: "model", PROJECTS: "project"}
    for tab, rule in ((SESSIONS, "── sessions ─"), (DEVICES, "── devices ─"), (ACCOUNTS, "── macbook ─"), (MODELS, "── models ─"),
                      (PROJECTS, "── projects ─")):
        assert screen(vm_of(tab), UiState(tab=tab)).row_text(3)[2:].lstrip().startswith(rule), tab
    assert tabs_of.DEVICES == 2 and tabs_of.ACCOUNTS == 3


# ── the parts of a tab, at any size ──

def parts(tab: int, cols: int, body_h: int, devices: int = 3, n: int = 6) -> dict[str, tuple]:
    """The rectangles a tab's layout names, from the body's top left: ``name -> (x, y, w, h)``."""
    out: dict[str, tuple] = {}
    if tab == DEVICES:
        L = devices_layout(cols, body_h, devices, devices > 1)
        out = {k: L[k] for k in ("ring", "table", "chart", "pulls") if L[k]}
        out["rule"] = (L["x"], 0, L["width"], 1)
    elif tab == ACCOUNTS:
        g = accounts_plan(cols, body_h, devices, n)
        mark = 0 if g["table"] else 1                # with no table the selection's mark is left of a card's account
        for k in range(min(devices, g["cols"])):
            out[f"card {k}"] = (g["margin"] + k * (g["cw"] + g["gap"]) - mark, 0, g["cw"] + mark, g["card"])
        if g["side"]:
            out["days"] = (g["side"][0], 0, g["side"][1], g["card"])
        if g["table"]:
            m = 2 if cols >= 60 else 1
            out["table"] = (m, g["table"][0], cols - 2 * m, 3 + g["table"][1])
        if g["note"] is not None:
            out["note"] = (g["margin"], g["note"], cols - 2 * g["margin"], 1)
    elif tab == MODELS:
        L = models_layout(cols, body_h, n)
        out = {k: L[k] for k in ("ring", "list", "plots") if L[k]}
        out["rule"] = (L["x"], 0, L["width"], 1)
    elif tab == PROJECTS:
        L = projects_layout(cols, body_h, n)
        out = {k: L[k] for k in ("treemap", "table") if L[k]}
        out["rule"] = (L["x"], 0, L["width"], 1)
        if L["treemap"]:
            out["table rule"] = (L["x"], L["table_rule"], L["width"], 1)
    return {k: r for k, r in out.items() if r[2] > 0 and r[3] > 0}


def check_parts(tab, cols, body_h, devices, n):
    rects = parts(tab, cols, body_h, devices, n)
    avail = body_rows(body_h)
    for name, (x, y, w, h) in rects.items():
        assert x >= 0 and y >= 0 and x + w <= cols and y + h <= max(avail, 1), (tab, cols, body_h, devices, name, (x, y, w, h))
    names = list(rects)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert not overlaps(rects[a], rects[b]), (tab, cols, body_h, devices, a, rects[a], b, rects[b])


@pytest.mark.parametrize("cols,rows", SIZES + SMALLER)
def test_the_parts_of_a_tab_do_not_overlap(cols, rows):
    for tab in (DEVICES, ACCOUNTS, MODELS, PROJECTS):
        for devices in (1, 2, 3, 5):
            for n in (1, 3, 6, 12):
                check_parts(tab, cols, rows - 4, devices, n)


def test_the_parts_do_not_overlap_at_any_width_and_height():
    for cols in range(24, 231, 7):
        for body_h in range(4, 64, 3):
            for tab in (DEVICES, ACCOUNTS, MODELS, PROJECTS):
                for devices in (1, 3, 8):
                    check_parts(tab, cols, body_h, devices, 9)


@pytest.mark.parametrize("cols,rows", SIZES + SMALLER[:2])
@pytest.mark.parametrize("tab", [DEVICES, ACCOUNTS, MODELS, PROJECTS])
def test_what_a_tab_draws_lies_in_its_parts(tab, cols, rows):
    """The layout's rectangles are where the tab draws: a cell with ink, or off the ground, is in one of them."""
    vm = vm_of(tab)
    for st in (UiState(tab=tab), UiState(tab=tab, sel=2), UiState(tab=tab, device="win-desk")):
        b = screen(vm, st, cols, rows)
        n = len(tab_rows(vm, tab)) if tab != ACCOUNTS else len(vm.accounts)
        rects = list(parts(tab, cols, rows - 4, len(vm.devices), n).values())
        stray = [(x, y) for y in range(BODY_TOP, rows - 1) for x in range(cols)
                 if (b.get(x, y).ch not in (" ", "") or b.get(x, y).bg != C["bg0"])
                 and not any(rx <= x < rx + rw and ry <= y - BODY_TOP < ry + rh for rx, ry, rw, rh in rects)]
        assert not stray, (tab, cols, rows, st.sel, stray[:6], b.row_text(stray[0][1]))
        assert all(len(b.row_text(y)) == cols for y in range(rows))


def test_a_ring_too_small_to_read_is_left_out():
    assert RINGS == ((24.0, 25, 13), (16.0, 17, 9), (12.0, 13, 7)) and CARD_RING[0] >= 8
    assert all(size[0] >= 8 for size in RINGS)                           # no ring under 8 pixels of radius is ever drawn
    assert [(devices_layout(c, r - 4, 3)["size"] or (0,))[0] for c, r in SIZES + SMALLER] == [24, 24, 16, 0, 0, 0, 0]
    assert [(models_layout(c, r - 4, 12)["size"] or (0,))[0] for c, r in SIZES + SMALLER] == [24, 24, 16, 0, 0, 0, 0]
    assert pick_ring(200, 6) is None and pick_ring(90, 40) is None and pick_ring(200, 7) == RINGS[2]
    for cols, rows in SIZES + SMALLER:
        for tab in (DEVICES, MODELS, ACCOUNTS):
            b = screen(vm_of(tab), UiState(tab=tab), cols, rows)
            n = len(tab_rows(vm_of(tab), tab))
            ring = (devices_layout if tab == DEVICES else models_layout)(cols, rows - 4, n)["ring"] if tab != ACCOUNTS else None
            octants = sum(0x1CD00 <= ord(c) <= 0x1CDE5 for y in range(BODY_TOP, rows - 1) for c in b.row_text(y) if c)
            if tab != ACCOUNTS:
                assert (octants > 0) == (ring is not None), (tab, cols, rows)
    b = screen(vm_of(ACCOUNTS), UiState(tab=ACCOUNTS), 40, 30)           # a card too narrow for its ring: figures only
    assert "tokens, all time" in text_of(b) and not any(0x1CD00 <= ord(c) <= 0x1CDE5 for c in text_of(b))


# ── still, and drawing in ──

@pytest.mark.parametrize("tab", THE_TABS)
def test_still_is_the_end_state(tab):
    vm = vm_of(tab)
    for cols, rows in SIZES:
        st = UiState(tab=tab, sel=1)
        rest = screen(vm, st, cols, rows, Motion(st, None))             # the key bar says how motion is set: a still frame
        assert all(rest.row_text(y) == screen(vm, st, cols, rows).row_text(y) for y in range(rows - 1))
        clocks = replace(st, opened_at=5.0, entered_at=5.0, switched_at=5.0, switch_from=0,
                         pulled_at={"win-desk": 5.0})
        roller = Roller()
        m = Motion(clocks, None, roller)                                 # clocks, but no time: still
        assert cells(screen(vm, clocks, cols, rows, m)) == cells(rest) and not m.busy
        assert len(roller) == 0                                          # and no number was ever set rolling
        m = Motion(clocks, 500.0, Roller())                              # every clock has run out
        assert cells(screen(vm, clocks, cols, rows, m)) == cells(rest) and not m.busy


async def test_still_shows_every_tab_whole_at_once(monkeypatch):
    monkeypatch.setenv("AGENTMON_MOTION", "still")
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        for key, tab in zip("23456", THE_TABS):
            await pilot.press(key)
            assert app.st.tab == tab and app._anim is None and len(app._roller) == 0
            shown = canvas.text_dump().split("\n")
            want = screen(app.vm, app.st)
            assert shown[3:46] == [want.row_text(y) for y in range(3, 46)], tab
        await pilot.press("3", "v", "down", "enter")                     # the device filter, a selection: still at once
        assert app._anim is None and app.st.device == app.vm.devices[1]["id"]
        assert canvas.text_dump().split("\n")[3:46] == [screen(app.vm, app.st).row_text(y) for y in range(3, 46)]


@pytest.mark.usefixtures("moving")
@pytest.mark.parametrize("tab", THE_TABS)
def test_a_tab_draws_itself_in(tab):
    """NOTES 9-11: rules draw, rows cascade, bars grow and charts rise. The water never comes into a part that
    is still drawing itself, and a frame in the middle of it is whole."""
    vm = vm_of(tab)
    st = replace(UiState(tab=tab), entered_at=10.0)
    for cols, rows in SIZES:
        rest = screen(vm, replace(st, entered_at=None), cols, rows, Motion(replace(st, entered_at=None), None))
        claims = [rest.claimed(x, y) for y in range(rows) for x in range(cols)]
        inked = []
        for ms in (0, 40, 120, 250, 400, 600, 900, 1400, 2500):
            m = Motion(st, 10.0 + ms / 1000)
            b = screen(vm, st, cols, rows, m)
            assert [b.claimed(x, y) for y in range(rows) for x in range(cols)] == claims, (tab, cols, ms)
            assert all(len(b.row_text(y)) == cols for y in range(rows))
            body = [b.get(x, y) for y in range(BODY_TOP, rows - 1) for x in range(cols)]
            inked.append(sum(c.ch not in (" ", "") and c.fg != c.bg for c in body))
            if ms == 0:
                assert b.row_text(BODY_TOP).strip() == "" and m.busy     # not even its first rule
            if ms == 2500:
                assert not m.busy and cells(b) == cells(rest), (tab, cols)
        assert inked[0] < inked[2] < inked[-1] and inked[3] <= inked[-1] * 1.02, (tab, cols, inked)
        b = screen(vm, st, cols, rows, Motion(st, 10.05))                # the rule is on its way from the left
        rule_now, rule_rest = b.row_text(BODY_TOP).rstrip(), rest.row_text(BODY_TOP).rstrip()
        assert 0 < len(rule_now) < len(rule_rest) and rule_rest.startswith(rule_now)


# Where the rings are at 180 x 52, as (x, y, w, h), and how long after the tab came in each starts to sweep.
TAB_RINGS = {DEVICES: [((3, 5, 25, 13), 120)], MODELS: [((3, 5, 25, 13), 120)],
             ACCOUNTS: [((4, 5, 14, 7), 80), ((63, 5, 14, 7), 160), ((122, 5, 14, 7), 240)]}


def ring_cells(b: Buffer, box: tuple) -> set[tuple[int, int]]:
    """The cells of the box that hold a piece of a ring: a block or an octant. The words in the hole are none."""
    x, y, w, h = box
    return {(i, j) for j in range(y, y + h) for i in range(x, x + w) if b.get(i, j).ch and ord(b.get(i, j).ch) >= 0x2580}


@pytest.mark.usefixtures("moving")
@pytest.mark.parametrize("tab", [DEVICES, ACCOUNTS, MODELS])
def test_a_tabs_ring_sweeps_in_clockwise_from_twelve(tab):
    """NOTES 6: 520 ms from 120 ms after the tab came in (a card's from its own start), ease-out. Nothing of it
    before that, all of it after, and in between what a hand going clockwise from 12 o'clock has passed."""
    assert RING_MS == 520
    vm = vm_of(tab)
    st = replace(UiState(tab=tab), entered_at=10.0)

    def at(ms: float) -> Buffer:
        return screen(vm, st, motion=Motion(st, 10.0 + ms / 1000))

    rest = screen(vm, st, motion=Motion(st, None))
    for box, delay in TAB_RINGS[tab]:
        x, y, w, h = box
        whole = ring_cells(rest, box)
        assert len(whole) > (40 if w > 20 else 16)
        assert ring_cells(at(0), box) == ring_cells(at(delay), box) == set()             # not started
        assert ring_cells(at(delay + RING_MS), box) == whole                             # all there, and it stays
        seen = [ring_cells(at(delay + ms), box) for ms in range(0, RING_MS + 1, 20)]
        assert all(a <= b for a, b in zip(seen, seen[1:])) and seen[-1] == whole         # a cell that is lit stays lit
        assert len({len(s) for s in seen}) > 8                                           # in steps, not at once
        first = next(s for s in seen if s)                                               # the hand leaves 12 o'clock
        assert all(i >= x + w // 2 - 1 and j < y + h // 2 for i, j in first), (tab, sorted(first))
        half = next(s for s in seen if len(s) >= len(whole) * 0.45)                      # to the right, going down
        left = {(i, j) for i, j in whole if i < x + w // 2 - 1}
        assert len(half & left) <= 2 and len(half) < len(whole) * 0.7
        last = seen[-2] if seen[-2] != whole else seen[-3]                               # and ends up the left side
        assert all(i <= x + w // 2 and j <= y + h // 2 for i, j in whole - last)
        mid = at(delay + 100)                                                            # a frame of it: same colours, same claims
        assert 0 < len(ring_cells(mid, box)) < len(whole)                                # (the words fade in on their own,
        assert all(mid.get(i, j).fg == rest.get(i, j).fg for i, j in ring_cells(mid, box))   # and take no cell of the ring along)
        assert all(mid.claimed(i, j) for j in range(y, y + h) for i in range(x, x + w))


@pytest.mark.usefixtures("moving")
@pytest.mark.parametrize("tab", [DEVICES, ACCOUNTS, MODELS])
def test_a_sweep_never_makes_a_raster(tab):
    """The raster of a ring is made once and kept. A frame of the sweep is a compare per pixel of the kept
    cells: every frame after the first finds each of the tab's rings in the cache."""
    vm = vm_of(tab)
    st = replace(UiState(tab=tab), entered_at=10.0)
    rings = len(TAB_RINGS[tab])
    screen(vm, st, motion=Motion(st, 10.0))                              # the first frame: the rasters are made, or found
    before = ring_module._ring.cache_info()
    frames = 0
    for ms in range(15, 1300, 33):                                       # 30 frames a second, through the sweep and past it
        m = Motion(st, 10.0 + ms / 1000)
        screen(vm, st, motion=m)
        frames += 1
    after = ring_module._ring.cache_info()
    assert after.misses == before.misses                                 # no raster was made again
    assert after.hits - before.hits == frames * rings and frames >= 38   # each ring of each frame came from the cache
    assert after.currsize == before.currsize
    opening = replace(st, opened_at=10.0)                                # at the opening it is the same ring, slower
    screen(vm, opening, motion=Motion(opening, 10.4))
    assert ring_module._ring.cache_info().misses == before.misses


@pytest.mark.parametrize("tab", [DEVICES, ACCOUNTS, MODELS])
def test_still_has_the_whole_ring_on_the_first_frame(tab):
    vm = vm_of(tab)
    st = replace(UiState(tab=tab), opened_at=10.0, entered_at=10.0)      # the clocks of an opening, but no time: still
    m = Motion(st, None)
    still, rest = screen(vm, st, motion=m), screen(vm, UiState(tab=tab))
    for box, _ in TAB_RINGS[tab]:
        assert ring_cells(still, box) == ring_cells(rest, box) and len(ring_cells(still, box)) > 16
        assert all(still.get(i, j) == rest.get(i, j) for i, j in ring_cells(rest, box))
    assert not m.busy


@pytest.mark.usefixtures("moving")
def test_bars_grow_charts_rise_and_numbers_roll_within_their_ends():
    vm = vm_of(DEVICES)
    st = replace(UiState(tab=DEVICES), entered_at=10.0)
    rest = screen(vm, st, motion=Motion(st, 500.0))
    full = rest.row_text(7)[140:170].count("━")
    assert full == 30                                                    # this machine's share is the longest bar
    bars, columns, shown = [], [], []
    for ms in range(0, 1500, 60):
        m = Motion(st, 10.0 + ms / 1000, Roller())
        b = screen(vm, st, motion=m)
        bars.append(b.row_text(7)[140:170].count("━"))
        columns.append(sum(b.get(x, y).ch not in (" ", "") for y in range(21, 41) for x in range(4, 124)))
        shown.append(b.row_text(7)[125:137].strip())
        v = m.roll(("probe", ms), 1234567.0, 160, 380)                   # a number on its way: between its ends
        assert 0.0 <= v <= 1234567.0
    assert bars == sorted(bars) and bars[0] == 0 and bars[-1] == full
    assert columns == sorted(columns) and columns[0] == 0 and columns[-1] == sum(
        rest.get(x, y).ch not in (" ", "") for y in range(21, 41) for x in range(4, 124))
    final = fmt_approx(vm.devices[0]["totals"]["all"], vm.devices[0]["estimates"]["all"])
    assert shown[-1] == final and shown[0] in ("≈0", "") and final in shown and final.startswith("≈")
    assert all(s.startswith("≈") for s in shown if s)                    # the mark is there in every frame of the count
    roller = Roller()
    values = [Motion(st, 10.0 + ms / 1000, roller).roll("all", 1.8e9, 160, 380) for ms in range(0, 900, 20)]
    assert values == sorted(values) and values[0] == 0.0 and values[-1] == 1.8e9 and all(0 <= v <= 1.8e9 for v in values)
    moved = [Motion(st, 20.0 + ms / 1000, roller).roll("all", 1.2e9, 160, 380) for ms in range(0, 900, 20)]
    assert all(1.2e9 <= v <= 1.8e9 for v in moved) and moved[-1] == 1.2e9           # down to a new value: never past either end
    assert Motion(st, None, roller).roll("all", 7.0) == 7.0 and REST.roll("x", 3.0) == 3.0     # still: the value itself


@pytest.mark.usefixtures("moving")
async def test_a_key_or_a_resize_in_the_middle_of_an_entrance_leaves_a_whole_frame(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)

    class Steady:
        t = 100.0

        def __call__(self):
            return self.t

    steady = Steady()
    app = demo_app(mono=steady)
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        steady.t = 110.0
        await pilot.pause(0.3)
        for i, (key, size) in enumerate((("3", None), ("down", None), ("4", (120, 36)), ("v", None), ("5", (100, 30)),
                                         ("2", (180, 52)), ("question_mark", None), ("escape", None), ("6", (140, 40)))):
            steady.t = 110.0 + 0.07 * (i + 1)                            # each lands inside the entrance before it
            if size:
                await pilot.resize_terminal(*size)
            await pilot.press(key)
            await pilot.pause()
            cols, rows = app.size.width, app.size.height
            text = canvas.text_dump().split("\n")
            assert len(text) == rows and all(len(row) == cols for row in text), (key, size)
            assert text[0].lstrip().startswith("mntr") and app.is_running
            assert text[rows - 1].strip() and app._anim is not None      # the bars are there, and it goes on drawing
        steady.t = 130.0
        await pilot.pause(0.4)
        assert app._anim is None
        cols, rows = app.size.width, app.size.height
        assert canvas.text_dump().split("\n")[3:rows - 1] == [screen(app.vm, app.st, cols, rows).row_text(y) for y in range(3, rows - 1)]


# ── one device, and none ──

def quota_fills(b: Buffer, x0: int, x1: int, y0: int, y1: int) -> dict[int, set[str]]:
    """The colours of the fill of every quota bar in the region, by the percentage written on its row beside it."""
    out: dict[int, set[str]] = {}
    for y in range(y0, y1):
        row = b.row_text(y)
        for m in re.finditer(r"[▄▖]+", row[x0:x1]):
            near = re.findall(r"(\d+)%", row[max(x0, x0 + m.start() - 6):x0 + m.end() + 6])
            fill = {b.get(x, y).fg for x in range(x0 + m.start(), x0 + m.end())} - {C["bg2"]}
            if len(near) == 1 and fill:
                out.setdefault(int(near[0]), set()).update(fill)
    return out


def test_one_device_has_one_quota_tone_and_it_is_the_same_on_the_dashboard_and_the_accounts_tab():
    """With no other device there is no split to show: a bar is one tone, r6's (fg2, warn from 75%, over from
    90%), wherever it is drawn. No legend, no ``account-wide``, never ``from macbook``."""
    vm = alone(vm_with(UiState()))
    names = quota_names(vm.accounts)
    work = next(a for a in vm.accounts if a["key"] == "claude:work")     # the demo has 18 to 88%: one window over 90 too
    for bucket in work["quota"]["buckets"]:
        if bucket["name"] == "weekly":
            bucket["remaining"] = 0.07
    for q in vm.quotas:
        if q["account"] == names["claude:work"] and q["window"] == "weekly":
            q["used_pct"] = 93
    dash, tab = screen(vm, UiState()), screen(vm, UiState(tab=ACCOUNTS))
    side = [dash.row_text(y)[136:178].rstrip() for y in range(52)]
    top = next(y for y, row in enumerate(side) if row.startswith("── quotas ─"))
    end = next(y for y, row in enumerate(side) if row.startswith("── devices ─"))
    on_dash = quota_fills(dash, 136, 178, top + 3, end)
    rows = [tab.row_text(y) for y in range(52)]                         # the card's accounts and the table: not the chart beside the card
    chart = rows[BODY_TOP].index("── tokens per day ")
    table = next(y for y, row in enumerate(rows) if "── every account ─" in row)
    on_card, on_tab = quota_fills(tab, 0, chart, BODY_TOP, table), quota_fills(tab, 0, 180, table, 51)
    assert len(on_card) >= 4 and set(on_card) < set(on_tab) == set(on_dash)                # the card lists four of the six accounts
    for used, tones in on_card.items():
        on_tab[used] = on_tab[used] | tones
    want = {18: {C["fg2"]}, 59: {C["fg2"]}, 22: {C["fg2"]}, 75: {C["warn"]}, 82: {C["warn"]}, 93: {C["over"]}}
    assert on_dash == want and on_tab == want                            # bar for bar, the same on both
    assert all(tones == {quota_color(used)} for used, tones in on_dash.items())
    for words in ("\n".join(side[top:end]), "\n".join(tab.row_text(y) for y in range(BODY_TOP, 51))):
        for word in ("account-wide", "from macbook", "from ", "elsewhere", "only on other", "not used in"):
            assert word not in words, word
        assert not re.search(r"≈\d+ from ", words)                       # no split of a quota; a ≈ is an estimated total's
    split = {C["fg1"]} | {mix(c, C["bg2"], t) for c in (C["fg1"], C["warn"], C["over"]) for t in (0.62, 0.35)}
    for fills in (on_dash, on_tab):                                      # no tone of a bar that is split by device
        assert not set().union(*fills.values()) & split
    assert side[top] == "── quotas " + "─" * 32                         # the rule says nothing either
    linked = vm_with(UiState())                                          # with other devices linked the two tones are back
    assert "account-wide" in screen(linked, UiState()).row_text(top)[136:178]


@pytest.mark.parametrize("cols,rows", SIZES + SMALLER[:1])
def test_one_device_shows_no_empty_groups(cols, rows):
    for tab in THE_TABS:
        st = UiState(tab=tab)
        vm = alone(vm_with(st))
        b = screen(vm, st, cols, rows)
        text = text_of(b)
        body = "\n".join(b.row_text(y) for y in range(BODY_TOP, rows - 1))
        assert "win-desk" not in text and "win-laptop" not in text and "linked devices" not in text, tab
        assert all(len(b.row_text(y)) == cols for y in range(rows))
        if tab == SESSIONS:
            heads = [y for y in range(BODY_TOP, rows - 1) if (b.hit_at(10, y) or "").startswith("device:")]
            assert heads == [] and "this machine" not in body            # no line over the one device's sessions
            assert b.hit_at(10, 7) == "row:0" and any(c.ch == "█" and c.fg in HARNESS.values() for c in (b.get(x, 7) for x in range(8)))
            assert "by device" not in b.row_text(3) and "· newest first ──" in b.row_text(3)
            assert session_rows(vm.sessions, alone=True) == [("row", i) for i in range(len(vm.sessions))]
            assert [line[0] for line in session_rows(vm.sessions)].count("head") == 1     # linked, it has its line
        elif tab == DEVICES:
            assert b.row_text(3).rstrip().endswith(f" {DEVICES_ALONE} ──") and "tailnet" not in body and "── pulls" not in body
            assert sum("██ macbook" in b.row_text(y) for y in range(rows)) == 1 and "100%" in body
            assert "tokens per day by device" in body and "today" in body         # and still a whole tab
            L = devices_layout(cols, rows - 4, 1, False)
            assert L["pulls"] is None and L["chart"] is not None and L["chart"][2] == L["width"]
            assert all(b.get(x, y).fg != GREYS[1] and b.get(x, y).fg != GREYS[2] for y in range(BODY_TOP, rows - 1) for x in range(cols))
        elif tab == ACCOUNTS:
            g = accounts_plan(cols, rows - 4, 1, len(vm.accounts))
            assert g["cols"] == 1 and g["note"] is None and body.count("tokens, all time") == 1
            assert "── macbook ─" in b.row_text(3) and "of all" not in body and "for the others" not in body
            assert "from elsewhere" not in body and "all linked" not in body and "by device" not in body
            assert ("── every account ─" in body) == bool(g["table"]) and "across its devices" not in body
            assert ("── tokens per day ─" in b.row_text(3)) == bool(g["side"])    # its days stand beside the one card
            assert account_book(vm)[vm.accounts[0]["key"]]["name"][:8] in body
            dim = {mix(lit, C["bg2"], 0.62) for lit in (C["fg1"], C["warn"], C["over"])}
            assert not any(b.get(x, y).fg in dim for y in range(BODY_TOP, rows - 1) for x in range(cols))   # one tone
            assert "from macbook" not in body and "account-wide" not in body     # and no bar says whose it is
        elif tab == MODELS:
            assert "── models ─" in b.row_text(3) and vm.models["rows"][0]["model"].removeprefix("claude-") in body
            assert "by device" not in body                               # every row's would be one grey bar
        else:
            assert "── projects ─" in b.row_text(3) and vm.projects[0]["key"].rsplit("/", 1)[-1][:8] in body
            assert "by device" not in body


def test_a_linked_device_with_no_usage_and_no_device_at_all():
    for tab in THE_TABS:
        st = UiState(range="30d", tab=tab)
        vm = vm_with(st)
        vm.devices[2].update(accounts=[], totals={"today": 0, "range": 0, "all": 0}, share=0.0, tokens=0, daily=[0] * 30)
        vm.matrix = [m for m in vm.matrix if m.device_id != "win-laptop"]
        vm.sessions = [s for s in vm.sessions if s["device"] != "win-laptop"]
        vm.account_daily.pop("win-laptop", None)
        b = screen(vm, st)
        text = text_of(b)
        if tab == SESSIONS:                                              # no line for a device with no session
            assert [b.row_text(y)[5:] for y in range(7, 46) if (b.hit_at(10, y) or "").startswith("device:")][0].startswith("█ macbook")
            body = "\n".join(text.split("\n")[2:])                      # under the bars: the filter bar lists every linked device
            assert "win-laptop" not in body and [line[1] for line in session_rows(vm.sessions) if line[0] == "head"] == ["", "win-desk"]
        elif tab == DEVICES:
            assert "██ win-laptop" in b.row_text(15) and b.row_text(16)[36:].startswith("no usage in the last 30 days")
            assert b.row_text(15).rstrip().endswith("0%")
        elif tab == ACCOUNTS:
            assert b.row_text(3)[121:].startswith("── win-laptop ─") and b.row_text(5)[121:].startswith("no usage on this device yet")
            assert all(b.row_text(y)[121:177].strip() == "" for y in range(6, 34))
            assert b.row_text(38)[105:117].strip() == "–"                # and a dash in its column of the table
        for cols, rows in SIZES + SMALLER:
            vm.devices = vm.devices[:3]
            screen(vm, st, cols, rows)
        vm.devices, vm.matrix, vm.sessions, vm.account_daily, vm.live = [], [], [], {}, []
        for cols, rows in SIZES + SMALLER + ((24, 6), (10, 4)):          # nothing at all: no error at any size
            b = screen(vm, st, cols, rows)
            assert all(len(b.row_text(y)) == cols for y in range(rows))


# ── whose part of a quota a bar lights ──

LIT, TRACK = C["fg1"], C["bg2"]                             # under 75% used; alex@'s weekly window is at 59%
DIM, NEUTRAL = mix(LIT, TRACK, 0.62), mix(LIT, TRACK, 0.35)
TABLE_WEEK, CARD_WEEK, CARD_X = 163, 30, (3, 62, 121)       # where a weekly bar starts: the table, a card, the cards


def quota_of(vm, label="alex@", window="weekly"):
    return next(q for q in vm.quotas if q["account"] == label and q["window"] == window)


def table_bar(b: Buffer, vm, label="alex@") -> list[str]:
    row = 38 + next(i for i, a in enumerate(vm.accounts) if a["label"].startswith(label))
    assert b.row_text(row)[3:].startswith(f"██ {label}")
    return [b.get(TABLE_WEEK + i, row).fg for i in range(11)]


def card_bar(b: Buffer, vm, k: int, label="alex@") -> list[str] | None:
    """The weekly bar of the account on the k-th device's card, or None where the card does not list it."""
    for y in (15, 18, 21, 24):
        if b.row_text(y)[CARD_X[k]:].startswith(f"██ {label}"):
            assert b.row_text(y + 1)[CARD_X[k] + 26:].startswith("wk ")
            return [b.get(CARD_X[k] + CARD_WEEK + i, y + 1).fg for i in range(11)]
    return None


def test_the_view_model_has_each_devices_share_of_a_quota_window():
    vm = vm_with(UiState(tab=ACCOUNTS))
    assert vm.quotas and any(len(q["by_device"]) == 3 for q in vm.quotas)
    for q in vm.quotas:
        by = q["by_device"]
        assert by.get("", 0.0) == pytest.approx(q["here_frac"]) and all(0 < v <= 1 for v in by.values())
        assert not by or sum(by.values()) == pytest.approx(1.0)
        assert set(by) <= {d["id"] for d in vm.devices}
    scoped = vm_with(UiState(tab=ACCOUNTS, device="win-desk"))           # the scope does not change whose it was
    assert [(q["account"], q["window"], q["by_device"]) for q in sorted(scoped.quotas, key=str)] == [
        (q["account"], q["window"], q["by_device"]) for q in sorted(vm.quotas, key=str)]
    vm.accounts[0]["quota"] = {"buckets": [{"name": "a window of no known length", "remaining": 0.5}]}
    assert account_windows(vm, vm.accounts[0], quota_names(vm.accounts))[0]["here"] is None


def test_a_quota_none_of_which_came_from_this_machine_is_all_elsewhere():
    """Review focus 4: 70% used, all of it on another device, must not read as this machine's."""
    st = UiState(tab=ACCOUNTS)
    vm = vm_with(st)
    quota_of(vm).update(here_frac=0.0, by_device={"win-desk": 1.0})
    alex = next(a for a in vm.accounts if a["label"].startswith("alex@"))
    for tokens in (alex["tokens"], 0):                                   # and the same with no tokens in the range
        alex.update(tokens=tokens, alltime=tokens)
        b = screen(vm, st)
        bar = table_bar(b, vm)
        assert set(bar) == {DIM, TRACK} and LIT not in bar and abs(bar.count(DIM) - 11 * 0.59) <= 1
        assert card_bar(b, vm, 0) == bar                                 # this machine's card: the same
        assert "▄ from macbook   ▄ from elsewhere" in b.row_text(35)
        assert account_windows(vm, alex, quota_names(vm.accounts))[1]["here"] == 0.0
    quota_of(vm).update(by_device={})                                    # a window with no tokens at all: elsewhere too
    assert set(table_bar(screen(vm, st), vm)) == {DIM, TRACK}


def test_a_quota_with_no_known_split_is_one_neutral_tone():
    st = UiState(tab=ACCOUNTS)
    vm = vm_with(st)
    quota_of(vm).update(here_frac=None, by_device=None)
    b = screen(vm, st)
    bar = table_bar(b, vm)
    assert set(bar) == {NEUTRAL, TRACK} and abs(bar.count(NEUTRAL) - 11 * 0.59) <= 1      # as long, and neither tone
    for k in range(3):
        assert card_bar(b, vm, k) in (None, bar)                         # on every card that lists it
    assert card_bar(b, vm, 0) == bar
    legend = b.row_text(35)                                              # the other bars are split: the rule names all three
    assert "▄ from macbook   ▄ from elsewhere   ▄ account-wide" in legend
    at = legend.index("▄ account-wide")
    assert (b.get(at, 35).fg, b.get(legend.index("▄ from elsewhere"), 35).fg, b.get(legend.index("▄ from macbook"), 35).fg) == (NEUTRAL, DIM, LIT)
    for q in vm.quotas:
        q.update(here_frac=None, by_device=None)
    b = screen(vm, st)                                                   # none is split: no legend, and nothing lit
    assert "from " not in b.row_text(35) and "account-wide" not in b.row_text(35)
    hot = {C["warn"], C["over"], mix(C["warn"], TRACK, 0.62), mix(C["over"], TRACK, 0.62)}
    bars = [b.get(x, y) for y in range(15, 45) for x in range(180) if b.get(x, y).ch in "▄▖" and b.get(x, y).fg != TRACK
            and (y >= 38 and x >= 137 or y < 28 and y % 3 == 1)]
    assert bars and not {c.fg for c in bars} & ({LIT, DIM} | hot)
    quota_of(vm).update(here_frac=0.5, by_device=None)                   # this machine's is known, the others' are not
    b = screen(vm, st)
    assert LIT in card_bar(b, vm, 0) and DIM in card_bar(b, vm, 0)
    peers = [card_bar(b, vm, k) for k in (1, 2) if card_bar(b, vm, k)]
    assert peers and all(set(bar) == {NEUTRAL, TRACK} for bar in peers)


def test_a_device_in_scope_where_the_account_never_ran_lights_nothing():
    st = UiState(tab=ACCOUNTS, device="win-desk")
    vm = vm_with(st)
    quota_of(vm).update(here_frac=0.7, by_device={"": 0.7, "win-laptop": 0.3})
    alex = next(a for a in vm.accounts if a["label"].startswith("alex@"))
    alex.update(tokens=0)                                                # nothing of it on win-desk
    b = screen(vm, st)
    bar = table_bar(b, vm)
    assert set(bar) == {DIM, TRACK} and abs(bar.count(DIM) - 11 * 0.59) <= 1
    legend = b.row_text(35)
    assert "▄ from win-desk   ▄ from elsewhere" in legend and "from macbook" not in legend
    assert account_windows(vm, alex, quota_names(vm.accounts), "win-desk")[1]["here"] == 0.0
    quota_of(vm).update(by_device={"": 0.5, "win-desk": 0.5})            # and where it did: that device's part
    bar = table_bar(screen(vm, st), vm)
    assert abs(bar.count(LIT) - 11 * 0.59 * 0.5) <= 1 and bar.count(LIT) >= 2 and bar.count(DIM) >= 2
    assert bar == sorted(bar, key=[LIT, DIM, TRACK].index)


def test_another_devices_card_never_shows_this_machines_share():
    """The mockup's quotaBy(q, d): a card lights its own device's part of the window."""
    st = UiState(tab=ACCOUNTS)
    vm = vm_with(st)
    quota_of(vm).update(here_frac=1.0, by_device={"": 1.0})              # all of it from this machine
    b = screen(vm, st)
    mine = card_bar(b, vm, 0)
    assert set(mine) == {LIT, TRACK} and set(table_bar(b, vm)) == {LIT, TRACK}
    peers = {k: card_bar(b, vm, k) for k in (1, 2) if card_bar(b, vm, k)}
    assert peers                                                         # the demo's other devices list alex@ too
    for bar in peers.values():
        assert set(bar) == {DIM, TRACK} and bar.count(DIM) == mine.count(LIT)       # as long, and none of it lit
    quota_of(vm).update(here_frac=0.2, by_device={"": 0.2, "win-desk": 0.8})
    b = screen(vm, st)
    lit = {k: (card_bar(b, vm, k) or []).count(LIT) for k in range(3)}
    assert lit[0] < lit[1] and (lit[2] == 0 or card_bar(b, vm, 2) is None)          # each its own, not this machine's
    assert all(bar == sorted(bar, key=[LIT, DIM, TRACK].index) for k in range(3) if (bar := card_bar(b, vm, k)))


# ── devices ──

def test_devices_are_a_ring_a_row_each_their_days_and_the_pulls():
    """mockups/v4/r7-motion, drawDevicesTab: the ring beside the table, a device every four rows, the days from row 19."""
    vm = vm_with(UiState(range="30d", tab=DEVICES))
    assert devices_layout(180, 48, 3) == {"x": 2, "width": 176, "avail": 43, "size": (24.0, 25, 13), "pitch": 4, "vis": 3,
                                          "ring": (3, 2, 25, 13), "table": (32, 2, 146, 12), "chart": (2, 16, 128, 24),
                                          "pulls": (134, 16, 44, 27)}
    b = screen(vm, UiState(range="30d", tab=DEVICES))
    rows = text_of(b).split("\n")
    assert rows[3].startswith("  ── devices ─") and rows[3].rstrip().endswith("─ 3 linked over the tailnet · pulled every 30 s · 1 asleep ──")
    head = rows[5]
    assert [head.index(w) for w in ("device", "system", "state", "share of all devices")] == [36, 48, 62, 140]
    assert [head.index(w) + len(w) - 1 for w in ("last pull", "today", "30d", "all time")] == [100, 112, 124, 136]
    whole = sum(d["totals"]["all"] for d in vm.devices)
    tones = device_tones(vm, UiState(range="30d", tab=DEVICES))
    assert [tones[d["id"]] for d in vm.devices] == list(GREYS)
    book = account_book(vm)
    for k, d in enumerate(vm.devices):
        y, row = 7 + 4 * k, rows[7 + 4 * k]
        assert row[33:35] == "██" and b.get(33, y).fg == GREYS[k] and row[36:48].rstrip() == d["name"]
        assert (b.get(36, y).fg, b.get(36, y).bold) == (C["fg0"], True) and row[48:62].rstrip() == d["os"]
        state = row[62:92].rstrip()
        assert state == ("this machine · 3 running", "linked", "asleep")[k] and b.get(62, y).fg == C["fg1"]
        assert row[92:101].strip() == ("live" if k == 0 else d["state_text"].split("pulled ")[-1].split(" · ")[-1])
        assert [row[101:113].strip(), row[113:125].strip(), row[125:137].strip()] == [
            fmt_approx(d["totals"][key], d["estimates"][key]) for key in ("today", "range", "all")]
        assert [d["estimates"][key] > 0 for key in ("today", "range", "all")] == [False, k == 0, k == 0]    # the demo's imported days
        assert (b.get(136, y).fg, b.get(136, y).bold, b.get(124, y).fg) == (C["fg0"], True, C["fg1"])
        bar = [b.get(x, y) for x in range(140, 170)]                     # its share of all time, against the largest
        assert {c.fg for c in bar} <= {GREYS[k], C["bg2"]} and abs(sum(c.fg == GREYS[k] for c in bar) - 30 * d["totals"]["all"] / vm.devices[0]["totals"]["all"]) <= 1
        assert row.rstrip().endswith(f"{round(d['totals']['all'] / whole * 100)}%") and len(row.rstrip()) == 177
        # under it: its accounts in the range as one bar, and their names
        split = [b.get(x, y + 1) for x in range(36, 76)]
        want = [book[a["key"]]["color"] for a in d["accounts"]]
        seen = [c.fg for c in split]
        assert set(seen) <= set(want) and seen == sorted(seen, key=want.index) and rows[y + 1][36:76] == "▄" * 40
        legend = rows[y + 1][79:].split("█ ")[1:]
        assert [w.split()[0] for w in legend] == [book[a["key"]]["short"].split()[0] for a in d["accounts"]][:len(legend)]
        assert len(legend) >= 4 and legend[0].split()[-1] == f"{round(d['accounts'][0]['tokens'] / d['totals']['range'] * 100)}%"
        assert b.hit_at(40, y) == b.hit_at(40, y + 1) == f"device:{d['id']}" and b.hit_at(40, y + 2) is None
    assert rows[7][32] == "▌" and all(b.get(x, 7).bg == C["bg1"] for x in range(32, 178)) and b.get(31, 7).bg == C["bg0"]
    ring = {b.get(x, y).fg for y in range(5, 18) for x in range(3, 28) if b.get(x, y).ch not in " " and not b.get(x, y).ch.isalnum()}
    assert set(GREYS) <= ring and f"{round(vm.devices[0]['totals']['all'] / whole * 100)}%" in rows[11][3:28] and "macbook" in rows[12][3:28]

    # the days, stacked by device, and beside them the pulls
    assert rows[19].startswith("  ── tokens per day by device ─") and rows[19][:130].rstrip().endswith("█ win-laptop   last 30 days ──")
    plot = [[b.get(x, y) for x in range(4, 124)] for y in range(21, 41)]
    assert {c.fg for row in plot for c in row if c.ch != " "} == set(GREYS)
    for i in range(30):                                                  # a column per day, three cells and a gap
        col = [plot[j][i * 4] for j in range(20)]
        stack = [c.fg for c in reversed(col) if c.ch != " "]             # from the bottom: this machine, then the others
        assert stack == sorted(stack, key=GREYS.index), i
        assert all(plot[j][i * 4 + 3].ch == " " for j in range(20))
        day = sum(d["daily"][-30:][i] for d in vm.devices)
        assert bool(stack) == (day > 0)
    assert rows[41][4:123] == "─" * 119 and rows[42].rstrip().endswith("today") and b.get(120, 42).fg == C["accent"]
    assert rows[19][134:178].startswith("── pulls ─") and rows[19].rstrip().endswith("─ p pull now ──")
    assert rows[21][134:].rstrip() == "pulled every 30 s"                # the demo pulls nothing: no countdown
    assert rows[23][134:].split()[1:] == ["█", "win-desk", "last", "pull"] and rows[23][134:141].strip()[-1] in "sm"
    assert rows[24][134:].split()[1:] == ["█", "win-laptop", "last", "pull"]
    notes = " ".join(rows[y][134:].strip() for y in range(26, 33))
    assert "win-laptop is asleep: its numbers are from its last pull" in notes
    assert "Devices are pulled over the tailnet, your own machines only." in notes
    assert not re.search(r"\d+\.\d+\.\d+\.\d+|/Users|/home|~/", text_of(b))            # no address and no path


def test_the_pulls_count_down_and_list_what_each_brought():
    st = UiState(tab=DEVICES)
    vm = vm_with(st)
    now = vm.now
    vm.devices[1].update(last_pull=now - 12, state_text="pulled 12s ago")
    vm.pull_log = [PullEvent("win-laptop", now - 300, 0), PullEvent("win-desk", now - 42, 96_000),
                   PullEvent("win-desk", now - 12, 340_000)]
    assert next_pull(vm) == 18
    b = screen(vm, st)
    rows = [row[134:].rstrip() for row in text_of(b).split("\n")]
    assert rows[21] == "next pull in 18 s" and b.get(147, 21).fg == C["fg1"] and b.get(134, 21).fg == C["fg2"]
    assert [rows[y].split() for y in (23, 24, 25)] == [["12s", "█", "win-desk", "+340K"], ["42s", "█", "win-desk", "+96.0K"],
                                                       ["5m", "█", "win-laptop", "no", "change"]]       # the newest first
    assert rows[26] == "" and (b.get(143, 23).fg, b.get(143, 25).fg) == (GREYS[1], GREYS[2])
    assert screen(vm, st).row_text(11)[92:101].strip() == "12s ago"      # 12 s: the pull is no news any more
    vm.pull_log.append(PullEvent("win-desk", now - 1, 340_000))          # one has just landed: what it brought, for 3 s
    b = screen(vm, st)
    assert b.row_text(11)[92:101].strip() == "now +340K" and (b.get(100, 11).fg, b.get(100, 11).bold) == (C["fg0"], True)
    assert (b.get(156, 23).fg, b.get(156, 23).bold) == (C["fg0"], True) and next_pull(vm) == 29
    vm.pull_log = [PullEvent("win-desk", now - 400, 5)]                  # overdue, or pulled by something else: no countdown
    vm.devices[1]["last_pull"] = vm.devices[2]["last_pull"] = now - 400
    assert next_pull(vm) is None and screen(vm, st).row_text(21)[134:].rstrip() == "pulled every 30 s"
    vm.pull_log = [PullEvent("win-desk", now - 5 * i, i) for i in range(1, 30)]
    lines = [y for y in range(23, 46) if screen(vm, st).row_text(y)[145:].startswith("win-desk")]
    assert len(lines) == 8                                               # the last eight, no more


@pytest.mark.usefixtures("moving")
def test_a_pull_lights_its_devices_rows():
    st = pulled(UiState(tab=DEVICES), "win-desk", 50.0)
    vm = vm_with(st)
    vm.pull_log = [PullEvent("win-desk", vm.now - 0.2, 340_000)]
    rest = screen(vm, replace(st, pulled_at={}), motion=Motion(replace(st, pulled_at={}), None))
    first = Motion(st, 50.05)
    b = screen(vm, st, motion=first)
    assert first.busy
    lit = {b.get(x, y).bg for y in (11, 12) for x in range(32, 178)}
    assert C["bg0"] not in lit and len(lit) <= 2 and b.get(31, 11).bg == C["bg0"]   # its two rows, and only those
    assert {b.get(x, y).bg for y in (7, 8, 15, 16) for x in range(33, 178)} - {C["bg1"]} == {C["bg0"]}
    assert b.get(134, 23).bg != C["bg0"] and b.get(177, 23).bg != C["bg0"]          # and its newest line of the pulls
    assert b.get(134, 24).bg == b.get(134, 22).bg == C["bg0"]
    mid = Motion(st, 50.6)
    later = screen(vm, st, motion=mid)
    glow = later.get(60, 11).bg
    assert glow not in (C["bg0"], b.get(60, 11).bg) and mid.busy                    # it decays
    end = Motion(st, 51.0)
    done = screen(vm, st, motion=end)
    assert cells(done) == cells(rest) and not end.busy
    assert cells(screen(vm, st, motion=Motion(st, None))) == cells(rest)            # still: no light at all


# ── models ──

def test_models_are_a_ring_the_list_with_its_devices_and_filled_charts():
    """mockups/v4/r7-motion, drawModelsTab: ten models beside the ring, five filled charts from row 18."""
    st = UiState(range="30d", tab=MODELS)
    vm = vm_with(st)
    rows_ = vm.models["rows"]
    assert models_layout(180, 48, len(rows_)) == {"x": 2, "width": 176, "avail": 43, "size": (24.0, 25, 13), "vis": 10,
                                                  "charts": 5, "pitch": 5, "charts_at": 15, "ring": (3, 2, 25, 13),
                                                  "list": (32, 2, 146, 12), "plots": (2, 15, 176, 28)}
    b = screen(vm, st)
    rows = text_of(b).split("\n")
    head = rows[5]
    assert [head.index(w) for w in ("#", "model", "harness", "by device")] == [33, 36, 58, 153]
    assert [head.index(w) + len(w) - 1 for w in ("tokens", "share", "cost")] == [142, 149, 175]
    inks = model_colors(rows_)
    whole = sum(r["value"] for r in rows_)
    shares = device_shares(vm)
    assert set(shares) == set(vm.harnesses) and all(abs(sum(v) - 1) < 1e-9 and len(v) == 3 for v in shares.values())
    seen: dict[str, list] = {}
    for i, r in enumerate(rows_[:10]):
        y, row = 7 + i, rows[7 + i]
        assert row[33:36].strip() == str(i + 1) and row[36:58].rstrip() == r["model"] and row[58:69].rstrip() == f"█ {r['harness']}"
        assert b.get(58, y).fg == inks[i] and (b.get(36, y).bold, b.get(36, y).fg) == (i < 3, C["fg0"] if i < 3 else C["fg1"])
        seen.setdefault(r["harness"], []).append(inks[i])
        bar = [b.get(x, y) for x in range(70, 132)]
        assert {c.fg for c in bar} <= {inks[i], C["bg2"]} and abs(sum(c.fg == inks[i] for c in bar) - 62 * r["value"] / rows_[0]["value"]) <= 1
        assert row[133:143].strip() == fmt_approx(r["tokens"], r["estimated"]) and row[143:150].strip() == f"{round(r['value'] / whole * 100)}%"
        by = [b.get(x, y).fg for x in range(153, 165)]                   # the devices of its harness, this machine first
        assert rows[y][153:165] == "▄" * 12 and by == sorted(by, key=GREYS.index) and by[0] == GREYS[0]
        assert abs(by.count(GREYS[0]) - 12 * shares[r["harness"]][0]) <= 1
        assert row[165:176].strip() == (fmt_cost(r["cost"]) if r["cost"] else "–")
        assert b.hit_at(100, y) == f"row:{i}"
    for harness, colours in seen.items():                                # a model is a step of its harness's colour
        assert colours[0] == HARNESS[harness] and len(set(colours)) == len(colours)
    assert rows[7][32] == "▌" and all(b.get(x, 7).bg == C["bg1"] for x in range(32, 178))
    ring = {b.get(x, y).fg for y in range(5, 18) for x in range(3, 28) if b.get(x, y).ch not in " " and not b.get(x, y).ch.isalnum()}
    assert set(inks[:5]) <= ring and C["bg3"] in ring and f"{round(rows_[0]['value'] / whole * 100)}%" in rows[11][3:28]

    assert rows[18].startswith("  ── tokens per day · top 5 ─") and rows[18].rstrip().endswith("─ last 30 days · one scale for all five ──")
    peaks = [max(r["series"]) for r in rows_[:5]]
    for i, r in enumerate(rows_[:5]):
        y = 20 + 5 * i                                                   # four rows of area, a row between two charts
        assert rows[y + 1][3:26].split() == ["██", r["model"].removeprefix("claude-")] and b.get(3, y + 1).fg == inks[i]
        assert rows[y + 2][6:26].strip() == f"peak {fmt_tokens(peaks[i])}"
        area = [[b.get(x, y + j) for x in range(26, 162)] for j in range(4)]
        sunk = mix(inks[i], C["bg2"], ESTIMATED_DIM)                     # a day that is mostly imported: the model's colour, sunk
        tones = {c.fg for row in area for c in row if c.ch != " "}
        assert tones <= {inks[i], sunk, C["bg2"]} and (sunk in tones) == bool(r["est_series"])
        assert all(c.ch != " " for c in area[3])                         # filled down to its foot, and a foot where it is flat
        heights = [sum(c.ch != " " and c.fg in (inks[i], sunk) for c in col) for col in zip(*area)]
        assert 1 <= max(heights) <= 4 and (max(heights) == 4) == (peaks[i] > 0.75 * max(peaks) or max(heights) == 4)
        assert rows[y + 2].rstrip().endswith(fmt_tokens(r["value"])) and rows[y + 3].rstrip().endswith("in 30 days")
        assert rows[y + 4][26:162].strip() == "" or i == 4
    tallest = [max(sum(b.get(x, 20 + 5 * i + j).fg != C["bg2"] and b.get(x, 20 + 5 * i + j).ch != " " for j in range(4))
                   for x in range(26, 162)) for i in range(5)]
    top = peaks.index(max(peaks))                                        # one scale for all five: the highest peak fills
    assert tallest[top] == 4 and all(tallest[i] <= 4 * peaks[i] / max(peaks) + 1 for i in range(5))   # its four rows
    assert rows[45].rstrip().endswith("today") and b.get(161, 45).fg == C["accent"] and "Nov" in rows[45]
    assert all(not b.claimed(x, y) for y in range(46, 51) for x in range(180))      # the tank is left alone

    picked = vm_with(UiState(range="30d", tab=MODELS, harness="claude"))              # one harness: its models are its steps
    b = screen(picked, UiState(range="30d", tab=MODELS, harness="claude"))
    assert {r["harness"] for r in picked.models["rows"]} == {"claude"} and b.get(58, 7).fg == HARNESS["claude"]
    scoped = UiState(range="30d", tab=MODELS, device="win-desk")                      # a device in scope: the bar is that device's alone
    b = screen(vm_with(scoped), scoped)
    assert {b.get(x, 7).fg for x in range(153, 165)} == {C["fg1"]}
    for cols, rows_n in SIZES + SMALLER:
        L = models_layout(cols, rows_n - 4, 12)
        text = text_of(screen(vm, st, cols, rows_n))
        assert ("tokens per day · top" in text) == bool(L["charts"]) and (f"top {L['charts']} " in text or not L["charts"])
    vm.models = {"bins": [], "rows": []}
    assert "no model activity in range" in text_of(screen(vm, st))


# ── projects ──

def test_projects_have_their_harness_split_on_the_cell_and_their_devices_in_the_table():
    """mockups/v4/r7-motion, drawProjectsTab: the split along the foot of a cell, a ``by device`` column."""
    st = UiState(tab=PROJECTS)
    vm = vm_with(st)
    assert projects_layout(180, 48, len(vm.projects)) == {"x": 2, "width": 176, "avail": 43, "treemap": (2, 2, 176, 18),
                                                          "table_rule": 22, "pitch": 2, "vis": 9, "table": (1, 24, 178, 19)}
    b = screen(vm, st)
    rows = text_of(b).split("\n")
    hues = set(HARNESS.values())
    strips = [(x, y) for y in range(5, 23) for x in range(180) if b.get(x, y).fg in hues]
    assert strips and all(b.get(x, y).ch == "▄" and b.get(x, y).bg == C["bg2"] for x, y in strips)
    first = vm.projects[0]                                               # the largest: the first cell, its split at its foot
    y = max(y for x, y in strips if x < 20)
    foot = [b.get(x, y).fg for x in range(3, 60) if b.get(x, y).fg in hues and (x, y) in strips
            and all((i, y) in strips for i in range(4, x))]              # the first cell's: from its left edge, unbroken
    order = [HARNESS[h] for h in vm.harnesses if first["by_harness"].get(h)]
    assert foot == sorted(foot, key=order.index) and set(foot) <= set(order) and foot[0] == order[0] and len(set(foot)) >= 2
    share = first["by_harness"][vm.harnesses[0]] / sum(first["by_harness"].values())
    assert len(foot) >= 12 and abs(foot.count(order[0]) - len(foot) * share) <= 1
    name = first["key"].rsplit("/", 1)[-1][:12]
    assert name in rows[6] and {b.get(x, 6).fg for x in range(4, 4 + len(name))} == {C["fg0"]}       # the name stays neutral

    assert rows[25].startswith("  ── split by harness ─")
    head = rows[27]
    assert [head.index(w) for w in ("project", "split", "by device")] == [3, 19, 143]
    assert [head.index(w) + len(w) - 1 for w in ("tokens", "cost", "last active")] == [126, 138, 175]
    shares = device_shares(vm)
    for i, p in enumerate(vm.projects[:9]):
        y = 29 + 2 * i
        assert rows[y][3:18].rstrip() == p["key"].rsplit("/", 1)[-1][:15] and b.hit_at(60, y) == f"row:{i}"
        split = [b.get(x, y).fg for x in range(19, 115) if b.get(x, y).ch == "█"]
        assert split and set(split) <= hues and abs(len(split) - 96 * p["tokens"] / vm.projects[0]["tokens"]) <= 1
        assert rows[y][116:127].strip() == fmt_tokens(p["tokens"]) and rows[y][128:139].strip() == fmt_cost(p["cost"])
        by = [b.get(x, y).fg for x in range(143, 157)]
        whole = sum(p["by_harness"].values())
        here = sum(v / whole * shares[h][0] for h, v in p["by_harness"].items())
        assert rows[y][143:157] == "▄" * 14 and by == sorted(by, key=GREYS.index) and abs(by.count(GREYS[0]) - 14 * here) <= 1
        assert rows[y].rstrip().endswith(" ago") or rows[y].rstrip().endswith("now")
        assert rows[y + 1].strip() == ""
    assert rows[29][2] == "▌" and all(b.get(x, 29).bg == C["bg1"] for x in range(2, 178))
    assert "/Users" not in text_of(b) and "~/" not in text_of(b)         # only the last part of a path
    small = screen(vm, st, 100, 30)                                      # too narrow for the devices: the split and the numbers stay
    assert "by device" not in text_of(small) and "split" in small.row_text(next(y for y in range(30) if "project " in small.row_text(y)))
