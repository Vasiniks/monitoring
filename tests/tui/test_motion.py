"""Motion as clocks: progress, rolling numbers, the opening, the tab switch, help unfolding, the tank filling.

Only made-up data: the demo store. Time is a number the test sets; nothing here waits for an animation.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

import pytest
from conftest import demo_app, demo_frame_180x52, vm_with

from agentmon.tui.canvas import Canvas
from agentmon.tui.cells import Buffer, rule
from agentmon.tui.motion import (
    ACCENT_MS,
    ENTRANCE_MS,
    FILL_MS,
    NUDGE_COLS,
    OPENING_K,
    OVERLAY_MS,
    REST,
    ROLL_MS,
    SWITCH_MS,
    Motion,
    Roller,
    ease_inout,
    ease_out,
    in_time,
    progress,
    unfold,
)
from agentmon.tui.palette import C, mix
from agentmon.tui.side import draw_quotas, draw_top_bar
from agentmon.tui.state import UiState, apply_action, apply_key, at_rest, opened, pulled
from agentmon.tui.views import BODY_TOP, draw_screen, nudge
from agentmon.tui.views.tabs import HELP_DIM, draw_help
from agentmon.tui.water import World, draw_water, ground_colors, surface

pytestmark = pytest.mark.usefixtures("moving")      # the clocks start here as they do in the app

LIVE3 = [
    {"uid": "s-claude", "harness": "claude", "tokens": 1e6},
    {"uid": "s-opencode", "harness": "opencode", "tokens": 8e6},
    {"uid": "s-codex", "harness": "codex", "tokens": 33e6},
]


class Steady:
    """A steady clock that stands still until the test moves it."""

    def __init__(self, t: float = 100.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


_VMS: dict = {}


def vm_of(tab: int):
    """One view model per tab for the whole run: two frames to compare are of the same data at the same second."""
    if tab not in _VMS:
        _VMS[tab] = vm_with(UiState(tab=tab))
    return _VMS[tab]


def screen(st: UiState, now: float | None, cols: int = 180, rows: int = 52, roller: Roller | None = None):
    """The screen for ``st`` at ``now`` on the clock its clocks are from, and the frame's ``Motion``."""
    buf, motion = Buffer(cols, rows), Motion(st, now, roller)
    draw_screen(buf, vm_of(st.tab), st, "octant", "blocks", motion=motion)
    return buf, motion


def setting_at(buf: Buffer) -> int:
    """Where the key bar starts to say how motion is set, with the rate before it; the width where it says nothing.

    ``motion still`` is a cell longer than ``motion full``, so a still frame's rate starts a cell
    further left than a moving frame's: the cut is the same in both.
    """
    said = re.search(r"\S+ (tokens/min|running) +motion (full|still)", buf.row_text(buf.rows - 1))
    return buf.cols if said is None else said.start() - (1 if said.group(2) == "full" else 0)


def line(buf: Buffer, y: int) -> str:
    """A row's text; the key bar's up to where it says how motion is set."""
    return buf.row_text(y)[:setting_at(buf)] if y == buf.rows - 1 else buf.row_text(y)


def open_cells(buf: Buffer) -> list[list[bool]]:
    """The open mask, but for the cells beside the end of the key bar (the water keeps a cell off text)."""
    mask, cut = buf.open_mask(), setting_at(buf) - 2
    return [row if y < buf.rows - 2 else row[:cut] for y, row in enumerate(mask)]


def cells(buf: Buffer) -> list[tuple]:
    """Every cell and whether it is claimed, but for the end of the key bar: how motion is set is the one
    thing in which a still frame and a frame whose clocks have run out differ."""
    cut = setting_at(buf) if buf.rows > 1 else buf.cols
    return [(buf.get(x, y), buf.claimed(x, y)) for y in range(buf.rows) for x in range(buf.cols)
            if y < buf.rows - 1 or x < cut]


async def frames(pilot, n: int = 4) -> None:
    """Let the app's timers come round: long enough for ``n`` frames of the slower one, the water's."""
    await pilot.pause(n / 15 + 0.05)


# ── progress ──

def test_progress_endpoints():
    assert progress(10.0, 10.0, 0, 300) == 0.0 and progress(10.0, 10.3, 0, 300) == 1.0
    assert progress(10.0, 9.0, 0, 300) == 0.0 and progress(10.0, 99.0, 0, 300) == 1.0   # before the clock, long after
    assert progress(10.0, 10.1, 100, 300) == 0.0 and progress(10.0, 10.4, 100, 300) == 1.0    # the delay comes first
    assert 0.0 < progress(10.0, 10.25, 100, 300) < 1.0
    mid = progress(10.0, 10.15, 0, 300)
    assert mid == pytest.approx(1 - 0.5 ** 3) == pytest.approx(ease_out(0.5))           # cubic ease-out by default
    assert progress(10.0, 10.15, 0, 300, "inout") == pytest.approx(0.5) == ease_inout(0.5)
    assert progress(10.0, 10.075, 0, 300, "inout") == pytest.approx(4 * 0.25 ** 3)
    assert progress(10.0, 10.075, 0, 300, "linear") == pytest.approx(0.25)
    steps = [progress(0.0, t / 100, 50, 400, ease) for ease in ("out", "inout", "linear") for t in range(60)]
    assert all(0.0 <= p <= 1.0 for p in steps)
    assert all(a <= b for a, b in zip(steps[:60], steps[1:60]))                         # it never goes back
    assert progress(10.0, 10.0, 0, 0) == 1.0 and progress(10.0, 10.05, 100, 0) == 0.0   # no duration: a step


def test_progress_is_one_when_still_or_never_started():
    assert progress(None, 10.0, 0, 300) == 1.0          # a clock that never started
    assert progress(10.0, None, 0, 300) == 1.0          # still: the app passes no time
    assert progress(None, None, 500, 300, "inout") == 1.0


def test_the_opening_stretches_an_entrance_by_half():
    assert OPENING_K == 1.5
    assert progress(0.0, 0.3, 0, 300, k=1.5) < 1.0 and progress(0.0, 0.45, 0, 300, k=1.5) == 1.0
    assert progress(0.0, 0.15, 100, 300, k=1.5) == 0.0                                  # the delay stretches too
    at_opening, after_switch = opened(UiState(), 50.0), apply_key(opened(UiState(), 50.0), "2", {"now": 60.0})[0]
    assert Motion(at_opening, 50.0).k == 1.5 and Motion(after_switch, 60.0).k == 1.0
    assert Motion(at_opening, 50.3).entrance(0, 300) < 1.0 and Motion(at_opening, 50.45).entrance(0, 300) == 1.0
    assert Motion(after_switch, 60.3).entrance(0, 300) == 1.0
    assert Motion(at_opening, 50.3).opening(0, 300) == 1.0                              # the opening's own things are not stretched


