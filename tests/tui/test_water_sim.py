"""The aquarium simulation: a fish per live session, a school that follows the token rate, bubbles."""

from __future__ import annotations

from agentmon.tui.palette import C, HARNESS
from agentmon.tui.water import World

LIVE3 = [
    {"uid": "s-claude", "harness": "claude", "tokens": 1e6},
    {"uid": "s-opencode", "harness": "opencode", "tokens": 8e6},
    {"uid": "s-codex", "harness": "codex", "tokens": 33e6},
]


def open_mask_fixture() -> list[list[bool]]:
    """180 x 52, open only in rows 46-50 (the tank) and in rows 15-18 for columns 4-80 (a band)."""
    m = [[False] * 180 for _ in range(52)]
    for y in range(46, 51):
        m[y] = [True] * 180
    for y in range(15, 19):
        for x in range(4, 81):
            m[y][x] = True
    return m


def school(w: World) -> list[int]:
    return [sum(not a.out for a in F.members) for F in w.flocks]


def test_deterministic():
    a, b = World(180, 52, "octant"), World(180, 52, "octant")
    for w in (a, b):
        w.set_open(open_mask_fixture()); w.sync_sessions(LIVE3, {}); [w.step(1 / 15) for _ in range(90)]
    assert [(f.x, f.y) for f in a.fish] == [(f.x, f.y) for f in b.fish]
    assert len(a.fish) == 3 and school(a) == school(b)
    assert [(m.x, m.y) for F in a.flocks for m in F.members] == [(m.x, m.y) for F in b.flocks for m in F.members]


def test_fish_cap_and_unknown_harness():
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture())
    live = [{"uid": f"u{i}", "harness": "qwen" if i == 0 else "claude", "tokens": i * 1e6} for i in range(12)]
    w.sync_sessions(live, {})
    assert len([f for f in w.fish if f.live]) == 6
    assert {f.live for f in w.fish} == {f"u{i}" for i in range(6, 12)}          # the largest by tokens
    w.sync_sessions([{"uid": "q", "harness": "qwen", "tokens": 9e9}], {})
    q = next(f for f in w.fish if f.live == "q")                               # the others may still be swimming out
    assert q.plan_name == "round" and q.color == C["fg1"]
    assert q.length == 40                                                      # 20 px new, 40 px from 33M tokens on


def test_fish_follow_their_harness():
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture()); w.sync_sessions(LIVE3, {})
    assert [(f.live, f.plan_name, f.color) for f in w.fish] == [
        ("s-claude", "round", HARNESS["claude"]), ("s-opencode", "dart", HARNESS["opencode"]),
        ("s-codex", "sail", HARNESS["codex"])]
    assert [round(f.length, 2) for f in w.fish] == [23.48, 29.85, 40.0]
    assert all(f.facing in (1, -1) for f in w.fish)


def test_fish_only_rest_in_open_water():
    w = World(180, 52, "octant"); m = open_mask_fixture(); w.set_open(m)
    w.sync_sessions(LIVE3, {})
    rested = 0
    for _ in range(40):                                                        # 20 s, looked at every half second
        w.warm(0.5)
        for f in w.fish:
            cx, cy = int(f.x // 2), int(f.y // 4)
            if 0 <= cx < 180 and 0 <= cy < 52 and f.resting:
                assert m[cy][cx]
                rested += 1
    assert rested > 20


def test_batches_make_bubbles():
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture()); w.sync_sessions(LIVE3, {})
    w.warm(2); n = len(w.bubbles); w.sync_sessions(LIVE3, {LIVE3[0]["uid"]: 50_000}); w.step(1 / 15)
    assert len(w.bubbles) > n
    assert len(w.bubbles) == n + 2 and w.bubbles[-2].s == 1                    # 28k to 70k: two, the first a ring
    y = [b.y for b in w.bubbles]
    w.warm(1)
    assert all(b.y < y0 for b, y0 in zip(w.bubbles, y))                        # they rise
    w.warm(6)
    assert w.bubbles == []                                                     # and are gone within a few seconds


def test_fish_leave_when_their_session_ends():
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture()); w.sync_sessions(LIVE3, {})
    w.warm(2)
    w.sync_sessions(LIVE3[1:], {})
    assert [f.live for f in w.fish] == [None, "s-opencode", "s-codex"]         # still on its way out
    gone = w.fish[0]
    for _ in range(15 * 40):
        w.step(1 / 15)
        if gone not in w.fish:
            break
    assert [f.live for f in w.fish] == ["s-opencode", "s-codex"]
    assert not -1.5 * gone.length <= gone.x <= w.w + 1.5 * gone.length        # it left through a side
    w.sync_sessions([], {})
    w.warm(40)
    assert w.fish == []