def test_an_entrance_is_over_in_a_second_however_long_its_cascade():
    """The rows of a cascade start a step apart, and there may be any number of them. The late ones are
    held to the entrance's end: 1 s after a tab switch, 1.5 s at the opening."""
    assert ENTRANCE_MS == 1000 and ENTRANCE_MS * OPENING_K == 1500
    assert [in_time(420 + n * 45, 400)[0] for n in range(8)] == [420, 465, 510, 555, 600, 600, 600, 600]   # the quota bars
    assert in_time(0, 300) == (0, 300) and in_time(700, 300) == (700, 300) and in_time(701, 300) == (700, 300)
    assert in_time(5000, 300) == (700, 300) and in_time(200, 1000) == (0, 1000)
    at_opening, after_switch = opened(UiState(), 50.0), apply_key(opened(UiState(), 50.0), "2", {"now": 60.0})[0]
    for delay in (0, 420, 420 + 5 * 45, 420 + 40 * 45, 10 ** 6):
        late, m = Motion(at_opening, 51.5), Motion(after_switch, 61.0)
        assert late.entrance(delay, 400) == 1.0 and not late.busy        # the opening: over at 1.5 s
        assert m.entrance(delay, 400) == 1.0 and not m.busy              # a tab switch: at 1 s
        roller = Roller()
        assert Motion(at_opening, 50.0, roller).roll("n", 88.0, delay, 400) == 0.0
        end = Motion(at_opening, 51.5, roller)
        assert end.roll("n", 88.0, delay, 400) == 88.0 and not end.busy  # a number counting up ends with it too
    m = Motion(at_opening, 51.49)
    assert m.entrance(10 ** 6, 400) < 1.0 and m.busy                     # held to the end, not brought forward of it
    assert Motion(at_opening, 50.0 + 1.5 * 0.6).entrance(10 ** 6, 400) == 0.0                   # it starts at 600 ms, stretched
    early = Motion(at_opening, 50.9)
    assert early.entrance(420, 400) == progress(50.0, 50.9, 420, 400, k=1.5) and 0 < early.entrance(420, 400) < 1   # the early rows: as they were


def test_a_part_given_longer_than_the_entrance_still_ends_with_it():
    """``in_time(200, 4000)`` gave a delay of 0 and left the four seconds as they were: an entrance that
    ran for four. The duration is held to the entrance too, so delay plus duration never passes it."""
    assert in_time(200, 4000) == (0, ENTRANCE_MS) and in_time(0, 1001) == (0, ENTRANCE_MS)
    for delay in (0, 1, 200, 700, 999, 1000, 5000, 10 ** 6):
        for dur in (0, 1, 300, 999, 1000, 1001, 4000, 10 ** 6):
            d, t = in_time(delay, dur)
            assert d >= 0 and t >= 0 and d + t <= ENTRANCE_MS
            assert (d, t) == (delay, dur) or delay + dur > ENTRANCE_MS     # what fits is left as it was asked
    at_opening, after_switch = opened(UiState(), 50.0), apply_key(opened(UiState(), 50.0), "2", {"now": 60.0})[0]
    for st, end in ((at_opening, 51.5), (after_switch, 61.0)):
        m = Motion(st, end)
        assert m.entrance(200, 4000) == 1.0 and not m.busy               # over with the entrance, not three seconds on
        half = Motion(st, st.entered_at + (end - st.entered_at) / 2)
        assert 0.0 < half.entrance(200, 4000) < 1.0 and half.busy        # and on its way all the while
        roller = Roller()
        assert Motion(st, st.entered_at, roller).roll("n", 88.0, 200, 4000) == 0.0
        done = Motion(st, end, roller)
        assert done.roll("n", 88.0, 200, 4000) == 88.0 and not done.busy  # a number given four seconds ends with it too
    assert Motion(None, None).entrance(200, 4000) == 1.0                 # still: at its end at once


def test_twelve_quota_windows_grow_within_the_opening():
    """Six windows ran to 1.57 s: 45 ms a window, times 1.5. Any number of them is over at 1.5 s."""
    quotas = [{"account": f"account {i // 2}", "window": ("5h window", "weekly")[i % 2], "used_pct": 20 + i * 6,
               "resets_at": 4000.0, "here_frac": 0.5, "short": f"account {i // 2}", "colour": C["fg1"], "on": True}
              for i in range(12)]
    st = opened(UiState(), 50.0)
    for kw in ({}, {"here": "mac-mini"}):                                # one device, and device first
        rest = Buffer(46, 40)
        draw_quotas(rest, 2, 0, 42, quotas, now=0.0, motion=Motion(st, None), **kw)
        roller, busy = Roller(), {}
        for ms in (0, 600, 1200, 1490, 1500, 1570):
            b, m = Buffer(46, 40), Motion(st, 50.0 + ms / 1000, roller)
            draw_quotas(b, 2, 0, 42, quotas, now=0.0, motion=m, **kw)
            busy[ms] = m.busy
        assert busy == {0: True, 600: True, 1200: True, 1490: True, 1500: False, 1570: False}
        assert [b.get(x, y) for y in range(40) for x in range(46)] == [rest.get(x, y) for y in range(40) for x in range(46)]


def test_a_late_quota_groups_line_comes_in_before_its_bars():
    """Past the seventh window a bar is held to the entrance's end and starts at 600 ms. The line over a
    late group was held on its own, to 700: it came in after the bars it names. It is counted from where
    its first bar does start, 20 ms before it, as the line of an early group always was."""
    quotas = [{"account": f"account {i // 2}", "window": ("5h window", "weekly")[i % 2], "used_pct": 90 - i * 3,
               "resets_at": 4000.0, "here_frac": 0.5, "short": f"account {i // 2}", "colour": C["fg1"], "on": i < 8}
              for i in range(12)]
    rest = Buffer(46, 40)
    draw_quotas(rest, 2, 0, 42, quotas, now=0.0, here="mac-mini")
    rows = [rest.row_text(y)[2:44].rstrip() for y in range(40)]
    heads = [rows.index("on mac-mini · this machine"), rows.index("only on other devices")]
    assert heads[1] - heads[0] == 10                                     # eight windows and an empty row under the first line
    bar = next(x for x in range(2, 44) if rest.get(x, heads[1] + 1).ch in "▄▖")      # where the bars start

    def first_seen(st: UiState, t0: float, k: float) -> list[tuple[float, float]]:
        """For each group, when its line first shows and when its first bar first has a lit cell, in ms of the entrance."""
        out = []
        for head in heads:
            line = grown = None
            for ms in range(0, 1001, 5):
                b = Buffer(46, 40)
                draw_quotas(b, 2, 0, 42, quotas, now=0.0, here="mac-mini", motion=Motion(st, t0 + ms * k / 1000))
                if line is None and b.get(2, head).fg != C["bg0"]:
                    line = ms
                if grown is None and any(b.get(x, head + 1).fg != C["bg2"] for x in range(bar, bar + 20)):
                    grown = ms
            out.append((line, grown))
        return out

    switched = replace(UiState(), entered_at=10.0)
    for st, t0, k in ((switched, 10.0, 1.0), (opened(UiState(), 50.0), 50.0, OPENING_K)):
        (line0, bar0), (line1, bar1) = first_seen(st, t0, k)
        assert 400 <= line0 <= 410 and line0 < bar0 <= 440               # the first group: its line at 400, its bars from 420
        assert 580 <= line1 <= 590 and line1 < bar1 <= 620               # the late one: 580, and its bars from 600
    assert in_time(420 + 8 * 45, 400) == (600, 400) and in_time(400 + 8 * 45, 300) == (700, 300)    # what each was held to
    still = Buffer(46, 40)                                               # still: all of it on the first frame
    draw_quotas(still, 2, 0, 42, quotas, now=0.0, here="mac-mini", motion=Motion(switched, None))
    assert [still.get(x, y) for y in range(40) for x in range(46)] == [rest.get(x, y) for y in range(40) for x in range(46)]


@pytest.mark.parametrize("cols,rows", ((180, 52), (240, 70), (140, 40), (120, 36)))
def test_the_opening_is_over_in_a_second_and_a_half_on_every_tab(cols, rows):
    """``r`` replays the opening on whichever tab is on show. None of them takes longer than the dashboard."""
    for tab in range(6):
        st = opened(UiState(tab=tab), 50.0)
        rest, _ = screen(at_rest(st), None, cols, rows)
        roller = Roller()
        busy = {ms: screen(st, 50.0 + ms / 1000, cols, rows, roller)[1].busy for ms in (0, 300, 900)}
        assert busy == {0: True, 300: True, 900: True}, (tab, cols, rows)
        b, m = screen(st, 51.5, cols, rows, roller)
        assert not m.busy and cells(b) == cells(rest), (tab, cols, rows)
    st = opened(UiState(), 50.0)                                         # the dashboard: under way until just before it
    assert screen(st, 51.45, cols, rows, Roller())[1].busy == (cols >= 140)


def test_a_frame_knows_whether_it_is_still_under_way():
    st = opened(UiState(), 50.0)
    m = Motion(st, 50.1)
    assert not m.busy and m.opening(0, 400) < 1.0 and m.busy
    m = Motion(st, 50.1)
    assert m.opening(200, 300) == 0.0 and m.busy                                        # waiting to start counts
    m = Motion(st, 60.0)
    assert (m.opening(0, 400), m.entrance(160, 800), m.switch(), m.overlay(), m.pull("win-desk")) == (1.0,) * 5
    assert not m.busy
    m = Motion(pulled(st, "win-desk", 59.5), 60.0)
    assert m.pull("laptop") == 1.0 and not m.busy and 0.0 < m.pull("win-desk") < 1.0 and m.busy


def test_at_rest_everything_is_at_its_end():
    st = pulled(apply_key(opened(UiState(), 50.0), "2", {"now": 50.0})[0], "win-desk", 50.0)
    for m in (REST, Motion(), Motion(st, None), Motion(None, 50.0), Motion(st, None, Roller())):
        assert m.still and m.k in (1.0, 1.5)
        assert (m.opening(0, 400), m.entrance(0, 300), m.switch(), m.overlay(), m.pull("win-desk"), m.rule()) == (1.0,) * 6
        assert m.roll("hero", 123.0, 160, 800) == 123.0 and not m.busy
    assert REST._rules == 0                                                             # the shared one keeps no count


def test_rules_start_one_after_another():
    m = Motion(apply_key(opened(UiState(), 0.0), "2", {"now": 50.0})[0], 50.09)
    first, second, third = m.rule(), m.rule(), m.rule()
    assert first == progress(50.0, 50.09, 0, 300) and second == progress(50.0, 50.09, 50, 300)
    assert third == progress(50.0, 50.09, 100, 300) == 0.0 and first > second > third
    m = Motion(opened(UiState(), 50.0), 50.1)                                           # at the opening, 1.5 times slower
    assert (m.rule(), m.rule()) == (progress(50.0, 50.1, 0, 300, k=1.5), progress(50.0, 50.1, 50, 300, k=1.5))


# ── rolling numbers ──

def test_a_rolling_number_stays_between_where_it_was_and_where_it_goes():
    r = Roller()
    assert r.roll("total", 100.0, 10.0) == 100.0 and not r.moving(10.0)                 # first seen: at rest
    seen = [r.roll("total", 500.0, 10.0 + t / 100) for t in range(0, 60)]
    assert seen[0] == 100.0 and seen[-1] == 500.0 and all(100.0 <= v <= 500.0 for v in seen)
    assert all(a <= b for a, b in zip(seen, seen[1:])) and seen[45] == 500.0            # there after 450 ms
    assert seen[22] == pytest.approx(100 + 400 * ease_out(0.22 / 0.45))
    assert r.moving(10.2) and r.rolling("total", 10.2) and not r.moving(10.45) and not r.rolling("other", 10.2)
    down = [r.roll("total", 20.0, 11.0 + t / 100) for t in range(0, 50)]                # and down again
    assert down[0] == 500.0 and down[-1] == 20.0 and all(20.0 <= v <= 500.0 for v in down)
    assert all(a >= b for a, b in zip(down, down[1:]))


def test_a_new_value_mid_roll_starts_from_the_number_on_show():
    r = Roller()
    r.roll("total", 0.0, 10.0)
    r.roll("total", 1000.0, 10.0)
    mid = r.roll("total", 1000.0, 10.2)
    assert 0.0 < mid < 1000.0
    again = r.roll("total", 400.0, 10.2)                                                # the value changes mid-roll
    assert again == mid                                                                 # no jump: it goes on from here
    path = [r.roll("total", 400.0, 10.2 + t / 100) for t in range(0, 50)]
    assert path[-1] == 400.0 and all(min(mid, 400.0) <= v <= max(mid, 400.0) for v in path)
    assert path[44] != 400.0 and path[45] == 400.0                                      # a full 450 ms from the change
    assert ROLL_MS == 450


def test_a_figure_counts_up_with_its_tabs_entrance():
    r = Roller()
    assert r.roll("hero", 800.0, 10.0, since=10.0, delay_ms=160, dur_ms=800) == 0.0     # from nothing
    assert r.roll("hero", 800.0, 10.16, since=10.0) == 0.0 and r.moving(10.1)           # the delay
    assert 0.0 < r.roll("hero", 800.0, 10.5, since=10.0) < 800.0
    assert r.roll("hero", 800.0, 10.96, since=10.0) == 800.0 and not r.moving(10.96)
    late = Roller()                                                                     # first seen after its time: at rest
    assert late.roll("hero", 800.0, 12.0, since=10.0, delay_ms=160, dur_ms=800) == 800.0 and not late.moving(12.0)
    slow = Roller()                                                                     # the opening stretches it
    slow.roll("hero", 800.0, 10.0, since=10.0, delay_ms=160, dur_ms=800, k=1.5)
    assert slow.roll("hero", 800.0, 10.96, since=10.0) < 800.0 and slow.roll("hero", 800.0, 11.44, since=10.0) == 800.0


def test_rolling_numbers_never_move_when_still():
    r = Roller()
    assert r.roll("total", 100.0, None) == 100.0 and r.roll("total", 900.0, None) == 900.0
    assert len(r) == 0 and not r.moving(None) and not r.rolling("total", None)          # and nothing is remembered
    st = opened(UiState(), 10.0)
    assert Motion(st, None, r).roll("hero", 5.0, 160, 800) == 5.0 and Motion(st, 10.0, None).roll("hero", 5.0) == 5.0


def test_another_tab_counts_up_again_but_the_kept_figures_go_on():
    r = Roller()
    st = opened(UiState(), 10.0)
    m = Motion(st, 10.3, r)
    hero, share = m.roll("hero", 900.0, 160, 800, keep=True), m.roll("share", 0.5, 300, 420)
    assert 0.0 < hero < 900.0 and share == 0.0 and m.busy                               # 1.5 times slower at the opening
    assert Motion(st, 20.0, r).roll("hero", 900.0, keep=True) == 900.0
    r.enter()                                                                           # a tab switch
    assert len(r) == 1 and r.roll("hero", 900.0, 20.0) == 900.0
    st2 = apply_key(st, "2", {"now": 20.0})[0]
    assert Motion(st2, 20.0, r).roll("share", 0.5, 300, 420) == 0.0                     # counts up again
    r.clear()                                                                           # the opening again
    assert len(r) == 0


# ── the buffer: wipe, fade, shift, clip ──