def test_rate_moves_the_school_between_quiet_and_busy():
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture())

    def peak(seconds: float) -> list[int]:
        top = [0, 0]
        for _ in range(int(seconds * 15)):
            w.step(1 / 15)
            top = [max(a, b) for a, b in zip(top, school(w))]
        return top

    w.set_rate(1_000_000)                                                      # about 1M a minute: quiet
    assert peak(15) == [6, 6]
    w.set_rate(5_600_000)                                                      # 5.6M: busy
    assert peak(30) == [15, 15]
    w.set_rate(1_000_000)
    w.warm(60)
    assert all(n <= 6 for n in school(w)) and peak(30) == [6, 6]
    w.set_rate(0)                                                              # nothing running: a few stay
    w.warm(60)
    assert peak(30) == [6, 6]


def _state(w: World) -> tuple:
    return (w.t, w.I, [(f.x, f.y) for f in w.fish], [(a.x, a.y) for F in w.flocks for a in F.members],
            [(b.x, b.y) for b in w.bubbles])


def _running() -> World:
    w = World(180, 52, "octant"); w.set_open(open_mask_fixture()); w.sync_sessions(LIVE3, {})
    w.set_rate(3_000_000); w.warm(2)
    return w


def test_a_rate_that_is_not_a_number_counts_as_no_rate():
    for bad in (float("nan"), float("inf"), float("-inf"), None):
        w = _running()
        w.set_rate(bad)
        assert w.rate == 0.0
        w.warm(30)                                                             # and the water goes on, down to quiet
        assert w.I == w.I and w.school_size() == 6 and len(w.fish) == 3
    w = World(180, 52, "octant"); w.set_rate(float("nan"))                     # before the first step as well
    assert w.rate == 0.0 and w.school_size() == 6
    w.set_open(open_mask_fixture()); w.warm(1)
    assert school(w) == [6, 6]


def test_a_step_that_is_not_a_time_does_nothing():
    for bad in (float("nan"), float("inf"), float("-inf"), 0.0, -1.0):
        w = _running()
        w.sync_sessions(LIVE3, {LIVE3[0]["uid"]: 50_000})
        before = _state(w)
        w.step(bad)
        assert _state(w) == before, bad
        w.step(1 / 15)                                                         # the batch waited for a real step
        assert w.t > before[0] and len(w.bubbles) == 2
        assert all(v == v for xy in _state(w)[2] + _state(w)[3] for v in xy)
    w = _running()
    before = _state(w)
    for bad in (float("nan"), float("inf"), 0.0, -3.0):
        w.warm(bad)
    assert _state(w) == before


def test_a_long_step_counts_as_a_fifth_of_a_second():
    a, b = _running(), _running()
    a.step(5.0); b.step(0.2)
    assert _state(a) == _state(b) and a.t == b.t


def test_a_world_with_no_cells_is_empty_and_still():
    for cols, rows, mask in ((0, 0, []), (0, 0, [[]]), (0, 5, [[]] * 5), (7, 0, []), (-3, -1, [])):
        w = World(cols, rows, "octant")
        assert (w.cols, w.rows, w.w, w.h) == (max(0, cols), max(0, rows), max(0, cols) * 2, max(0, rows) * 4)
        w.sync_sessions(LIVE3, {LIVE3[0]["uid"]: 50_000}); w.set_rate(3_000_000)
        w.set_open(mask)
        w.step(1 / 15); w.warm(2)
        assert w.t == 0.0 and w.flocks == [] and w.bubbles == []
        assert w.grass == [] or cols > 0
        assert not w.open_at(0, 0) and w.open_frac(0, 0, 3, 3) == 0.0
        assert [f.live for f in w.fish] == [s["uid"] for s in LIVE3] and not any(f.resting for f in w.fish)
    w.set_open(open_mask_fixture())                                            # the screen gets a size: the water wakes
    w.sync_sessions(LIVE3, {})
    w.warm(20)
    assert (w.cols, w.rows) == (180, 52) and len(w.grass) > 5 and len(w.flocks) == 2 and sum(school(w)) > 0
    assert len(w.fish) == 3 and sum(0 <= f.x <= w.w for f in w.fish) >= 2