def test_wipe_shows_a_region_up_to_a_front_from_the_left():
    def drawn() -> Buffer:
        b = Buffer(20, 3)
        b.put(2, 1, "abcdefghij", C["fg0"], C["bg1"], bold=True)
        return b
    full = drawn()
    b = drawn(); b.wipe(2, 1, 10, 1, 1.0)
    assert cells(b) == cells(full)                                                      # at 1 nothing is taken back
    b = drawn(); b.wipe(2, 1, 10, 1, 0.5)
    assert b.row_text(1) == "  abcde" + " " * 13
    assert (b.get(7, 1).bg, b.get(7, 1).bold) == (C["bg0"], False) and b.get(6, 1) == full.get(6, 1)
    assert all(b.claimed(x, 1) for x in range(2, 12))                                   # its cells stay its own
    b = drawn(); b.wipe(2, 1, 10, 1, 0.0, C["bg1"])
    assert b.row_text(1).strip() == "" and {b.get(x, 1).bg for x in range(2, 12)} == {C["bg1"]}
    b = drawn(); b.wipe(2, 1, 10, 1, -3.0)
    assert b.row_text(1).strip() == ""                                                  # under 0 is 0
    b = drawn(); b.wipe(-5, -5, 100, 100, 0.0)                                          # past every edge: no error
    assert b.row_text(1).strip() == ""
    b = Buffer(10, 1); b.put(0, 0, "a界b界c"); b.wipe(0, 0, 10, 1, 0.2)                 # the front cuts a wide character
    assert b.row_text(0) == "a" + " " * 9 and b.get(1, 0).ch == " "
    b = Buffer(10, 1); b.put(0, 0, "a界b界c"); b.wipe(0, 0, 5, 1, 0.0)                  # and the region's end cuts one
    assert b.row_text(0) == " " * 6 + "c" + " " * 3


def test_fade_brings_text_and_fills_up_out_of_what_is_behind_them():
    def drawn() -> Buffer:
        b = Buffer(12, 3)
        b.ground = ["#101820", "#0D1B27", "#0B1218"]
        b.put(0, 1, "ab", C["fg0"])                                                     # text standing in the water
        b.fill(4, 1, 3, 1, C["bg2"])
        b.put(4, 1, "c", C["accent"], C["bg2"])                                         # text on a fill
        return b
    full = drawn()
    b = drawn(); b.fade(0, 0, 12, 3, 1.0)
    assert cells(b) == cells(full)
    b = drawn(); b.fade(0, 0, 12, 3, 0.0)
    assert b.row_text(1) == full.row_text(1)                                            # nothing moves
    assert b.get(0, 1).fg == "#0D1B27" and b.get(0, 1).bg == C["bg0"]                   # the row's water: not to be seen
    assert b.get(4, 1).bg == "#0D1B27" and b.get(4, 1).fg == "#0D1B27" and b.get(5, 1).bg == "#0D1B27"
    b = drawn(); b.fade(0, 0, 12, 3, 0.5)
    assert b.get(0, 1).fg == mix("#0D1B27", C["fg0"], 0.5)
    half = mix("#0D1B27", C["bg2"], 0.5)
    assert b.get(4, 1).bg == half and b.get(4, 1).fg == mix(half, C["accent"], 0.5)
    assert b.get(8, 1) == full.get(8, 1) and b.get(0, 0) == full.get(0, 0)              # empty ground is left alone
    b = drawn(); b.fade(0, 0, 12, 3, 0.0, keep_bg=True)                                 # a bar: the fill stays
    assert b.get(4, 1).bg == C["bg2"] and b.get(4, 1).fg == C["bg2"] and b.get(5, 1).bg == C["bg2"]
    b = drawn(); b.fade(4, 1, 3, 1, 0.0)                                                # only the region
    assert b.get(0, 1) == full.get(0, 1) and b.get(4, 1).fg == "#0D1B27"
    b = drawn(); b.ground = None; b.fade(0, 0, 12, 3, 0.0)                              # no water known: the ground colour
    assert b.get(0, 1).fg == C["bg0"] and b.get(4, 1).bg == C["bg0"]
    assert [b.claimed(x, 1) for x in range(12)] == [full.claimed(x, 1) for x in range(12)]


def test_shift_moves_rows_sideways_with_their_claims():
    def drawn() -> Buffer:
        b = Buffer(12, 4)
        for y in range(4):
            b.put(0, y, "0123456789ab", C["fg0"], C["bg1"])
        b.hit(0, 1, 3, 1, "row:0")
        return b
    b = drawn(); b.shift(1, 3, 3)
    assert [b.row_text(y) for y in range(4)] == ["0123456789ab", "   012345678", "   012345678", "0123456789ab"]
    assert b.get(0, 1) == Buffer(1, 1).get(0, 0) and not b.claimed(2, 1) and b.claimed(3, 1)
    assert b.get(3, 1).bg == C["bg1"] and b.hit_at(1, 1) == "row:0"                     # click targets stay
    b = drawn(); b.shift(1, 3, -3)
    assert b.row_text(1) == "3456789ab   " and not b.claimed(11, 1) and b.claimed(8, 1)
    b = drawn(); b.shift(0, 4, 0)
    assert cells(b) == cells(drawn())
    b = drawn(); b.shift(-2, 99, 40)                                                    # further than the grid is wide
    assert all(b.row_text(y).strip() == "" for y in range(4)) and not any(b.claimed(x, 0) for x in range(12))
    b = Buffer(6, 1); b.put(0, 0, "ab界cd"); b.shift(0, 1, 3)                           # a wide character over the edge
    assert b.row_text(0) == "   ab " and b.get(5, 0).ch == " "
    b = Buffer(6, 1); b.put(0, 0, "界abcd"); b.shift(0, 1, -1)
    assert b.row_text(0) == " abcd " and b.get(0, 0).ch == " "


def test_clip_rows_keeps_writes_inside_a_band():
    b = Buffer(10, 6)
    with b.clip_rows(2, 4):
        for y in range(6):
            b.put(0, y, "x")
        b.fill(5, 0, 2, 6, C["bg1"])
        b.claim(8, 0, 1, 6)
        with b.clip_rows(3, 9):                                                         # a clip inside a clip: both hold
            b.put(1, 2, "y"); b.put(1, 3, "y")
    assert [b.get(0, y).ch for y in range(6)] == [" ", " ", "x", "x", " ", " "]
    assert [b.get(5, y).bg == C["bg1"] for y in range(6)] == [False, False, True, True, False, False]
    assert [b.claimed(8, y) for y in range(6)] == [False, False, True, True, False, False]
    assert (b.get(1, 2).ch, b.get(1, 3).ch) == (" ", "y")
    b.put(0, 0, "z"); b.put(0, 5, "z")
    assert b.get(0, 0).ch == "z" and b.get(0, 5).ch == "z"                              # and it ends with the block
    with pytest.raises(RuntimeError):
        with b.clip_rows(0, 1):
            raise RuntimeError
    b.put(3, 4, "w")
    assert b.get(3, 4).ch == "w"                                                        # also after an error


def test_a_rule_draws_itself_from_the_left():
    full = Buffer(40, 1)
    end = rule(full, 2, 0, 36, "models", "5 of 9")
    for p, shown in ((0.0, 0), (0.25, 9), (0.5, 18), (1.0, 36)):
        b = Buffer(40, 1)
        assert rule(b, 2, 0, 36, "models", "5 of 9", p) == end                          # the title ends where it will
        assert b.row_text(0) == full.row_text(0)[:2 + shown] + " " * (38 - shown)
        assert all(b.claimed(x, 0) for x in range(2, 38))                               # the row is the rule's at every p
    b = Buffer(40, 1); rule(b, 2, 0, 36, "models", "5 of 9", 1.0)
    assert cells(b) == cells(full)


def test_unfold_opens_from_the_middle_row():
    assert unfold(4, 44, 1.0) == (4, 44) and unfold(4, 44, 0.0) == (4 + 20, 3)          # two borders and a row
    assert unfold(4, 44, 0.5) == (4 + 11, 22) and unfold(10, 5, 0.1) == (11, 3)
    assert unfold(0, 2, 0.0) == (0, 2)                                                  # never more than it has
    for h in (3, 16, 19, 22, 44):
        steps = [unfold(7, h, p / 20) for p in range(21)]
        assert all(7 <= y and y + open_ <= 7 + h and 3 <= open_ <= h for y, open_ in steps)
        assert all(a[1] <= b[1] and a[0] >= b[0] for a, b in zip(steps, steps[1:]))     # it only opens


# ── the clocks on the state ──

def test_keys_and_clicks_start_the_clocks():
    st = opened(UiState(), 5.0)
    assert (st.opened_at, st.entered_at, st.switched_at, st.overlay_at, st.pulled_at) == (5.0, 5.0, None, None, {})
    right, _ = apply_key(st, "3", {"now": 9.0})
    assert (right.tab, right.switched_at, right.entered_at, right.switch_dir, right.switch_from) == (2, 9.0, 9.0, 1, 0)
    assert right.opened_at == 5.0
    left, _ = apply_key(right, "shift+tab", {"now": 12.0})
    assert (left.tab, left.switched_at, left.switch_dir, left.switch_from) == (1, 12.0, -1, 2)
    wrap, _ = apply_key(UiState(tab=5), "tab", {"now": 3.0})                            # round to the first: it is on the left
    assert (wrap.tab, wrap.switch_dir, wrap.switch_from) == (0, -1, 5)
    same, effect = apply_key(right, "3", {"now": 20.0})
    assert same is right and effect is None                                             # the tab it is on: nothing starts
    click, _ = apply_action(st, "tab:4", {"now": 7.0})
    assert (click.tab, click.switched_at, click.switch_dir, click.switch_from) == (4, 7.0, 1, 0)
    day, _ = apply_key(replace(st, day=date(2026, 12, 3)), "enter", {"now": 8.0})
    assert (day.tab, day.switched_at, day.switch_dir) == (1, 8.0, 1)                    # every way to another tab
    search, _ = apply_key(replace(st, tab=3), "slash", {"now": 8.5})
    assert (search.tab, search.switched_at, search.switch_dir, search.switch_from) == (1, 8.5, -1, 3)
    other, _ = apply_key(st, "t", {"now": 9.0})
    assert (other.opened_at, other.entered_at, other.switched_at, other.overlay_at) == (5.0, 5.0, None, None)

    help_, _ = apply_key(st, "question_mark", {"now": 30.0})
    assert help_.help and help_.overlay_at == 30.0
    closed, _ = apply_key(help_, "escape", {"now": 31.0})
    assert not closed.help and closed.overlay_at is None
    clicked, _ = apply_action(help_, "help:close", {"now": 31.0})
    assert not clicked.help and clicked.overlay_at is None

    land = pulled(pulled(st, "win-desk", 40.0), "laptop", 41.0)
    assert land.pulled_at == {"win-desk": 40.0, "laptop": 41.0} and st.pulled_at == {}
    assert pulled(land, "win-desk", 50.0).pulled_at == {"win-desk": 50.0, "laptop": 41.0}
    assert hash(land) == hash(replace(land, pulled_at={})) and land != replace(land, pulled_at={})
    assert land.data_key() == UiState().data_key()                                      # clocks read no data


def test_r_replays_the_opening_and_M_is_the_apps_to_switch():
    st = apply_key(opened(UiState(), 5.0), "2", {"now": 9.0})[0]
    again, effect = apply_key(st, "r", {"now": 20.0})
    assert effect == "replay" and (again.opened_at, again.entered_at, again.switched_at, again.switch_from) == (20.0, 20.0, None, None)
    assert again.tab == 1 and Motion(again, 20.0).k == 1.5                              # the tab it is on comes in again
    assert apply_key(st, "M", {"now": 20.0}) == (st, "motion") and apply_key(st, "M", {}) == (st, "motion")
    assert apply_key(st, "R", {"now": 20.0}) == (st, "rescan")
    help_ = replace(st, help=True)
    assert apply_key(help_, "r", {"now": 20.0}) == (help_, None) and apply_key(help_, "M", {"now": 20.0}) == (help_, None)
    typing = apply_key(st, "slash", {"now": 20.0})[0]
    assert apply_key(typing, "r", {"now": 21.0})[0].search == "r" and apply_key(typing, "M", {"now": 21.0})[0].search == "M"


def test_still_starts_no_clock():
    st = UiState()
    for ctx in ({}, {"now": None}):                                                     # still: the app has no time to give
        for key in ("2", "tab", "question_mark", "r", "slash"):
            after, effect = apply_key(st, key, ctx)
            assert at_rest(after) is after and effect is None
        assert apply_key(st, "r", ctx) == (st, None)                                    # nothing to replay
        clicked = apply_action(st, "tab:3", ctx)[0]
        assert clicked.tab == 3 and at_rest(clicked) is clicked
    assert opened(st, None) is st and pulled(st, "win-desk", None) is st
    busy = pulled(apply_key(apply_key(opened(st, 1.0), "2", {"now": 2.0})[0], "question_mark", {"now": 3.0})[0], "laptop", 4.0)
    rest = at_rest(busy)
    assert (rest.opened_at, rest.entered_at, rest.switched_at, rest.switch_from, rest.overlay_at, rest.pulled_at) == (
        None, None, None, None, None, {})
    assert rest == replace(UiState(), tab=1, help=True) and opened(busy, None) == rest  # what was chosen stays


# ── the screen: the opening, the tab switch, help ──

def test_the_chrome_arrives_at_the_opening():
    st = opened(UiState(), 50.0)
    rest, _ = screen(UiState(), None)
    tabs = rest.row_text(0)
    first, last = tabs.index("1 dashboard"), tabs.index("6 projects") + len("6 projects")
    clock_x = len(tabs.rstrip()) - 1

    b, m = screen(st, 50.0)                                                             # the first frame
    assert m.busy and b.row_text(0)[:last + 3].strip() == "mntr"                        # no tab yet
    assert {b.get(x, 0).bg for x in range(180)} == {C["bg1"]}                           # the bar itself is there
    assert b.get(clock_x, 0).fg == C["bg1"] and b.get(clock_x, 0).ch == rest.get(clock_x, 0).ch     # the clock: not to be seen
    assert b.row_text(1) == rest.row_text(1) and line(b, 51) == line(rest, 51)            # a fade moves nothing
    assert b.row_text(51).rstrip().endswith("motion full") and rest.row_text(51).rstrip().endswith("motion still")
    assert {b.get(x, 1).fg for x in range(180) if b.get(x, 1).ch != " "} == {C["bg0"]}  # on ground the water has not reached
    assert {b.get(x, 51).fg for x in range(180) if b.get(x, 51).ch != " "} == {C["bg1"]}

    b, m = screen(st, 50.2)                                                             # 200 ms: the tabs are half way
    shown = b.row_text(0)
    width = (last + 3) - first
    front = first + int(width * progress(50.0, 50.2, 0, 400) + 0.5)
    assert shown[:front] == tabs[:front] and shown[front:last + 3].strip() == "" and first < front < last
    assert b.get(clock_x, 0).fg == C["bg1"]                                             # the clock starts at 200 ms
    assert b.get(2, 51).fg == C["bg1"] and b.get(2, 1).fg not in (C["bg0"], rest.get(2, 1).fg)     # the filter bar is coming

    b, m = screen(st, 50.4)
    assert b.row_text(0)[:last] == tabs[:last] and m.busy                               # the tabs are in after 400 ms
    b, m = screen(st, 50.7)
    assert b.get(clock_x, 0).fg == rest.get(clock_x, 0).fg and b.get(2, 1).fg == rest.get(2, 1).fg
    assert b.get(2, 51).fg not in (C["bg1"], rest.get(2, 51).fg) and m.busy             # the key bar comes last
    b, m = screen(st, 50.98)                                                            # 980 ms: the bars are all there,
    bars = [(b.get(x, y), b.claimed(x, y)) for y in (0, 1, 51) for x in range(setting_at(b))]
    assert bars == [(rest.get(x, y), rest.claimed(x, y)) for y in (0, 1, 51) for x in range(setting_at(rest))]
    assert m.busy                                                                       # and the dashboard is still arriving
    b, m = screen(st, 51.5)
    assert not m.busy and cells(b) == cells(rest)                                       # 1.5 s: all there, and it stays
    b, m = screen(st, 5000.0)
    assert not m.busy and cells(b) == cells(rest)


def test_the_tab_nudge_moves_the_body_twelve_columns_and_settles():
    assert (NUDGE_COLS, SWITCH_MS) == (12, 330)
    st, _ = apply_key(opened(UiState(), 0.0), "2", {"now": 50.0})
    rest, _ = screen(at_rest(st), None)
    body = range(BODY_TOP, 51)

    def unmoved(state, now):
        """The tab as its own entrance has it at ``now``, without the nudge. R7: a tab draws itself in (its rules,
        rows and bars come one after another), and the nudge moves whatever of it is there."""
        return screen(replace(state, switched_at=None, switch_from=None), now)[0]

    b, m = screen(st, 50.0)                                                             # p = 0
    there = unmoved(st, 50.0)
    assert m.busy and st.switch_dir == 1
    for y in body:
        assert b.row_text(y) == " " * 12 + there.row_text(y)[:-12], y                   # 12 columns toward the new tab
        assert [b.claimed(x, y) for x in range(180)] == [False] * 12 + [rest.claimed(x, y) for x in range(168)]
    for y in (0, 1, 2, 51):
        assert line(b, y) == line(rest, y)                                              # the bars stay where they are
    ground = ground_colors(52)
    inked = [(x, y) for y in body for x in range(180) if b.get(x, y).ch != " "]
    assert inked and all(b.get(x, y).fg == (ground[y] if b.get(x, y).bg == C["bg0"] else b.get(x, y).bg)
                         for x, y in inked)                                             # and it is not to be seen yet
    assert b.open_mask() == there.open_mask() and b._held is not None                   # the water keeps the body's cells, unmoved

    b, m = screen(st, 50.0 + SWITCH_MS / 1000)                                          # p = 1: the nudge is over,
    assert cells(b) == cells(unmoved(st, 50.0 + SWITCH_MS / 1000)) and b._held is None  # the tab is still drawing in
    assert m.busy and b.row_text(BODY_TOP) == rest.row_text(BODY_TOP)                   # (its first rule is there)
    b, m = screen(st, 52.0)
    assert not m.busy and cells(b) == cells(rest) and b._held is None                   # and then it is the settled tab

    offsets = []
    for ms in range(0, 331, 33):
        b, _ = screen(st, 50.0 + ms / 1000)
        off = int((1 - progress(50.0, 50.0 + ms / 1000, 0, 330)) * 12 + 0.5)
        for y in (BODY_TOP, BODY_TOP + 2, BODY_TOP + 6):                                # the rule, the header, a row
            assert b.row_text(y) == " " * off + unmoved(st, 50.0 + ms / 1000).row_text(y)[:180 - off]
        offsets.append(off)
    assert offsets[0] == 12 and offsets[-1] == 0 and offsets == sorted(offsets, reverse=True)

    back, _ = apply_key(replace(st, tab=3), "1", {"now": 60.0})                         # to a tab on the left: from the left
    there0 = unmoved(back, 60.0)
    b, _ = screen(back, 60.0)
    assert back.switch_dir == -1 and all(b.row_text(y) == there0.row_text(y)[12:] + " " * 12 for y in body)

    b, _ = screen(st, 50.26)                                                            # it is in place before the nudge has ended
    assert int((1 - progress(50.0, 50.26, 0, 330)) * 12 + 0.5) == 0
    assert [b.row_text(y) for y in body] == [unmoved(st, 50.26).row_text(y) for y in body]


def test_nudge_alone_and_on_a_screen_with_no_body():
    st, _ = apply_key(UiState(), "2", {"now": 1.0})
    for cols, rows in ((180, 52), (40, 4), (20, 3), (5, 1)):
        b = Buffer(cols, rows)
        for y in range(rows):
            b.put(0, y, "x" * cols)
        nudge(b, Motion(st, 1.0))
        assert [b.row_text(y) for y in range(rows)] == [
            (" " * min(12, cols) + "x" * max(0, cols - 12)) if BODY_TOP <= y < rows - 1 else "x" * cols for y in range(rows)]
        nudge(b, REST)                                                                  # at rest: nothing
    draw_screen(Buffer(0, 0), vm_of(0), st, "octant", "blocks", motion=Motion(st, 1.0))


def test_the_accent_moves_from_the_tab_that_was_left():
    st, _ = apply_key(opened(UiState(), 0.0), "2", {"now": 50.0})

    def bar(now):
        b = Buffer(180, 1)
        draw_top_bar(b, 180, st.tab, 3, "12:00", Motion(st, now))
        text = b.row_text(0)
        return b, text.index("1 dashboard"), text.index("2 sessions")
    b, was, on = bar(50.0)
    assert (b.get(was, 0).fg, b.get(was + 2, 0).fg) == (C["accent"], C["accent"])       # it starts where it was
    assert (b.get(on, 0).fg, b.get(on + 2, 0).fg) == (C["fg2"], C["fg1"]) and b.get(on, 0).bold and not b.get(was, 0).bold
    b, was, on = bar(50.1)
    p = progress(50.0, 50.1, 0, ACCENT_MS)
    assert b.get(was + 2, 0).fg == mix(C["accent"], C["fg1"], p) and b.get(on + 2, 0).fg == mix(C["fg1"], C["accent"], p)
    assert b.get(was, 0).fg == mix(C["accent"], C["fg2"], p) and b.get(on, 0).fg == mix(C["fg2"], C["accent"], p)
    b, was, on = bar(50.2)
    rest = Buffer(180, 1); draw_top_bar(rest, 180, st.tab, 3, "12:00")
    assert cells(b) == cells(rest) and b.get(on, 0).fg == C["accent"] and b.get(was + 2, 0).fg == C["fg1"]


def test_help_unfolds_from_its_middle_row():
    st, _ = apply_key(opened(UiState(), 0.0), "question_mark", {"now": 50.0})
    under, _ = screen(replace(at_rest(st), help=False), None)
    rest, _ = screen(at_rest(st), None)                                                 # open: rows 4 to 47, columns 48 to 131
    assert rest.row_text(4)[48:56] == "╭─ keys " and rest.row_text(47)[48] == "╰"

    b, m = screen(st, 50.0)                                                             # p = 0: the middle band alone
    top, open_ = unfold(4, 44, 0.0)
    assert m.busy and (top, open_) == (24, 3)
    assert b.row_text(24)[48:132] == "╭" + "─" * 82 + "╮" and b.row_text(26)[48:132] == "╰" + "─" * 82 + "╯"
    assert b.row_text(25)[48:132] == rest.row_text(25)[48:132]                          # its own row of the text, in place
    for y in (*range(0, 24), *range(27, 52)):
        assert line(b, y) == line(under, y), y                                          # nothing of help anywhere else
        assert all(b.get(x, y) == under.get(x, y) for x in range(len(line(b, y)))), y    # and no veil yet
    assert "keys" not in b.row_text(24)                                                 # the words on the border come last
    assert open_cells(b) == open_cells(under) and b.hit_at(5, 5) == "help:close"

    b, m = screen(st, 50.066)                                                           # an early frame
    p = progress(50.0, 50.066, 0, OVERLAY_MS)
    top, open_ = unfold(4, 44, p)
    assert m.busy and 3 < open_ < 44 and b.row_text(top)[48] == "╭" and b.row_text(top + open_ - 1)[48] == "╰"
    for y in range(top + 1, top + open_ - 1):
        assert b.row_text(y)[48:132] == rest.row_text(y)[48:132]
    for y in (*range(0, top), *range(top + open_, 52)):
        assert line(b, y) == line(under, y), y
    assert b.get(2, 0).fg == mix(under.get(2, 0).fg, C["bg0"], HELP_DIM * p)            # the veil deepens with it
    assert b.get(0, 51).bg == mix(C["bg1"], C["bg0"], HELP_DIM * p) != rest.get(0, 51).bg

    b, m = screen(st, 50.2)
    assert not m.busy and cells(b) == cells(rest)                                       # open after 200 ms, and it stays
    for cols, rows in ((120, 40), (100, 30), (80, 24), (64, 18), (30, 8), (3, 2)):     # any size, any moment: no error
        for ms in (0, 50, 100, 150, 199):
            b, _ = screen(st, 50.0 + ms / 1000, cols, rows)
            assert b.hit_at(0, 0) == "help:close"
        b, m = screen(st, 50.2, cols, rows)
        full, _ = screen(at_rest(st), None, cols, rows)
        assert cells(b) == cells(full)
    box = Buffer(180, 52); draw_help(box, vm_of(0))                                     # left out: open
    assert box.row_text(4)[48:56] == "╭─ keys "


def test_a_clock_that_has_run_out_leaves_the_frame_at_rest():
    """Review focus 3: whatever was pressed mid-animation, once the clocks have run out the frame is the still one."""
    st = opened(UiState(), 10.0)
    for i, key in enumerate(("2", "question_mark", "escape", "tab", "3", "r", "6", "1", "question_mark")):
        st, _ = apply_key(st, key, {"now": 10.05 * (i + 2)})                            # each lands inside the one before
        for cols, rows in ((180, 52), (120, 36), (100, 30)):
            mid, _ = screen(st, 10.05 * (i + 2) + 0.03, cols, rows)                     # a frame mid-way: drawn, whole
            assert len(mid.row_text(0)) == cols and mid.row_text(0).lstrip().startswith("mntr")
            done, m = screen(st, 500.0, cols, rows)
            rest, _ = screen(at_rest(st), None, cols, rows)
            assert not m.busy and cells(done) == cells(rest), (key, cols, rows)


def test_still_draws_the_end_state_on_the_first_frame():
    st = UiState(tab=1, help=True)
    rest, m = screen(st, None)
    assert not m.busy and "╭─ keys " in rest.row_text(4)
    plain = Buffer(180, 52)
    draw_screen(plain, vm_of(1), st, "octant", "blocks")                                # no motion given at all
    assert [plain.row_text(y) for y in range(51)] == [rest.row_text(y) for y in range(51)]
    assert "motion" not in plain.row_text(51) and "r replay" not in plain.row_text(51)  # then the key bar cannot say how it is set
    assert rest.row_text(51).rstrip().endswith("motion still") and "r replay" in rest.row_text(51)
    clocks = replace(st, opened_at=1.0, entered_at=1.0, switched_at=1.0, switch_from=0, overlay_at=1.0)
    same, m = screen(clocks, None)                                                      # clocks, but no time: still
    assert not m.busy and cells(same) == cells(rest)


# ── the water fills the tank ──

def test_surface_rises_from_the_key_bar_to_the_bars():
    assert surface(52, 1.0) is None and surface(52, 1.5) is None
    assert surface(52, 0.0) == (51, 8) and surface(52, -1.0) == (51, 8)                 # empty: at the key bar's row
    rows = [surface(52, f / 200) for f in range(200)]
    assert all(2 <= r <= 51 and 0 <= e <= 8 for r, e in rows)
    heights = [(51 - r) * 8 + e for r, e in rows]
    assert heights == sorted(heights) and heights[-1] > 48 * 8                          # it only rises, an eighth at a time
    assert max(b - a for a, b in zip(heights, heights[1:])) <= 2
    assert surface(3, 0.5) is None and surface(0, 0.5) is None                          # no room for water: full
    full = ground_colors(52)
    half = ground_colors(52, 0.0, 0.5)
    row, eighths = surface(52, 0.5)
    bare = row + (0 if eighths >= 4 else 1)
    assert half[:bare] == [C["bg0"]] * bare and half[bare:] == full[bare:] and full[2] != C["bg0"]
    assert ground_colors(52, 0.0, 1.0) == full and ground_colors(52, 0.0, 0.0) == [C["bg0"]] * 52


def test_no_fish_above_the_surface_while_the_tank_fills():
    mask = [[2 <= y < 51] * 180 for y in range(52)]                                     # open water everywhere, to be strict
    w = World(180, 52, "octant"); w.set_open(mask); w.sync_sessions(LIVE3, {}); w.set_rate(5e6); w.warm(6)
    full = Buffer(180, 52)
    draw_water(full, w, mask, "octant")
    life = {(x, y) for y in range(52) for x in range(180) if full.get(x, y).ch != " "}
    assert life and min(y for _, y in life) < 20                                        # something swims high up
    ground = ground_colors(52)
    water = Buffer(180, 52)
    seen = set()
    for fill in (0.0, 0.1, 0.3, 0.5, 0.52, 0.7, 0.9, 0.99):
        assert draw_water(water, w, mask, "octant", 0.0, fill) == set(range(52))        # the surface moved: every row
        row, eighths = surface(52, fill)
        seen.add(eighths)
        for y in range(52):
            text = water.row_text(y)
            if y < row:
                assert text.strip() == "" and {water.get(x, y).bg for x in range(180)} == {C["bg0"]}, (fill, y)   # bare
            elif y == row and 0 < eighths < 8 and y < 51:
                assert set(text) == {" ▁▂▃▄▅▆▇█"[eighths]} and water.get(0, y).bg == C["bg0"]        # the surface
                assert water.get(0, y).fg == mix(ground[y], C["fish"], 0.1)
            elif y == row:
                assert text.strip() == ""                                                # nothing lives in its row
            else:
                assert all(water.get(x, y).bg != C["bg0"] or ground[y] == C["bg0"] for x in range(180) if text[x] == " ")
        below = {(x, y) for y in range(row + 1, 52) for x in range(180) if water.get(x, y).ch != " "}
        assert below <= life                                                            # what shows is what swims there
        if fill >= 0.5:
            assert below                                                                # and it does show below
        assert draw_water(water, w, mask, "octant", 0.0, fill) == set()                 # the same level again: nothing
    assert len(seen) > 2
    assert draw_water(water, w, mask, "octant", 0.0, 1.0) == set(range(52))
    assert cells(water) == cells(full)                                                  # full: as if it had never filled
    dim = Buffer(180, 52)
    draw_water(dim, w, mask, "octant", 0.5, 0.5)                                        # under a veil the surface sinks too
    row, eighths = surface(52, 0.5)
    assert dim.get(0, row).fg == mix(mix(ground[row], C["fish"], 0.1), C["bg0"], 0.5)


def test_the_surface_passes_behind_the_data():
    data = demo_frame_180x52()
    mask = data.open_mask()
    w = World(180, 52, "octant"); w.set_open(mask); w.sync_sessions(LIVE3, {}); w.warm(6)
    water = Buffer(180, 52)
    for fill in (0.2, 0.6, 0.95):
        draw_water(water, w, mask, "octant", 0.0, fill)
        row, _ = surface(52, fill)
        assert all(water.get(x, y).ch == " " for y in range(row + 1, 52) for x in range(180) if not mask[y][x])
        assert all(water.get(x, y).ch == " " for y in range(row) for x in range(180))


# ── the app ──

async def test_the_motion_timer_stops_when_the_opening_has_ended(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    steady = Steady(100.0)
    app = demo_app(mono=steady)
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert not app.still and (app.st.opened_at, app.st.entered_at) == (100.0, 100.0)
        assert app._anim is not None and app._water_timer is not None                   # the opening is under way
        assert canvas.text_dump().split("\n")[0][:100].strip() == "mntr"                # time stands at its first moment
        assert canvas.water_text_dump().strip() == "" and canvas.ground == [C["bg0"]] * 52      # an empty tank
        steady.t = 100.5
        await frames(pilot)
        assert app._anim is not None and "6 projects" in canvas.text_dump().split("\n")[0]
        row, eighths = surface(52, progress(100.0, 100.5, 0, FILL_MS, "inout"))
        water = canvas.water_text_dump().split("\n")
        assert all(line.strip() == "" for line in water[:row]) and "".join(water[row + 1:]).strip()
        steady.t = 101.0                                                                # the bars are in; the tank still fills,
        await frames(pilot)                                                             # and the dashboard is still arriving
        assert app._anim is not None and app._water_timer is not None
        assert surface(52, progress(100.0, 101.0, 0, FILL_MS, "inout")) is not None and canvas.ground[2] == C["bg0"]
        steady.t = 101.2                                                                # full
        await frames(pilot)
        assert canvas.ground == ground_colors(52) and app._anim is not None
        steady.t = 101.5                                                                # the last bar has grown, the last number counted
        await frames(pilot)
        assert app._anim is None and app._water_timer is not None
        rest = Buffer(180, 52)
        draw_screen(rest, app.vm, app.st, app.gs, app.hero_font, motion=Motion(app.st, None))
        assert [line(canvas.frame, y) for y in range(52)] == [line(rest, y) for y in range(52)]  # and the frame is the still one
        steady.t = 500.0
        app._draw()
        assert app._anim is None                                                        # it stays stopped


async def test_keys_start_and_stop_the_motion_timer(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    steady = Steady(100.0)
    app = demo_app(mono=steady)
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        steady.t = 110.0
        await frames(pilot)
        assert app._anim is None
        await pilot.press("2")                                                          # a tab switch
        assert (app.st.switched_at, app.st.switch_dir, app.st.switch_from) == (110.0, 1, 0) and app._anim is not None
        assert app.query_one(Canvas).text_dump().split("\n")[3].strip() == ""          # its rule is yet to be drawn
        steady.t = 110.1
        await frames(pilot)
        row = app.query_one(Canvas).text_dump().split("\n")[3]                         # on its way in from the right
        assert app._anim is not None and row.lstrip().startswith("── sessions ─") and 2 < len(row) - len(row.lstrip()) <= 14
        steady.t = 112.0                                                                # the tab has drawn itself in
        await frames(pilot)
        assert app._anim is None and app.query_one(Canvas).text_dump().split("\n")[3].startswith("  ── sessions")
        await pilot.press("question_mark")                                              # help unfolds
        assert app.st.overlay_at == 112.0 and app._anim is not None
        assert "╭─ keys " not in app.query_one(Canvas).text_dump()
        steady.t = 112.3
        await frames(pilot)
        assert app._anim is None and "╭─ keys " in app.query_one(Canvas).text_dump()
        await pilot.press("escape")
        assert app.st.overlay_at is None and app._anim is None
        await pilot.resize_terminal(120, 36)                                            # a resize mid-switch: a whole frame
        await pilot.press("4")
        await pilot.pause()
        text = app.query_one(Canvas).text_dump().split("\n")
        assert len(text) == 36 and all(len(row) == 120 for row in text) and app._anim is not None
        steady.t = 120.0
        await frames(pilot)
        assert app._anim is None

        app._roller.roll("kept", 1.0, 120.0, keep=True); app._roller.roll("tabs", 1.0, 120.0)
        await pilot.press("3")                                                          # a tab's own figures count up again
        rolls = app._roller._rolls                                                      # (R7: the devices tab has its own)
        assert "kept" in rolls and "tabs" not in rolls and ("device-all", "") in rolls
        await pilot.press("r")                                                          # the opening again, on this tab
        assert (app.st.opened_at, app.st.entered_at, app.st.tab) == (120.0, 120.0, 2) and "kept" not in app._roller._rolls
        assert app._anim is not None and app.query_one(Canvas).text_dump().split("\n")[0][:100].strip() == "mntr"
        assert app.query_one(Canvas).water_text_dump().strip() == ""                    # the tank is empty again
        steady.t = 130.0
        await frames(pilot)
        assert app._anim is None and app.query_one(Canvas).water_text_dump().strip()


async def test_M_switches_motion_while_the_app_runs(monkeypatch):
    monkeypatch.delenv("AGENTMON_MOTION", raising=False)
    steady = Steady(100.0)
    app = demo_app(mono=steady)
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert not app.still and app._anim is not None                                  # mid-opening
        await pilot.press("M")
        assert app.still and app._anim is None and app._water_timer is None             # no timer of either kind
        assert app.st == UiState() and app.toast == "motion: still"                     # and no clock
        text = canvas.text_dump()
        assert "6 projects" in text and "motion: still" in text                         # the frame is complete at once
        assert canvas.ground == ground_colors(52) and canvas.water_text_dump().strip()  # and the tank is full
        await pilot.press("2", "question_mark")
        assert app.st == UiState(tab=1, help=True) and app._anim is None                # still: there at once
        assert "╭─ keys " in canvas.text_dump()
        await pilot.press("escape", "r")
        assert app.st == UiState(tab=1) and app._anim is None                           # nothing to replay
        steady.t = 200.0
        await pilot.press("M")
        assert not app.still and app._water_timer is not None and app.toast == "motion: full"
        assert (app.st.opened_at, app.st.entered_at, app.st.tab) == (200.0, 200.0, 1)   # the opening plays
        assert app._anim is not None and canvas.text_dump().split("\n")[0][:100].strip() == "mntr"
        steady.t = 210.0
        await frames(pilot)
        assert app._anim is None and "2 sessions" in canvas.text_dump()


async def test_still_starts_no_clock_and_no_timer(monkeypatch):
    monkeypatch.setenv("AGENTMON_MOTION", "still")
    steady = Steady(100.0)
    app = demo_app(mono=steady)
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        assert app.still and app.st == UiState() and app._anim is None and app._water_timer is None
        first = canvas.text_dump()
        assert "6 projects" in first and "? help" in first and canvas.ground == ground_colors(52)
        assert canvas.water_text_dump().strip()                                         # the tank is full on the first frame
        await pilot.press("3", "question_mark", "escape", "r", "1")
        assert app.st == UiState() and app._anim is None and canvas.text_dump() == first
