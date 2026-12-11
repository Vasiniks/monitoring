"""r7: the dashboard, the side column and the details, device first and with motion.

Every panel is drawn at the start of its motion, part way, at its end and still: the start shows
nothing that is not yet due, the way there never overshoots, and the end is the still frame. The
expectations are written by hand from mockups/v4/r7-motion/index.html (drawHero, drawStrip, ring,
drawCalendar, drawModels, drawLive, drawQuotas, drawDevs, drillOverlay, filterBar, keyHints).

One device with no link is the other half: nothing to group by, so no group, no strip, one tone.

Demo data only: the devices are the demo's macbook, win-desk and win-laptop.
"""

from __future__ import annotations

import copy
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from conftest import vm_with
from test_layout import overlaps

from agentmon.query import fmt_approx, fmt_tokens
from agentmon.tui import ring as ring_module
from agentmon.tui.calendar import draw_calendar
from agentmon.tui.cells import Buffer
from agentmon.tui.hero import draw_device_strip, draw_hero, draw_odometer, hero_size, hero_text
from agentmon.tui.layout import dashboard_layout
from agentmon.tui.model import PRIVATE_FIELDS, PullEvent, quota_names
from agentmon.tui.modelchart import draw_model_charts
from agentmon.tui.motion import OPENING_K, OVERLAY_MS, PULSE_MS, Motion, Roller, unfold
from agentmon.tui.palette import HARNESS, C, mix
from agentmon.tui.ring import draw_ring, pct_str, ring_turns
from agentmon.tui.side import (ACCOUNT_WIDE, ELSEWHERE, PULL_MS, RING_PX, TABS, device_tones, draw_device_panel,
                               draw_filter_bar, draw_key_bar, draw_live, draw_quotas, key_items, quota_color,
                               quota_tones)
from agentmon.tui.state import DASHBOARD, UiState, apply_key, opened, pull_began, pulled
from agentmon.tui.views import dashboard as dashboard_module
from agentmon.tui.views import draw_screen
from agentmon.tui.views.tabs import account_windows
from agentmon.tui.views.dashboard import (DETAILS_DIM, account_colours, draw_details, live_names, pull_chips, quota_rows,
                                          scope_tones)

pytestmark = pytest.mark.usefixtures("moving")      # the clocks start here as they do in the app

NOW = 1_796_960_000.0
FIVE = ["claude", "opencode", "codex", "muse", "gemini"]
NAME = {v: k for k, v in C.items() if isinstance(v, str)}
TONES = device_tones(3)
SIZES = [(180, 52), (140, 40), (120, 36)]


# ── helpers ──

def text(buf: Buffer, y: int, x0: int = 0, x1: int | None = None) -> str:
    return "".join(buf.get(x, y).ch for x in range(x0, buf.cols if x1 is None else x1))


def dump(buf: Buffer) -> str:
    return "\n".join(text(buf, y) for y in range(buf.rows))


def find(buf: Buffer, y: int, s: str) -> int:
    x = text(buf, y).find(s)
    assert x >= 0, f"{s!r} is not in row {y}: {text(buf, y)!r}"
    return x


def cells_of(buf: Buffer, y: int, s: str):
    x = find(buf, y, s)
    return [buf.get(i, y) for i in range(x, x + len(s))]


def inks(buf: Buffer, y: int, s: str) -> set[str]:
    return {NAME.get(c.fg, c.fg) for c in cells_of(buf, y, s) if c.ch != " "}


def row_of(buf: Buffer, word: str, x0: int = 0) -> int:
    return next(y for y in range(buf.rows) if word in text(buf, y, x0))


def all_cells(buf: Buffer) -> list[tuple]:
    return [(buf.get(x, y), buf.claimed(x, y)) for y in range(buf.rows) for x in range(buf.cols)]


def glyphs(buf: Buffer) -> list[str]:
    """The characters alone: what a fade leaves as it is."""
    return [text(buf, y) for y in range(buf.rows)]


def moving(t_ms: float, roller: Roller | None = None, *, opening: bool = False, **clocks) -> Motion:
    """The frame ``t_ms`` after the tab came in at 100 s: a switch, or the opening, which plays 1.5 times slower."""
    st = replace(UiState(), entered_at=100.0, opened_at=100.0 if opening else None, **clocks)
    return Motion(st, 100.0 + t_ms / 1000, roller)


def alone(vm):
    """The same data as one device that is linked to nothing sees it."""
    out = copy.copy(vm)
    out.devices = vm.devices[:1]
    out.matrix = [m for m in vm.matrix if m.is_self]
    out.live = [s for s in vm.live if not s.get("device")]
    out.device_daily = {day: {"": by.get("", 0)} for day, by in vm.device_daily.items()}
    out.demo = False
    return out


@pytest.fixture(scope="module")
def vm():
    return vm_with(UiState(range="30d"))


def screen(vm, st: UiState = UiState(range="30d"), cols: int = 180, rows: int = 52, motion: Motion | None = None) -> Buffer:
    buf = Buffer(cols, rows)
    draw_screen(buf, vm, st, "octant", "blocks", **({} if motion is None else {"motion": motion}))
    return buf


def session(device: str = "", name: str = "", **kw) -> dict:
    base = {"uid": "claude:" + kw.get("title", "s"), "harness": "claude", "project": "/home/demo/code/atlas-api",
            "title": "Refactor billing", "model": "claude-opus-5-5", "tokens": 1_200_000, "updated": NOW - 30, "live": {},
            "device": device, "device_name": name, "account": "claude:work"}
    return {**base, **kw}


DEVICES = [{"id": "", "name": "mac-mini", "is_self": True, "state": "this device", "state_text": "this machine",
            "totals": {"all": 29_700_000_000}},
           {"id": "d1", "name": "win-desk", "is_self": False, "state": "synced", "state_text": "pulled 29s ago",
            "totals": {"all": 13_600_000_000}},
           {"id": "d2", "name": "laptop", "is_self": False, "state": "asleep", "state_text": "asleep · 2h ago",
            "totals": {"all": 5_400_000_000}}]


def quota(account: str, window: str, used: float, here: float | None, **kw) -> dict:
    return {"account": account, "short": account, "window": window, "used_pct": used, "resets_at": NOW + 7200,
            "here_frac": here, "colour": HARNESS["claude"], "on": True, **kw}


QUOTAS = [quota("personal", "5h window", 34, 0.5), quota("personal", "weekly", 88, 0.59),
          quota("work", "5h window", 12, 1.0), quota("api", "daily", 61, 0.0, on=False, colour=HARNESS["codex"])]


# ── the ring's sweep ──

def lit(buf: Buffer, x0: int, y0: int, w: int, h: int) -> set[tuple[int, int]]:
    return {(x, y) for y in range(y0, y0 + h) for x in range(x0, x0 + w) if buf.get(x, y).ch != " "}


def test_ring_turns_run_clockwise_from_twelve():
    turns = ring_turns([60, 25, 15], "octant", 25, 13)
    assert turns and all(0.0 <= t < 1.0 for t in turns.values())
    cx = sum(px for px, _ in turns) / len(turns)
    cy = sum(py for _, py in turns) / len(turns)
    for (px, py), t in turns.items():
        if abs(px - cx) > 4 and abs(py - cy) > 4:                     # clear of the axes: the quadrant says the turn
            quadrant = (0 if py < cy else 1) if px > cx else (3 if py < cy else 2)
            assert int(t * 4) == quadrant, (px, py, t)


@pytest.mark.parametrize("gs", ["octant", "sextant", "quadrant", "half"])
def test_ring_sweep_shows_what_the_hand_has_passed(gs):
    items = [("claude", 61, HARNESS["claude"]), ("opencode", 19, HARNESS["opencode"]), ("codex", 20, HARNESS["codex"])]
    frames = []
    for p in (0.0, 0.25, 0.5, 0.75, 1.0):
        b = Buffer(27, 15)
        draw_ring(b, 1, 1, 25, 13, items, gs, ("61%", "claude"), progress=p)
        assert all(b.claimed(x, y) for y in range(1, 14) for x in range(1, 26))      # the box is the ring's at every p
        frames.append(b)
    whole = Buffer(27, 15)
    draw_ring(whole, 1, 1, 25, 13, items, gs, ("61%", "claude"))
    label = {(x, 7) for x in range(1, 26) if whole.get(x, 7).ch.isalnum() or whole.get(x, 7).ch == "%"} | {
        (x, 8) for x in range(1, 26) if whole.get(x, 8).ch.isalpha()}
    shown = [lit(b, 1, 1, 25, 13) - label for b in frames]
    assert not shown[0] and all(a <= b for a, b in zip(shown, shown[1:]))             # it only ever grows
    assert all(x >= 13 for x, _ in shown[1]) and any(y <= 6 for _, y in shown[1])     # a quarter: the top right
    assert all(x >= 12 for x, _ in shown[2]) and len(shown[2]) > len(shown[1]) * 1.6  # a half: the right
    assert all_cells(frames[-1]) == all_cells(whole)                                  # the end is the ring
    half = frames[2]
    assert all(half.get(x, y).fg == whole.get(x, y).fg for x, y in shown[2])          # a slice keeps its colour


def test_ring_sweep_masks_the_kept_raster():
    items = [("a", 3, C["fg1"]), ("b", 2, C["fg2"])]
    draw_ring(Buffer(27, 15), 1, 1, 25, 13, items, "octant", ("", ""))
    before = ring_module._ring.cache_info()
    for i in range(30):
        draw_ring(Buffer(27, 15), 1, 1, 25, 13, items, "octant", ("", ""), progress=i / 30)
    after = ring_module._ring.cache_info()
    assert after.misses == before.misses and after.hits >= before.hits + 30           # one raster for the whole sweep


@pytest.mark.parametrize("cols,rows", SIZES + [(100, 30), (240, 70)])
def test_the_dashboards_ring_fades_in_only_what_its_hole_says(vm, monkeypatch, cols, rows):
    """It faded a 13 x 3 rectangle over the hole while the ring swept in around it. As a tab's ring
    (``tabs._tab_ring``), it fades the cells ``draw_ring`` says the words took, and no cell of the ring."""
    box = dashboard_layout(cols, rows)["ring"]
    if not box:
        return
    x, y, w, h = box
    said, faded = [], []
    real_ring, real_fade = dashboard_module.draw_ring, Buffer.fade

    def ring(buf, *a, **k):
        out = real_ring(buf, *a, **k)
        said.append(list(out))
        return out

    def fade(self, fx, fy, fw, fh, p, *a, **k):
        if x <= fx < x + w and y <= fy < y + h:                           # a fade that starts in the ring's box
            faded.append((fx, fy, fw, fh, p))
        return real_fade(self, fx, fy, fw, fh, p, *a, **k)

    monkeypatch.setattr(dashboard_module, "draw_ring", ring)
    monkeypatch.setattr(Buffer, "fade", fade)
    rest = screen(vm, cols=cols, rows=rows)
    assert len(said) == 1 and said[0] and all(n > 0 and x < sx and sx + n <= x + w and y < sy < y + h - 1 for sx, sy, n in said[0])
    assert [f[:4] for f in faded] == [(sx, sy, n, 1) for sx, sy, n in said[0]]      # a row of words each, as wide as they are
    words = {(i, sy) for sx, sy, n in said[0] for i in range(sx, sx + n)}
    assert all(rest.get(i, j).ch.isalnum() or rest.get(i, j).ch in " %<.-…" for i, j in words)   # words, no piece of the ring
    for ms in (0, 200, 430, 500, 640, 800):                              # through the sweep (160-720) and the words (420-720)
        said.clear()
        faded.clear()
        b = screen(vm, cols=cols, rows=rows, motion=moving(ms))
        p = {f[4] for f in faded}
        assert [f[:4] for f in faded] == [(sx, sy, n, 1) for sx, sy, n in said[0]] and len(p) == 1
        assert (p == {0.0}) == (ms <= 420) and (p == {1.0}) == (ms >= 720)
        for j in range(y, y + h):
            for i in range(x, x + w):
                c = b.get(i, j)
                if (i, j) not in words and c.ch != " ":                 # a piece of the ring the hand has passed:
                    assert c.fg == rest.get(i, j).fg, (ms, i, j)         # in its colour at once, never on its way up


def test_the_devices_ring_is_eight_pixels_in_a_box_of_eight_by_four():
    assert RING_PX == 8.0
    items = [("mac-mini", 61, TONES[0]), ("win-desk", 28, TONES[1]), ("laptop", 11, TONES[2])]
    b = Buffer(12, 6)
    draw_ring(b, 1, 1, 8, 4, items, "octant", ("", ""), radius=8.0, inner=4.0)
    cells = lit(b, 0, 0, 12, 6)
    assert cells and all(1 <= x <= 8 and 1 <= y <= 4 for x, y in cells) and {b.get(x, y).fg for x, y in cells} == set(TONES)
    assert b.get(4, 2).ch == " " or b.get(5, 3).ch == " "                             # a hole in the middle
    turns = ring_turns([61, 28, 11], "octant", 8, 4, radius=8.0, inner=4.0)
    xs, ys = [px for px, _ in turns], [py for _, py in turns]
    assert max(xs) - min(xs) + 1 <= 16 and max(ys) - min(ys) + 1 <= 16                # 8 pixels each way from the centre


# ── the odometer ──

def test_odometer_at_rest_is_the_number():
    for tokens in (0, 7, 950, 48_710_000_000, 2_734_271_459, 912_000_000):
        for font in ("blocks", "lines"):
            a, b = Buffer(100, 12), Buffer(100, 12)
            used, frac = draw_odometer(a, 2, 1, tokens, font)
            assert used == draw_hero(b, 2, 1, hero_text(tokens), font) == hero_size(hero_text(tokens), font)[0]
            assert frac == 1.0 and all_cells(a) == all_cells(b)


@pytest.mark.parametrize("font", ["blocks", "lines"])
def test_odometer_counts_up_in_place_and_ends_at_the_number(font):
    tokens = 2_734_271_459
    rest = Buffer(100, 12)
    width = draw_hero(rest, 2, 1, hero_text(tokens), font)
    roller, fracs, frames = Roller(), [], []
    for ms in range(0, 1100, 40):
        b = Buffer(100, 12)
        m = moving(ms, roller)
        used, frac = draw_odometer(b, 2, 1, tokens, font, None, m)
        assert used == width                                             # nothing beside it moves
        assert not lit(b, 2 + width, 0, 100 - 2 - width, 12) and not lit(b, 0, 0, 2, 12)
        assert 0.0 <= frac <= 1.0 and m.busy == (frac < 1.0)
        fracs.append(frac)
        frames.append(b)
    assert fracs[0] == 0.0 and fracs[4] == 0.0                          # it waits 160 ms,
    assert fracs == sorted(fracs) and 0.0 < fracs[10] < 1.0             # then only ever goes up
    assert fracs[-1] == 1.0 and all_cells(frames[-1]) == all_cells(rest)    # 160 + 800 ms: the number itself
    assert glyphs(frames[10]) != glyphs(rest)


def test_odometer_wheels_not_yet_reached_are_dark_zeros():
    roller = Roller()
    b = Buffer(100, 12)
    draw_odometer(b, 2, 1, 48_710_000_000, "blocks", None, moving(0, roller))
    first = {b.get(x, y).fg for y in range(1, 11) for x in range(2, 14) if b.get(x, y).ch != " "}
    assert first == {C["bg3"]}                                           # 00.00B: the tens are a zero in bg3, with no shadow
    b = Buffer(100, 12)
    draw_odometer(b, 2, 1, 48_710_000_000, "blocks", None, moving(700, roller))
    assert C["bg3"] not in {b.get(x, y).fg for y in range(1, 11) for x in range(2, 14) if b.get(x, y).ch != " "}


def test_odometer_still_is_the_end_state_and_a_new_size_is_simply_there():
    rest = Buffer(100, 12)
    draw_hero(rest, 2, 1, hero_text(2_734_271_459), "blocks")
    b = Buffer(100, 12)
    st = replace(UiState(), entered_at=100.0)
    used, frac = draw_odometer(b, 2, 1, 2_734_271_459, "blocks", None, Motion(st, None, Roller()))
    assert frac == 1.0 and all_cells(b) == all_cells(rest)
    roller = Roller()                                                    # settled on billions, then a filter leaves millions
    draw_odometer(Buffer(100, 12), 2, 1, 2_734_271_459, "blocks", None, moving(5000, roller))
    b, small = Buffer(100, 12), Buffer(100, 12)
    used, frac = draw_odometer(b, 2, 1, 912_000_000, "blocks", None, moving(5040, roller))
    draw_hero(small, 2, 1, hero_text(912_000_000), "blocks")
    assert frac == 1.0 and all_cells(b) == all_cells(small)              # other wheels: no roll between them


# ── the device strip ──

def parts_of(amounts, names=("mac-mini", "win-desk", "laptop")) -> list[dict]:
    out = []
    for i, (amount, name) in enumerate(zip(amounts, names)):
        full = [(name, C["fg0"], True), (" 9.9B", C["fg1"])]
        labels = [full, [(name, C["fg0"], True)]]
        if not i:
            labels.insert(0, [(name, C["fg0"], True), (" · this machine", C["fg2"]), (" 9.9B", C["fg1"])])
        out.append({"id": f"d{i}" if i else "", "amount": amount, "colour": TONES[i], "labels": labels})
    return out


def test_strip_splits_its_width_by_the_devices_amounts():
    b = Buffer(80, 4)
    assert draw_device_strip(b, 3, 1, 74, parts_of([61, 28, 11])) == 2
    bar = text(b, 1)
    assert bar[3:77].replace(" ", "") == "▄" * 72 and bar[:3].strip() == "" and bar[77:].strip() == ""
    runs = [len(run) for run in bar[3:77].split(" ")]
    assert runs == [44, 20, 8] and sum(runs) == 74 - 2                   # a cell apart, the shares of 72 cells
    starts = [3, 3 + 45, 3 + 45 + 21]
    assert [b.get(x, 1).fg for x in starts] == TONES
    assert [b.hit_at(x, y) for x in starts for y in (1, 2)] == ["device:", "device:", "device:d1", "device:d1", "device:d2", "device:d2"]
    assert text(b, 2, 3).rstrip() == "mac-mini · this machine 9.9B" + " " * 17 + "win-desk 9.9B" + " " * 5 + "laptop 9.9B"
    assert text(b, 2).rstrip().endswith("laptop 9.9B") and len(text(b, 2).rstrip()) == 77      # the last ends with the bar
    assert all(b.claimed(x, y) for y in (1, 2) for x in range(2, 78)) and not b.claimed(1, 1) and not b.claimed(40, 3)
    assert all(b.get(x, 2).bold for x in range(3, 11)) and not b.get(15, 2).bold


def test_strip_fills_in_step_with_the_count():
    def colours(frac):
        b = Buffer(80, 4)
        draw_device_strip(b, 3, 1, 74, parts_of([61, 28, 11]), frac)
        return b, [b.get(x, 1).fg for x in range(3, 77) if b.get(x, 1).ch != " "]

    b, none = colours(0.0)
    assert set(none) == {C["bg2"]} and text(b, 1)[3:77].replace(" ", "") == "▄" * 72            # the track, whole
    assert {b.get(x, 2).fg for x in range(3, 77) if b.get(x, 2).ch != " "} == {C["bg0"]}       # no label yet: the ground's
    b, half = colours(0.5)
    assert half[:36] == [TONES[0]] * 36 and set(half[36:]) == {C["bg2"]}                       # half the count: 36 of 72 cells
    assert b.get(3, 2).fg == C["fg0"] and find(b, 2, "win-desk") and b.get(find(b, 2, "win-desk"), 2).fg == C["bg0"]
    b, most = colours(0.7)
    assert most[:44] == [TONES[0]] * 44 and most[44:51] == [TONES[1]] * 7 and most[51] == C["bg2"]   # 50.4 of 72 cells
    assert text(b, 1)[3 + 45 + 6] == "▖" and b.get(find(b, 2, "win-desk"), 2).fg == C["fg0"]    # its label is up with it
    b, odd = colours(0.257)                                                                     # 37 half cells: a half-cell tip
    assert text(b, 1)[3 + 18] == "▖" and odd[18] == TONES[0] and odd[19] == C["bg2"]
    b, full = colours(1.0)
    assert full == [TONES[0]] * 44 + [TONES[1]] * 20 + [TONES[2]] * 8 and b.get(find(b, 2, "laptop"), 2).fg == C["fg0"]
    assert glyphs(colours(0.0)[0])[2] == glyphs(b)[2]                                           # the labels stand where they will


def test_strip_labels_shorten_as_few_as_they_must_and_the_first_last():
    b = Buffer(80, 4)
    draw_device_strip(b, 3, 1, 74, parts_of([66, 18, 16], ("macbook", "win-desk", "win-laptop")))
    assert text(b, 2, 3).rstrip() == "macbook · this machine 9.9B" + " " * 22 + "win-desk 9.9B  win-laptop"
    b = Buffer(80, 4)
    draw_device_strip(b, 3, 1, 40, parts_of([66, 18, 16], ("macbook", "win-desk", "win-laptop")))
    assert text(b, 2, 3).rstrip() == "macbook" + " " * 19 + "win-desk"        # the third has no room under its segment
    b = Buffer(80, 4)
    draw_device_strip(b, 3, 1, 24, parts_of([66, 18, 16], ("macbook", "win-desk", "win-laptop")))
    row = text(b, 2)
    assert row[3:27].startswith("macbook") and not row[27:].strip() and "win-laptop" not in row    # no room: no label


def test_strip_with_one_device_or_none():
    b = Buffer(80, 4)
    assert draw_device_strip(b, 3, 1, 74, parts_of([5])) == 2 and text(b, 1)[3:77] == "▄" * 74   # one segment, the whole bar
    b = Buffer(80, 4)
    assert draw_device_strip(b, 3, 1, 74, []) == 0 and draw_device_strip(b, 3, 1, 74, parts_of([0, 0, 0])) == 0
    assert draw_device_strip(b, 3, 1, 4, parts_of([1, 1, 1])) == 0 and not dump(b).strip() and not b.claimed(3, 1)
    b = Buffer(80, 4)                                                    # a device with nothing counted has no segment
    draw_device_strip(b, 3, 1, 74, parts_of([61, 0, 11]))
    assert len(text(b, 1)[3:77].split(" ")) == 2 and "win-desk" not in text(b, 2)


# ── the calendar floods in ──

def year(n: int = 385) -> list[tuple[date, float]]:
    end = date(2026, 12, 9)
    return [(end - timedelta(days=n - 1 - i), float((i * 37) % 11) * 1e6) for i in range(n)]


def squares(buf: Buffer, x: int, w: int) -> dict[int, set[str]]:
    """The colours of the squares, by column of the grid."""
    out: dict[int, set[str]] = {}
    for y in range(2, 9):
        for cx in range(x + 18, x + w):
            cell = buf.get(cx, y)
            if cell.ch.strip():
                out.setdefault((cx - x - 18) // 2, set()).add(cell.fg)
    return out


def test_calendar_floods_in_week_by_week():
    days = year()
    rest = Buffer(132, 10)
    draw_calendar(rest, 2, 0, 128, days, None, "octant", None)
    still = Buffer(132, 10)
    draw_calendar(still, 2, 0, 128, days, None, "octant", None, motion=Motion(replace(UiState(), entered_at=1.0), None))
    assert all_cells(still) == all_cells(rest)

    b = Buffer(132, 10)                                                  # p = 0: the squares are there, not yet seen
    m = moving(0)
    draw_calendar(b, 2, 0, 128, days, None, "octant", None, motion=m)
    assert m.busy and not text(b, 0).strip()                             # the rule has not started
    cols = squares(b, 2, 128)
    assert len(cols) == 55 and all(c == {C["bg0"]} for c in cols.values())
    assert [text(b, y)[20:] for y in range(2, 9)] == [text(rest, y)[20:] for y in range(2, 9)]     # nothing moves
    assert all(b.claimed(x, y) == rest.claimed(x, y) for y in range(10) for x in range(132))

    b = Buffer(132, 10)                                                  # part way: the first weeks lead
    draw_calendar(b, 2, 0, 128, days, None, "octant", None, motion=moving(520))
    cols, done = squares(b, 2, 128), squares(rest, 2, 128)
    assert cols[0] == done[0] and cols[54] == {C["bg2"]} and cols[30] not in (done[30], {C["bg2"]})
    late = [i for i in range(55) if cols[i] != done[i]]
    assert late == list(range(late[0], 55))                              # a front: every week before it is in

    b = Buffer(132, 10)
    m = moving(220 + 54 * 7 + 260)                                       # the last week is in
    draw_calendar(b, 2, 0, 128, days, None, "octant", None, motion=m)
    assert squares(b, 2, 128) == done and not m.busy and all_cells(b) == all_cells(rest)


def test_calendar_day_line_gains_the_device_split():
    days = year()
    day = date(2026, 11, 20)
    value = dict(days)[day]
    split = [("mac-mini", value * 0.61), ("win-desk", value * 0.29), ("laptop", value * 0.10)]
    b = Buffer(132, 10)
    draw_calendar(b, 2, 0, 128, days, None, "octant", day, split=split)
    assert text(b, 0).rstrip().endswith("Fri 20 Nov 2026   8.0M   mac-mini 61% · win-desk 29% · laptop 10% ──")
    assert inks(b, 0, "mac-mini") == {"fg2"} and inks(b, 0, "61%") == {"fg1"} and inks(b, 0, "8.0M") == {"fg0"}
    plain = Buffer(132, 10)
    draw_calendar(plain, 2, 0, 128, days, None, "octant", day)
    assert text(plain, 0).rstrip().endswith("Fri 20 Nov 2026   8.0M ──")
    for none in (None, [], split[:1], [("mac-mini", 0), ("win-desk", 0)]):                   # nothing to split
        b = Buffer(132, 10)
        draw_calendar(b, 2, 0, 128, days, None, "octant", day, split=none)
        assert text(b, 0) == text(plain, 0), none
    b = Buffer(132, 10)                                                  # no room for it: the day and its amount stay
    draw_calendar(b, 2, 0, 60, days, None, "octant", day, split=split)
    assert "8.0M ──" in text(b, 0) and "win-desk" not in text(b, 0)
    b = Buffer(132, 10)                                                  # no day selected: the key of the steps
    draw_calendar(b, 2, 0, 128, days, None, "octant", None, split=split)
    assert "less" in text(b, 0) and "mac-mini" not in text(b, 0)


# ── the model rows rise ──

def chart_rows(n: int = 3) -> tuple[list[dict], list[float]]:
    bins = [NOW - (29 - i) * 86400 for i in range(30)]
    rows = [{"model": f"claude-model-{k}", "harness": "claude", "tokens": (k + 2) * 1e8, "value": (k + 2) * 1e8,
             "peak": 9e6, "share": 0.2, "series": [float(((i + k) * 7) % 9 + 1) * 1e6 for i in range(30)]} for k in range(n)]
    return rows, bins


def bars(buf: Buffer, y: int, x0: int = 20, x1: int = 120) -> int:
    """How much of a chart is up: the eighths of its lower row."""
    return sum(" ▁▂▃▄▅▆▇█".index(buf.get(x, y).ch) for x in range(x0, x1) if buf.get(x, y).ch in "▁▂▃▄▅▆▇█")


def test_model_rows_rise_from_their_baseline_one_after_the_other():
    rows, bins = chart_rows()
    rest = Buffer(132, 12)
    used = draw_model_charts(rest, 2, 0, 128, rows, bins, 3, True, now=NOW)
    still = Buffer(132, 12)
    draw_model_charts(still, 2, 0, 128, rows, bins, 3, True, now=NOW, motion=Motion(replace(UiState(), entered_at=1.0), None))
    assert all_cells(still) == all_cells(rest)

    b, m = Buffer(132, 12), moving(0, Roller())
    assert draw_model_charts(b, 2, 0, 128, rows, bins, 3, True, now=NOW, motion=m) == used and m.busy
    for k in range(3):                                                   # p = 0: the baseline alone, and no figures yet
        ry = 2 + k * 3
        assert set(text(b, ry + 1, 20, 120)) == {"▁"} and not text(b, ry, 20, 120).strip()
        assert text(b, ry)[2:16] == text(rest, ry)[2:16] and b.get(5, ry).fg == C["bg0"]     # the name: in place, not seen
        assert text(b, ry).rstrip().endswith(" 0")
    assert all(b.claimed(x, y) == rest.claimed(x, y) for y in range(12) for x in range(132))

    roller, seen = Roller(), []
    for ms in range(0, 1000, 50):
        b = Buffer(132, 12)
        draw_model_charts(b, 2, 0, 128, rows, bins, 3, True, now=NOW, motion=moving(ms, roller))
        seen.append([bars(b, 3 + k * 3) + 8 * bars(b, 2 + k * 3) for k in range(3)])
    final = [bars(rest, 3 + k * 3) + 8 * bars(rest, 2 + k * 3) for k in range(3)]
    for k in range(3):
        heights = [frame[k] for frame in seen]
        assert heights == sorted(heights) and heights[-1] == final[k] and max(heights) <= final[k]    # up, and never over
    mid = seen[8]                                                        # 400 ms: the first row leads the third
    assert mid[0] / final[0] > mid[1] / final[1] > mid[2] / final[2] > 0
    b, m = Buffer(132, 12), moving(300 + 2 * 70 + 440, roller)
    draw_model_charts(b, 2, 0, 128, rows, bins, 3, True, now=NOW, motion=m)
    assert all_cells(b) == all_cells(rest) and not m.busy


def test_a_rising_row_leads_with_its_left_end():
    rows, bins = chart_rows(1)
    rows[0]["series"] = [5e6] * 30                                       # a flat chart: every column the same height
    b = Buffer(132, 6)
    draw_model_charts(b, 2, 0, 128, rows, bins, 1, True, now=NOW, motion=moving(300 + 180, Roller()))
    levels = [" ▁▂▃▄▅▆▇█".index(b.get(x, 3).ch) + (8 if b.get(x, 2).ch.strip() else 0) for x in range(20, 120)]
    assert levels == sorted(levels, reverse=True) and levels[0] > levels[-1] >= 1


# ── the filter bar ──

DEV3 = [("", "mac-mini"), ("win-desk", "win-desk"), ("laptop", "laptop")]


def filter_bar(w=180, device="all", devices=DEV3, selected="all", chips=(), view="daily"):
    b = Buffer(w, 3)
    draw_filter_bar(b, w, FIVE, selected, "30d", view, list(chips), "tokens", devices=devices, device=device)
    return b


def test_filter_bar_lists_the_devices_first():
    b = filter_bar()
    row = text(b, 1)
    assert row.startswith("  all devices   █ mac-mini   █ win-desk   █ laptop   │   all harnesses   █ claude   █ opencode")
    assert row.rstrip().endswith("metric tokens    range 30d    daily hourly")
    assert inks(b, 1, "all devices") == {"accent"} and all(c.bold for c in cells_of(b, 1, "all devices"))
    assert inks(b, 1, "all harnesses") == {"accent"} and inks(b, 1, "mac-mini") == {"fg2"} and inks(b, 1, "│") == {"rule"}
    assert [b.get(find(b, 1, "█ " + name), 1).fg for _, name in DEV3] == TONES                  # a tone each, no hue
    assert b.get(find(b, 1, "█ claude"), 1).fg == HARNESS["claude"]
    for word, action in (("all devices", "device:all"), ("█ mac-mini", "device:"), ("win-desk", "device:win-desk"),
                         ("laptop", "device:laptop"), ("all harnesses", "harness:all"), ("opencode", "harness:opencode")):
        assert b.hit_at(find(b, 1, word), 1) == action, word
    assert b.hit_at(find(b, 1, "│"), 1) is None and all(b.claimed(x, 1) for x in range(180))


def test_filter_bar_marks_the_device_in_scope_and_needs_no_chip_for_it():
    b = filter_bar(device="win-desk", chips=[("device", "win-desk"), ("model", "opus-5-5")])
    assert inks(b, 1, "win-desk") == {"accent"} and all(c.bold for c in cells_of(b, 1, "win-desk"))
    assert inks(b, 1, "all devices") == {"fg2"} and inks(b, 1, "mac-mini") == {"fg2"}
    assert "device: win-desk" not in text(b, 1) and "model: opus-5-5 ×" in text(b, 1)          # the other chips stay
    assert [b.get(find(b, 1, "█ " + name), 1).fg for _, name in DEV3] == TONES                  # the swatches keep their tones
    b = filter_bar(device="", selected="codex")
    assert inks(b, 1, "mac-mini") == {"accent"} and inks(b, 1, "codex") == {"accent"} and inks(b, 1, "all harnesses") == {"fg2"}


def test_filter_bar_with_one_device_or_none_given_is_as_it_was():
    plain = Buffer(180, 3)
    draw_filter_bar(plain, 180, FIVE, "all", "30d", "daily", [], "tokens")
    for devices in (None, [], DEV3[:1]):
        b = filter_bar(devices=devices)
        assert all_cells(b) == all_cells(plain) and b._hits == plain._hits, devices
    assert "devices" not in text(plain, 1) and text(plain, 1).startswith("  all   █ claude")
    chip = Buffer(180, 3)                                                # and the scope is a chip, as it was
    draw_filter_bar(chip, 180, FIVE, "all", "30d", "daily", [("device", "macbook")], "tokens", devices=DEV3[:1], device="")
    assert "device: macbook ×" in text(chip, 1)


@pytest.mark.parametrize("device", ["all", "win-desk"])
def test_filter_bar_fits_every_width_with_devices(device):
    seen = set()
    for w in range(24, 200):
        b = filter_bar(w, device=device, chips=[("device", "win-desk")] if device != "all" else [])
        row = text(b, 1)
        assert len(row) == w and (w < 40 or row.rstrip().endswith(("hourly", "daily"))), (w, row)
        named = sum(name in row for _, name in DEV3)
        mode = "all" if named == 3 else "scope" if "all devices" in row else "none"
        seen.add(mode)
        if mode == "none":                                               # no room for the devices: the scope is a chip again
            said = "device: " in row or "filter" in row
            assert not said if device == "all" else said or w < 59, (w, row)
        else:
            assert "device:" not in row and row.count("│") == 1, (w, row)
            assert (b.get(find(b, 1, device), 1).fg == C["accent"]) if device != "all" else True
        if w >= 150:
            assert mode == "all" and "all harnesses" in row, (w, row)
    assert seen == {"all", "scope", "none"} if device != "all" else seen >= {"all", "none"}


# ── the key bar ──

def key_bar(w=180, tab=DASHBOARD, rate=318_000.0, **kw) -> str:
    b = Buffer(w, 2)
    draw_key_bar(b, w, 1, tab, rate, **kw)
    return text(b, 1)


def test_key_bar_lists_v_and_r_and_says_how_motion_is_set():
    row = key_bar(devices=True, motion="full")
    assert row.rstrip() == ("  1-6 tabs   v device   h harness   t range   m metric   d daily/hourly   ← → ↑ ↓ inspect a day"
                            "   enter details   r replay   ? help   q quit" + " " * 9 + "318K tokens/min   motion full")
    assert len(row.rstrip()) == 178
    assert key_bar(devices=True, motion="still").rstrip().endswith("318K tokens/min   motion still")
    assert key_bar(devices=True, motion="full", rate=None).rstrip().endswith("nothing running   motion full")
    b = Buffer(180, 2)
    draw_key_bar(b, 180, 1, DASHBOARD, 318_000.0, devices=True, motion="still")
    assert inks(b, 1, "motion") == {"fg2"} and inks(b, 1, "still") == {"fg1"} and inks(b, 1, "replay") == {"fg2"}
    assert b.get(find(b, 1, "v device"), 1).fg == b.get(find(b, 1, "h harness"), 1).fg         # a key like the others
    plain = key_bar()                                                    # one device, and no word on motion: r6's bar
    assert "v device" not in plain and "r replay" not in plain and "motion" not in plain
    assert plain.rstrip().endswith("318K tokens/min")
    assert ("v", "device") in key_items(DASHBOARD, devices=True) and ("v", "device") not in key_items(DASHBOARD)
    for tab in range(len(TABS)):                                         # on every tab, once, after the tabs
        items = key_items(tab, devices=True, replay=True)
        assert items[1] == ("v", "device") and items.count(("v", "device")) == 1 and items[-3:] == [
            ("r", "replay"), ("?", "help"), ("q", "quit")]


def test_key_bar_gives_up_the_setting_then_replay_before_any_other_key():
    for tab in range(len(TABS)):
        gone = []
        for w in range(200, 20, -1):
            row = key_bar(w, tab=tab, devices=True, motion="full")
            assert len(row) == w and (w < 30 or "? help" in row), (w, row)
            gone.append(("motion full" in row, "r replay" in row, "h harness" in row))
        assert gone[0] == (True, True, True) and gone[-1][:2] == (False, False)
        firsts = [next(i for i, g in enumerate(gone) if not g[k]) for k in range(3)]
        assert firsts[0] <= firsts[1] <= firsts[2], (tab, firsts)       # the setting, then replay, then the others
        assert all(not g[0] for g in gone[firsts[0]:]) and all(not g[1] for g in gone[firsts[1]:])


# ── live, by device ──

def test_live_sessions_stand_under_the_device_they_run_on():
    live = [session(title="Refactor billing"), session("d1", "win-desk", title="Queue module", harness="codex", account="codex:plus"),
            session(title="Tidy imports", account="claude:alex")]
    b = Buffer(46, 24)
    used = draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, accounts={"claude:work": "work", "claude:alex": "personal"})
    rows = [text(b, y, 2, 44).rstrip() for y in range(used)]
    assert rows == [
        "── live " + "─" * 21 + " 3 running ──",
        "",
        "mac-mini · this machine" + " " * 10 + "2 running",
        " █ atlas-api" + " " * 17 + "work · claude",
        "   Refactor billing",
        "   └ opus-5-5 1.2M tokens · 30s ago",
        "",
        " █ atlas-api" + " " * 13 + "personal · claude",
        "   Tidy imports",
        "   └ opus-5-5 1.2M tokens · 30s ago",
        "",
        "win-desk · pulled 29s ago" + " " * 8 + "1 running",
        " █ atlas-api" + " " * 25 + "codex",
        "   Queue module",
        "   └ opus-5-5 1.2M tokens · 30s ago",
    ]
    assert used == 15 and [y for y in range(24) if b.claimed(2, y)] == list(range(15))
    assert inks(b, 2, "mac-mini") == {"fg0"} and all(c.bold for c in cells_of(b, 2, "mac-mini"))
    assert inks(b, 2, "· this machine") == {"fg2"} and inks(b, 2, "2 running") == {"fg2"}
    assert b.get(3, 3).fg == HARNESS["claude"] and b.get(3, 12).fg == HARNESS["codex"]         # hue on the swatch only
    assert inks(b, 3, "work · claude") == {"fg2"} and "laptop" not in dump(b)                  # no line for a device at rest
    assert "win-desk" not in text(b, 12)                                                       # its line says the device


def test_live_groups_say_what_a_pull_brought_and_fit_their_rows():
    live = [session(title=f"s{i}", uid=f"u{i}") for i in range(3)] + [session("d1", "win-desk", title="peer", uid="p")]
    b = Buffer(46, 30)
    draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, chips={"d1": "+340K"})
    y = row_of(b, "win-desk")
    assert text(b, y, 2, 44).rstrip().endswith("+340K") and inks(b, y, "+340K") == {"fg0"} and all(
        c.bold for c in cells_of(b, y, "+340K"))
    assert "3 running" in text(b, row_of(b, "mac-mini")) and "3 of 4 running" in text(b, 0)    # three sessions are listed
    assert "peer" not in dump(b) and text(b, y + 1).strip() == ""                               # its line stays, alone
    for rows in range(1, 22):
        b = Buffer(46, 30)
        used = draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, max_rows=rows)
        assert used <= rows and [yy for yy in range(30) if b.claimed(2, yy)] == list(range(used)), rows
        shown = sum(text(b, yy, 2).lstrip().startswith("└") for yy in range(30))
        assert f"{shown} of 4 running" in text(b, 0) or (shown in (0, 4) and "4 running" in text(b, 0)), rows
        assert not text(b, used - 1).strip() == "" or used == 0, rows                          # it never ends on an empty row
    b = Buffer(46, 30)
    assert draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, max_rows=30) == 19 and "peer" in dump(b)


def test_live_with_one_device_is_the_flat_list():
    live = [session(title="Refactor billing"), session(title="Tidy imports", account="claude:alex")]
    flat, one = Buffer(46, 12), Buffer(46, 12)
    draw_live(flat, 2, 0, 42, live, now=NOW)
    draw_live(one, 2, 0, 42, live, now=NOW, devices=DEVICES[:1], chips={})
    assert all_cells(one) == all_cells(flat) and "this machine" not in dump(one) and text(one, 2)[2] == "█"
    named = Buffer(46, 12)                                               # an account's name, where the harness has several
    draw_live(named, 2, 0, 42, live, now=NOW, accounts={"claude:work": "work", "claude:alex": "personal"})
    assert text(named, 2, 2, 44).rstrip().endswith("work · claude") and text(named, 6, 2, 44).rstrip().endswith("personal · claude")
    quiet = Buffer(46, 8)                                                # nothing running on the device in scope
    draw_live(quiet, 2, 0, 42, [], now=NOW, devices=DEVICES, device="win-desk", last="Refactor billing")
    assert text(quiet, 2, 2).rstrip() == "nothing running on win-desk" and "quiet" in text(quiet, 0)


def test_live_groups_fade_in_one_after_the_other():
    live = [session(title="a", uid="a"), session("d1", "win-desk", title="b", uid="b")]
    rest = Buffer(46, 14)
    draw_live(rest, 2, 0, 42, live, now=NOW, devices=DEVICES)
    b, m = Buffer(46, 14), moving(200)
    draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, motion=m)
    assert m.busy and glyphs(b)[1:] == glyphs(rest)[1:]                  # the text stands where it will
    assert {b.get(x, y).fg for y in range(2, 12) for x in range(2, 44) if b.get(x, y).ch != " "} == {C["bg0"]}   # p = 0
    b = Buffer(46, 14)
    draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, motion=moving(200 + 160))
    first, second = b.get(2, 2).fg, b.get(2, 7).fg                       # the two devices' names
    assert first not in (C["bg0"], C["fg0"]) and second not in (C["bg0"], C["fg0"])
    assert mix(C["bg0"], C["fg0"], 0.5) < first or first != second       # the second group started 110 ms later
    b, m = Buffer(46, 14), moving(200 + 110 + 320)
    draw_live(b, 2, 0, 42, live, now=NOW, devices=DEVICES, motion=m)
    assert all_cells(b)[46:] == all_cells(rest)[46:]
    still = Buffer(46, 14)
    draw_live(still, 2, 0, 42, live, now=NOW, devices=DEVICES, motion=Motion(replace(UiState(), entered_at=1.0), None))
    assert all_cells(still) == all_cells(rest)


# ── quotas: account-wide, two tones ──

def quota_text(quotas, w=42, rows=24, **kw) -> tuple[Buffer, list[str], int]:
    b = Buffer(w + 4, rows)
    used = draw_quotas(b, 2, 0, w, quotas, now=NOW, **kw)
    return b, [text(b, y, 2, 2 + w).rstrip() for y in range(used)], used


def test_quotas_by_device_group_this_machine_first_and_say_account_wide():
    b, rows, used = quota_text(QUOTAS, here="mac-mini")
    assert rows == [
        "── quotas " + "─" * 16 + " account-wide ──",
        "",
        "88%  personal · weekly" + " " * 8 + "resets in 2h",
        "▄ ≈52 from mac-mini   ▄ 36 elsewhere",
        "",
        "on mac-mini · this machine",
        "█ personal 5h  " + "▄" * 7 + "▖" + "▄" * 14 + "  34%",
        "           wk  " + "▄" * 19 + "▖▄▄" + "  88%",
        "█ work     5h  " + "▄▄▖" + "▄" * 19 + "  12%",
        "",
        "only on other devices",
        "█ api      day " + "▄" * 13 + "▖" + "▄" * 8 + "  61%",
    ]
    assert used == 12 and [y for y in range(24) if b.claimed(2, y)] == list(range(12))
    assert inks(b, 0, "account-wide") == {"fg2"} and inks(b, 5, "on mac-mini") == {"fg1"}
    assert inks(b, 5, "· this machine") == {"fg2"} and inks(b, 10, "only on other devices") == {"fg2"}
    assert b.get(2, 6).fg == HARNESS["claude"] and b.get(2, 11).fg == HARNESS["codex"]         # the account's swatch
    assert inks(b, 6, "personal") == {"fg1"} and inks(b, 2, "88%") == {"fg0"}


def test_quota_bars_are_two_tones_this_machine_then_elsewhere():
    b, rows, _ = quota_text(QUOTAS, here="mac-mini")
    bar = lambda y: [b.get(x, y).fg for x in range(17, 39)]              # 22 cells
    lit, dim, plain = quota_tones(88)
    assert (lit, dim) == (C["warn"], mix(C["warn"], C["bg2"], 0.62)) and plain not in (lit, dim)
    weekly = bar(7)                                                      # 88% of 22: 19 cells and a half; 59% of it from here
    assert weekly == [lit] * 11 + [dim] * 9 + [C["bg2"]] * 2
    lit, dim, _ = quota_tones(34)
    assert lit == C["fg1"] and bar(6) == [lit] * 4 + [dim] * 4 + [C["bg2"]] * 14      # 34%: 7.5 cells, half from here
    assert bar(8)[:3] == [C["fg1"]] * 3 and set(bar(8)[3:]) == {C["bg2"]}              # all of it from here: one tone, lit
    api = bar(11)                                                        # none of it from here: all the other tone
    assert set(api[:13]) == {quota_tones(61)[1]} and api[14] == C["bg2"]
    assert quota_tones(95)[0] == C["over"] and quota_tones(75)[0] == C["warn"] and quota_tones(74)[0] == C["fg1"]
    legend = [b.get(2, 3).fg, b.get(find(b, 3, "▄ 36") , 3).fg]
    assert legend == list(quota_tones(88)[:2])                           # the two tones, named once, in the headline's colours


def test_quota_headline_is_an_estimate_and_never_claims_all_of_it():
    _, rows, _ = quota_text(QUOTAS, here="mac-mini")
    assert rows[3] == "▄ ≈52 from mac-mini   ▄ 36 elsewhere" and 52 + 36 == 88
    for frac, want in ((1.0, "▄ ≈88 from mac-mini  ▄ none seen elsewhere"), (0.999, "▄ ≈88 from mac-mini  ▄ none seen elsewhere"),
                       (0.0, "▄ ≈0 from mac-mini   ▄ 88 elsewhere"), (0.5, "▄ ≈44 from mac-mini   ▄ 44 elsewhere")):
        _, rows, _ = quota_text([quota("personal", "weekly", 88, frac)], here="mac-mini")
        assert rows[3] == want, frac
        assert "100%" not in "\n".join(rows) and " 0 elsewhere" not in rows[3] and "…" not in rows[3]
    _, rows, _ = quota_text([quota("personal", "weekly", 88, 1.0)], here="a-long-device-name")
    assert rows[3] == "▄ ≈88 from a-long-devi…  ▄ none elsewhere"                               # shorter words, not cut ones
    _, rows, _ = quota_text([quota("personal", "weekly", 88, 1.0)], w=60, here="mac-mini")
    assert rows[3] == "▄ ≈88 from mac-mini   ▄ none seen elsewhere"
    _, rows, _ = quota_text([quota("personal", "weekly", 88, None), quota("work", "5h", 20, 0.5)], here="mac-mini")
    assert rows[3] == "▄ from mac-mini   ▄ elsewhere"                    # the fullest has no split: the tones, no numbers
    _, rows, _ = quota_text([quota("personal", "weekly", 88, None)], here="mac-mini")
    assert rows[3] == "" and rows[4] == "on mac-mini · this machine" and "≈" not in "\n".join(rows)


def test_a_quota_whose_split_is_not_known_is_one_tone_that_is_neither():
    b, rows, _ = quota_text([quota("personal", "weekly", 88, None)], here="mac-mini")
    y = next(i for i, row in enumerate(rows) if row.startswith("█ personal"))
    x = find(b, y, "▄")
    fill = [b.get(i, y).fg for i in range(x, 2 + 42 - 5)]
    lit, dim, plain = quota_tones(88)
    assert set(fill[:20]) == {plain} and fill[-1] == C["bg2"] and plain == mix(C["warn"], C["bg2"], 0.35)


def test_every_quota_bar_follows_one_rule_of_tones():
    """The rule the accounts tab follows too (views/tabs.py draws its bars with these)."""
    from agentmon.tui import side
    from agentmon.tui.views import tabs
    assert tabs._half_bar2 is side._half_bar2 and tabs.ACCOUNT_WIDE is ACCOUNT_WIDE and (ELSEWHERE, ACCOUNT_WIDE) == (0.62, 0.35)
    assert tabs._quota_tones(88) == quota_tones(88)[:2] and tabs._quota_tones(11) == quota_tones(11)[:2]
    lit, dim, plain = quota_tones(11)
    assert plain not in (lit, dim) and len({lit, dim, plain, C["bg2"]}) == 4

    def bar(here, **kw):                                                 # 11% of 22 cells: two cells and a half-cell tip
        b, rows, _ = quota_text([quota("personal", "weekly", 11, here)], here="mac-mini", **kw)
        y = next(i for i, row in enumerate(rows) if row.startswith("█ personal"))
        assert text(b, y, 17, 21) == "▄▄▖▄"
        return [b.get(x, y).fg for x in range(17, 21)], rows

    assert bar(1.0)[0] == [lit, lit, lit, C["bg2"]]                      # all of it the device's: lit, its tip too
    assert bar(0.0)[0] == [dim, dim, dim, C["bg2"]]                      # none of it: all elsewhere, its tip too
    assert bar(0.5)[0] == [lit, dim, dim, C["bg2"]]
    tones, rows = bar(None)                                              # not known: the one tone that is neither,
    assert tones == [plain, plain, plain, C["bg2"]] and "from" not in "\n".join(rows)          # and nothing claimed
    for frac in (0.0, 0.3, 1.0, None):                                   # and so at every step of the way up
        for ms in range(0, 1000, 60):
            b = Buffer(46, 12)
            draw_quotas(b, 2, 0, 42, [quota("personal", "weekly", 88, frac)], now=NOW, here="mac-mini", motion=moving(ms, Roller()))
            y = next(yy for yy in range(12) if text(b, yy, 2).startswith("█ personal"))
            fill = [b.get(x, y).fg for x in range(17, 39) if b.get(x, y).fg != C["bg2"]]
            w, e, n = quota_tones(88)
            assert set(fill) <= ({n} if frac is None else {e} if frac == 0.0 else {w} if frac == 1.0 else {w, e}), (frac, ms)


def test_a_bar_with_no_split_among_bars_that_have_one_is_named_in_the_rule():
    mixed = [quota("personal", "weekly", 11, 1.0), quota("work", "5h window", 40, None)]
    b, rows, _ = quota_text(mixed, here="mac-mini")
    assert rows[0] == "── quotas " + "─" * 14 + " ▄ account-wide ──"      # what the one tone is: said where it is drawn
    x = find(b, 0, "▄ account-wide")
    assert b.get(x, 0).fg == quota_tones(0)[2] and inks(b, 0, "account-wide") == {"fg2"}
    y = next(i for i, row in enumerate(rows) if row.startswith("█ work"))
    assert {b.get(xx, y).fg for xx in range(17, 39)} == {quota_tones(40)[2], C["bg2"]}          # never the lit tone
    b, rows, _ = quota_text([quota("work", "5h window", 40, None)], here="mac-mini")            # no split at all: the same
    assert rows[0].endswith(" ▄ account-wide ──") and "from" not in "\n".join(rows)
    b, rows, _ = quota_text(QUOTAS, here="mac-mini")                     # every bar split: the words alone
    assert rows[0].endswith("─ account-wide ──") and "▄" not in rows[0]
    b, rows, _ = quota_text([{k: v for k, v in q.items() if k != "colour"} for q in mixed])
    assert rows[0] == "── quotas " + "─" * 32                             # one device: one tone, and no name for a tone
    assert "from" not in "\n".join(rows) and "this machine" not in "\n".join(rows)
    y = next(i for i, row in enumerate(rows) if row.startswith("work"))
    assert {b.get(xx, y).fg for xx in range(2, 44) if b.get(xx, y).ch in "▄▖"} == {C["fg2"], C["bg2"]}


def test_the_quota_bars_light_the_share_of_the_device_in_scope(vm):
    st = UiState(device="win-desk")
    scoped = vm_with(st)
    assert any(isinstance(q.get("by_device"), dict) and q["by_device"] for q in scoped.quotas)
    for row, q in zip(quota_rows(scoped, "win-desk"), scoped.quotas):   # another device: its share of the window
        known = isinstance(q["by_device"], dict) and isinstance(q["here_frac"], (int, float))
        assert row["here_frac"] == (q["by_device"].get("win-desk", 0.0) if known else None)
    assert [r["here_frac"] for r in quota_rows(scoped)] == [q["here_frac"] for q in scoped.quotas]    # this machine: as it was
    b = screen(scoped, st)
    top = row_of(b, "── quotas", 136)
    hot = max(scoped.quotas, key=lambda q: q["used_pct"])
    mine = min(88, int(88 * hot["by_device"].get("win-desk", 0.0) + 0.5))
    assert text(b, top + 3, 136, 178).rstrip() == f"▄ ≈{mine} from win-desk   ▄ {88 - mine} elsewhere"
    assert text(b, top + 5, 136, 178).rstrip() == "on win-desk"          # not this machine, and it does not say so
    assert "macbook" not in "\n".join(text(b, y, 136, 178) for y in range(top, top + 12))
    here = screen(vm_with(UiState(device="")), UiState(device=""))       # this machine in scope: as with no scope
    assert text(here, top + 5, 136, 178).rstrip() == "on macbook · this machine"
    assert [text(here, y, 136, 178) for y in range(top, top + 12)] == [text(screen(vm), y, 136, 178) for y in range(top, top + 12)]

    old = copy.copy(scoped)                                              # no shares by device to read: nothing is claimed
    old.quotas = [{k: v for k, v in q.items() if k != "by_device"} for q in scoped.quotas]
    assert {r["here_frac"] for r in quota_rows(old, "win-desk")} == {None}
    b = screen(old, st)
    section = [text(b, y, 136, 178).rstrip() for y in range(top, top + 12)]
    assert section[0].endswith(" ▄ account-wide ──") and "from" not in "\n".join(section) and "on win-desk" in section
    away = copy.copy(scoped)                                             # an account the device in scope has no usage of
    away.matrix = [m for m in scoped.matrix if not (m.account == "codex:plus" and m.device_id == "win-desk")]
    rows = {r["account"]: r for r in quota_rows(away, "win-desk")}
    assert rows["codex plus"]["on"] is False and rows["alex@"]["on"] is True and {r["on"] for r in quota_rows(away)} == {True}


def test_quotas_with_one_device_are_one_tone_and_name_no_tone():
    """``account-wide`` is the name of the neutral tone a bar has when its split is not known, among bars
    that are split. With one device no bar is split, so the rule does not say it."""
    plain = [{k: v for k, v in q.items() if k in ("account", "window", "used_pct", "resets_at", "here_frac")} for q in QUOTAS]
    b, rows, used = quota_text(plain)
    assert rows[0] == "── quotas " + "─" * 32 and "account-wide" not in "\n".join(rows)
    assert rows[2] == "88%  personal · weekly  resets in 2h" and rows[3] == ""
    assert rows[4].startswith("personal    wk ") or rows[4].startswith("personal    5h ")
    text_ = "\n".join(rows)
    assert "≈" not in text_ and "from " not in text_ and "elsewhere" not in text_ and "this machine" not in text_
    assert "only on other devices" not in text_ and "█" not in text_
    tones = {b.get(x, y).fg for y in range(4, used) for x in range(2, 44) if b.get(x, y).ch in "▄▖"}
    assert tones == {C["fg2"], C["warn"], C["bg2"]}                      # r6's one tone per bar: 12, 34, 61 and 88%
    assert all(b.get(x, y).fg == quota_color(q["used_pct"]) for y, q in ((4, plain[0]), (5, plain[1]))
               for x in range(2, 44) if b.get(x, y).ch == "▄" and b.get(x, y).fg != C["bg2"])


def test_an_account_used_on_no_device_in_the_range_is_listed_under_none():
    """Not under ``on mac-mini``: it was not used there. Not under ``only on other devices``: no linked
    device used it either. It has a group of its own, the last."""
    idle = quota("idle", "weekly", 40, 0.0, on=None, colour=HARNESS["gemini"])
    b, rows, used = quota_text([*QUOTAS, idle], here="mac-mini")
    assert rows[5:] == [
        "on mac-mini · this machine",
        "█ personal 5h  " + "▄" * 7 + "▖" + "▄" * 14 + "  34%",
        "           wk  " + "▄" * 19 + "▖▄▄" + "  88%",
        "█ work     5h  " + "▄▄▖" + "▄" * 19 + "  12%",
        "",
        "only on other devices",
        "█ api      day " + "▄" * 13 + "▖" + "▄" * 8 + "  61%",
        "",
        "not used in this range",
        "█ idle     wk  " + "▄" * 9 + "▄" * 13 + "  40%",
    ]
    assert used == 15 and [y for y in range(24) if b.claimed(2, y)] == list(range(15))
    assert inks(b, 13, "not used in this range") == {"fg2"} and b.get(2, 14).fg == HARNESS["gemini"]
    assert {b.get(x, 14).fg for x in range(17, 26)} == {quota_tones(40)[1]}                    # none of it from here: all dim
    b, rows, used = quota_text([QUOTAS[2], idle], here="mac-mini")                             # two groups, no middle one
    assert rows[5:] == ["on mac-mini · this machine", "█ work 5h  " + "▄▄▄" + "▄" * 23 + "  12%", "",
                        "not used in this range", "█ idle wk  " + "▄" * 10 + "▖" + "▄" * 15 + "  40%"] and used == 10
    b, rows, used = quota_text([idle], here="mac-mini")                                        # that group alone
    assert rows[5:] == ["not used in this range", "█ idle wk  " + "▄" * 10 + "▖" + "▄" * 15 + "  40%"] and "on mac-mini" not in "\n".join(rows)
    b, rows, used = quota_text([*QUOTAS, idle], here="mac-mini", max_rows=14)                  # no room for the last group
    assert used == 14 and rows[10] == "only on other devices" and rows[12:] == ["", "and 1 more"]
    assert "not used in this range" not in "\n".join(rows)
    plain, rows, _ = quota_text([{k: v for k, v in q.items() if k != "on"} for q in [*QUOTAS, idle]])   # one device: no groups
    assert "not used in this range" not in "\n".join(rows)


def test_the_dashboard_lists_an_account_with_no_usage_in_the_range_under_no_device(vm):
    idle = unseen(vm, 0.0, {})                                           # nothing counted for work@acme, on any linked device
    rows = {r["account"]: r for r in quota_rows(idle)}
    assert rows["work@acme"]["on"] is None and rows["alex@"]["on"] is True and rows["codex plus"]["on"] is True
    b = screen(idle)
    side = [text(b, y, 136, 178).rstrip() for y in range(52)]
    y = side.index("not used in this range")
    assert side[y - 1] == "" and side[y + 1].startswith("█ work@acme") and side.index("on macbook · this machine") < y - 2
    assert "only on other devices" not in side
    assert not any(r.startswith("█ work@acme") for r in side[:y])        # and nowhere under a device
    away = copy.copy(idle)                                               # one account on another device only: three groups
    away.matrix = [m for m in idle.matrix if not (m.account == "codex:plus" and m.is_self)]
    rows = {r["account"]: r["on"] for r in quota_rows(away)}
    assert (rows["alex@"], rows["codex plus"], rows["work@acme"]) == (True, False, None)
    side = [text(screen(away), y, 136, 178).rstrip() for y in range(52)]
    order = [side.index(head) for head in ("on macbook · this machine", "only on other devices", "not used in this range")]
    assert order == sorted(order) and side[order[1] + 1].startswith("█ codex plus") and side[order[2] + 1].startswith("█ work@acme")
    st = UiState(device="win-desk")                                      # with a device in scope: under none of them still
    scoped = unseen(vm_with(st), 0.0, {})
    assert {r["account"]: r["on"] for r in quota_rows(scoped, "win-desk")}["work@acme"] is None
    side = [text(screen(scoped, st), y, 136, 178).rstrip() for y in range(52)]
    assert side[side.index("not used in this range") + 1].startswith("█ work@acme") and "on win-desk" in side


def test_quotas_grow_and_the_headline_counts_up():
    rest, rows, used = quota_text(QUOTAS, here="mac-mini")
    still = Buffer(46, 24)
    draw_quotas(still, 2, 0, 42, QUOTAS, now=NOW, here="mac-mini", motion=Motion(replace(UiState(), entered_at=1.0), None))
    assert all_cells(still) == all_cells(rest)

    roller = Roller()
    b, m = Buffer(46, 24), moving(0, roller)
    assert draw_quotas(b, 2, 0, 42, QUOTAS, now=NOW, here="mac-mini", motion=m) == used and m.busy
    assert text(b, 2, 2).startswith("0%  personal · weekly")            # the headline counts from nothing
    for y in (6, 7, 8, 11):
        assert {b.get(x, y).fg for x in range(17, 39)} == {C["bg2"]} and text(b, y, 2, 44).rstrip().endswith(" 0%")
    assert all(b.claimed(x, y) == rest.claimed(x, y) for y in range(24) for x in range(46))

    seen = []
    for ms in range(0, 1200, 40):
        b = Buffer(46, 24)
        draw_quotas(b, 2, 0, 42, QUOTAS, now=NOW, here="mac-mini", motion=moving(ms, roller))
        fills = [sum(b.get(x, y).fg != C["bg2"] for x in range(17, 39)) for y in (6, 7, 8, 11)]
        pcts = [int(text(b, y, 2, 44).rstrip().rsplit(" ", 1)[-1].rstrip("%")) for y in (6, 7, 8, 11)]
        seen.append((fills, pcts, int(text(b, 2, 2).split("%")[0])))
    for k, final in enumerate((34, 88, 12, 61)):
        assert [s[1][k] for s in seen] == sorted(s[1][k] for s in seen) and seen[-1][1][k] == final
        assert [s[0][k] for s in seen] == sorted(s[0][k] for s in seen)                         # a bar never shrinks
        assert max(s[1][k] for s in seen) <= final
    heads = [s[2] for s in seen]
    assert heads == sorted(heads) and heads[-1] == 88 and max(heads) <= 88
    mid = seen[14]                                                       # 560 ms: the rows start 45 ms apart, top first
    assert mid[1][0] / 34 >= mid[1][1] / 88 >= mid[1][3] / 61 > 0
    b, m = Buffer(46, 24), moving(420 + 3 * 45 + 400, roller)
    draw_quotas(b, 2, 0, 42, QUOTAS, now=NOW, here="mac-mini", motion=m)
    assert all_cells(b) == all_cells(rest)


def test_quotas_by_device_list_what_fits():
    many = QUOTAS + [quota(f"acct-{i}", "weekly", 10 + i, 0.5) for i in range(5)]
    _, rows, full = quota_text(many, here="mac-mini", rows=40)
    assert full == 17 and "and" not in rows[-1]
    for room in range(1, 18):
        b = Buffer(46, 40)
        used = draw_quotas(b, 2, 0, 42, many, now=NOW, here="mac-mini", max_rows=room)
        assert used <= room and [y for y in range(40) if b.claimed(2, y)] == list(range(used)), room
        listed = sum(text(b, y, 2).startswith("█ ") for y in range(40))
        if 0 < listed < 8:
            assert f"and {8 - listed} more" in dump(b), room
    b = Buffer(46, 40)
    draw_quotas(b, 2, 0, 42, many, now=NOW, here="a-device-with-a-long-name", max_rows=40)
    assert all(len(text(b, y).rstrip()) <= 44 for y in range(40)) and "on a-device-wi… · this machine" in dump(b)


# ── the devices: ring, rows, pulls ──

def panel(motion: Motion | None = None, **kw) -> Buffer:
    b = Buffer(46, 8)
    draw_device_panel(b, 2, 0, 42, DEVICES, False, "octant", **({} if motion is None else {"motion": motion}), **kw)
    return b


def test_device_panel_arrives_ring_rows_and_totals():
    rest = panel()
    assert [text(rest, y, 12, 44).rstrip() for y in range(2, 6)] == [
        "█ mac-mini this machine" + " " * 4 + "29.7B", "█ win-desk pulled 29s ago" + " " * 2 + "13.6B",
        "█ laptop   asleep · 2h ago" + " " * 2 + "5.4B", "tailnet · pulled every 30 s"]
    assert all_cells(panel(Motion(replace(UiState(), entered_at=1.0), None))) == all_cells(rest)      # still

    roller = Roller()
    b = panel(moving(0, roller))
    assert not lit(b, 2, 2, 8, 4) and all(b.claimed(x, y) for y in range(2, 6) for x in range(2, 10))  # no ring yet: its box
    assert [text(b, y, 12, 30) for y in range(2, 6)] == [text(rest, y, 12, 30) for y in range(2, 6)]
    assert {b.get(x, y).fg for y in range(2, 6) for x in range(12, 44) if b.get(x, y).ch != " "} == {C["bg0"]}
    assert text(b, 2, 12, 44).rstrip().endswith(" 0")

    ring, totals = [], []
    for ms in range(0, 1100, 40):
        m = moving(ms, roller)
        b = panel(m)
        ring.append(lit(b, 2, 2, 8, 4))
        totals.append(text(b, 2, 12, 44).rstrip().rsplit(" ", 1)[-1])
        assert text(b, 3, 12, 37) == text(rest, 3, 12, 37)               # nothing shifts while the totals count up
    assert not ring[12] and ring[13] and all(a <= b for a, b in zip(ring, ring[1:]))            # from 480 ms, clockwise
    assert ring[-1] == lit(rest, 2, 2, 8, 4) and totals[-1] == "29.7B" and totals[12] == "0"
    assert all_cells(panel(moving(480 + 480, roller))) == all_cells(rest)


def test_a_pull_under_way_sends_a_dash_along_the_rule_once():
    st = pull_began(replace(UiState(), entered_at=None), 50.0)
    assert st.pulling and st.pulling_at == 50.0

    def at(ms):
        m = Motion(st, 50.0 + ms / 1000)
        b = Buffer(46, 8)
        draw_device_panel(b, 2, 0, 42, DEVICES, False, "octant", pulling=st.pulling, motion=m)
        return b, m

    b, m = at(0)
    row = text(b, 0, 2, 44)
    assert row.startswith("── devices ─") and row.rstrip().endswith(" pulling win-desk ──") and m.busy    # whom it can reach
    assert inks(b, 0, "pulling win-desk") == {"fg0"} and all(c.bold for c in cells_of(b, 0, "pulling win-desk"))
    xs = []
    for ms in range(0, PULL_MS, 50):
        b, m = at(ms)
        row = text(b, 0)
        assert row.count("╺━━") == 1 and m.busy and inks(b, 0, "╺━━") == {"fg0"}
        assert "devices" in row and "pulling win-desk" in row            # it runs between the title and the words
        xs.append(row.index("╺━━"))
    assert xs == sorted(xs, reverse=True) and xs[0] > xs[-1] and xs[-1] >= 2 + 11 and xs[0] + 3 < text(b, 0).index("pulling")
    b, m = at(PULL_MS)
    assert "╺" not in text(b, 0) and "pulling win-desk" in text(b, 0) and not m.busy            # once: then the words alone
    b = Buffer(46, 8)                                                    # still: the words are simply there
    draw_device_panel(b, 2, 0, 42, DEVICES, False, "octant", pulling=True, motion=Motion(pull_began(UiState(), None), None))
    assert "╺" not in text(b, 0) and "pulling win-desk" in text(b, 0)
    assert "pulling" not in text(panel(), 0) and "3 linked · in sync" in text(panel(), 0)


def test_a_pull_that_landed_lights_the_devices_line_and_says_what_arrived():
    assert PULSE_MS == 900
    st = pulled(UiState(), "d1", 70.0)
    assert st.pulled_at == {"d1": 70.0}

    def at(ms, **kw):
        m = Motion(st, 70.0 + ms / 1000)
        b = Buffer(46, 8)
        b.ground = [C["bg0"]] * 8
        draw_device_panel(b, 2, 0, 42, DEVICES, False, "octant", fresh={"d1"}, chips={"d1": "+340K"}, motion=m, **kw)
        return b, m

    b, m = at(0)
    assert text(b, 3, 12, 44).rstrip() == "█ win-desk pulled now" + " " * 6 + "+340K" and m.busy
    assert {b.get(x, 3).bg for x in range(12, 44)} == {C["bg3"]}        # lit, the whole line
    assert {b.get(x, y).bg for y in (2, 4, 5) for x in range(12, 44)} == {C["bg0"]}            # and no other
    assert {b.get(x, y).bg for y in range(2, 6) for x in range(2, 12)} == {C["bg0"]}           # the ring is not lit
    assert inks(b, 3, "pulled now") == {"fg0"} and inks(b, 3, "+340K") == {"fg0"}
    glow = []
    for ms in range(0, PULSE_MS + 100, 60):
        b, m = at(ms)
        glow.append(b.get(20, 3).bg)
    assert glow[0] == C["bg3"] and glow[-1] == C["bg0"] and len(set(glow)) > 6                  # it decays, to nothing
    b, m = at(PULSE_MS)
    assert not m.busy and "+340K" in text(b, 3)                         # what arrived stays up a little longer
    b = Buffer(46, 8)                                                    # still: no light, the words alone
    draw_device_panel(b, 2, 0, 42, DEVICES, False, "octant", fresh={"d1"}, chips={"d1": "+340K"},
                      motion=Motion(pulled(UiState(), "d1", None), None))
    assert {b.get(x, 3).bg for x in range(12, 44)} == {C["bg0"]} and "pulled now" in text(b, 3) and "+340K" in text(b, 3)


def test_pull_chips_last_three_seconds_and_name_only_what_arrived(vm):
    vm = copy.copy(vm)
    vm.now = 1000.0
    vm.pull_log = [PullEvent("win-desk", 990.0, 5_000_000), PullEvent("win-desk", 998.5, 340_000),
                   PullEvent("win-laptop", 999.0, 0)]
    chips, fresh = pull_chips(vm)
    assert chips == {"win-desk": "+340K"} and fresh == {"win-desk", "win-laptop"}               # nothing new: no chip
    vm.now = 1001.6
    assert pull_chips(vm) == ({}, {"win-laptop"})
    b = screen(vm)
    y = row_of(b, "win-laptop", 136)
    assert "pulled now" in text(b, y, 136) and "pulled now" not in text(b, y - 1, 136)
    vm.now = 1010.0
    assert pull_chips(vm) == ({}, set())


# ── the dashboard, whole ──

def recorded(monkeypatch) -> list[tuple[str, Buffer, tuple[int, int, int, int]]]:
    """Every panel the dashboard draws, as ``(name, buffer, rectangle)``: where it was asked to draw and the rows it used."""
    seen: list = []

    def wrap(name, rect_of):
        real = getattr(dashboard_module, name)

        def draw(buf, *args, **kw):
            out = real(buf, *args, **kw)
            seen.append((name, buf, rect_of(out, *args, **kw)))
            return out
        monkeypatch.setattr(dashboard_module, name, draw)

    wrap("draw_live", lambda used, x, y, w, *a, **k: (x, y, w, used))
    wrap("draw_quotas", lambda used, x, y, w, *a, **k: (x, y, w, used))
    wrap("draw_device_panel", lambda used, x, y, w, *a, **k: (x, y, w, used))
    wrap("draw_device_strip", lambda used, x, y, w, *a, **k: (x - 1, y, w + 2, used))
    # a number that is partly estimated has its ≈ on the row above it: that row is the number's too
    wrap("draw_odometer", lambda used, x, y, tokens, font, *a, **k: (
        x - 1, y - bool(k.get("approx")), used[0] + 2, hero_size(hero_text(tokens), font)[1] + bool(k.get("approx"))))
    wrap("draw_ring", lambda used, x, y, w, h, *a, **k: (x, y, w, h))
    wrap("draw_legend", lambda used, x, y, w, items, *a, **k: (x, y, w, min(len(items), 5) * 2 - 1))
    wrap("draw_calendar", lambda used, x, y, w, *a, **k: (x, y, w, 9))
    wrap("draw_model_charts", lambda used, x, y, w, *a, **k: (x, y, w, used))
    return seen


@pytest.mark.parametrize("cols,rows", SIZES + [(100, 30), (240, 70), (180, 34)])
@pytest.mark.parametrize("linked", [True, False])
@pytest.mark.parametrize("day", [None, 9])
def test_no_panel_overlaps_another(vm, monkeypatch, cols, rows, linked, day):
    seen = recorded(monkeypatch)
    st = UiState(day=day and datetime.fromtimestamp(vm.now).date() - timedelta(days=day))       # a day inspected, or none
    buf = screen(vm if linked else alone(vm), st, cols, rows)
    rects = {name: rect for name, b, rect in seen if b is buf}           # the measuring draws go to buffers of their own
    names = list(rects)
    assert {"draw_odometer", "draw_model_charts"} <= set(names)
    assert ("draw_live" in names) == (cols >= 140) == ("draw_device_panel" in names)
    for i, a in enumerate(names):
        x, y, w, h = rects[a]
        assert x >= 0 and y >= 3 and x + w <= cols and y + h <= rows - 1, (a, rects[a])        # between the bars
        for b in names[i + 1:]:
            assert not overlaps(rects[a], rects[b]), (a, rects[a], b, rects[b])
    title = dashboard_layout(cols, rows)["hero"][1]
    for y in range(2, rows - 1):                                         # and nothing is written outside them
        for x in range(cols):
            if buf.get(x, y).ch.strip() and y != title:
                assert any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in rects.values()), (x, y, text(buf, y))
    if linked and (cols, rows) in ((180, 52), (120, 36)):
        assert "draw_device_strip" in names and rects["draw_device_strip"][3] == 2
    if not linked:
        assert "draw_device_strip" not in names


@pytest.mark.parametrize("cols,rows", SIZES)
def test_the_dashboard_arrives_and_ends_as_the_still_frame(vm, cols, rows):
    st = opened(UiState(), 100.0)
    still = screen(vm, st, cols, rows, Motion(st, None))
    plain = screen(vm, UiState(), cols, rows)
    assert [text(still, y) for y in range(rows - 1)] == [text(plain, y) for y in range(rows - 1)]

    roller = Roller()
    first = screen(vm, st, cols, rows, Motion(st, 100.0, roller))        # p = 0
    L = dashboard_layout(cols, rows)
    for name in ("hero", "calendar", "models"):
        x, y, w, _ = L[name]
        assert not text(first, y, x, x + w).strip(), name                # no rule has started
    hx, hy, hw, hh = L["hero"]
    number = [text(b, y, hx, hx + 60) for b in (first, still) for y in range(hy + 2, hy + hh)]
    assert number[:hh - 2] != number[hh - 2:] and "".join(number[:hh - 2]).strip()             # the count is at 0.00B
    if L["ring"]:
        rx, ry, rw, rh = L["ring"]
        assert {first.get(x, y).fg for x, y in lit(first, rx, ry, rw, rh)} <= {C["bg0"]}       # what its hole says: not seen yet
        assert len(lit(first, rx, ry, rw, rh)) < 12 < len(lit(still, rx, ry, rw, rh))
    assert all(first.claimed(x, y) == still.claimed(x, y) for y in range(2, rows - 1) for x in range(cols))   # the water's cells

    busy, frames = [], []
    for i in range(1, 70):                                               # 2.3 s at 30 frames a second
        m = Motion(st, 100.0 + i / 30, roller)
        frames.append(screen(vm, st, cols, rows, m))
        busy.append(m.busy)
        assert all(len(text(frames[-1], y)) == cols for y in (0, rows - 1))
    assert busy[0] and not busy[-1] and busy == sorted(busy, reverse=True)       # busy, then done, and it stays done
    assert busy.index(False) / 30 <= 1.1 * OPENING_K + 0.1               # the longest entrance: 1.09 s, stretched
    done = frames[-1]
    cut = text(done, rows - 1).find("motion full")
    assert [text(done, y) for y in range(rows - 1)] == [text(still, y) for y in range(rows - 1)]
    assert all(done.get(x, y) == still.get(x, y) for y in range(rows - 1) for x in range(cols))
    assert cut < 0 or text(still, rows - 1).rstrip().endswith("motion still")


def test_the_side_column_is_measured_once_for_a_view_model(vm, monkeypatch):
    calls = []
    real = dashboard_module._measure
    monkeypatch.setattr(dashboard_module, "_measure", lambda *a, **k: calls.append(a[0].__name__) or real(*a, **k))
    fresh = copy.copy(vm)
    fresh.live = list(vm.live)
    a = screen(fresh)
    assert calls == ["draw_live", "draw_quotas", "draw_device_panel"]
    st = opened(UiState(), 5.0)
    roller = Roller()
    for i in range(20):
        screen(fresh, st, motion=Motion(st, 5.0 + i / 30, roller))
    assert len(calls) == 3                                               # every frame of the opening: no second drawing
    assert all_cells(screen(fresh)) == all_cells(a)
    screen(fresh, UiState(harness="codex"))
    assert len(calls) == 6                                               # another filter: other rows
    screen(fresh, cols=140, rows=40)
    assert len(calls) == 9
    fresh.live = fresh.live[:1]                                          # other data: measured again
    b = screen(fresh)
    assert len(calls) == 12 and "1 running" in text(b, 3, 136)
    assert all_cells(screen(alone(vm))) != all_cells(a)


def test_a_quiet_column_names_the_session_last_active_on_any_device(vm):
    quiet = copy.copy(vm)
    quiet.live = []
    sessions = sorted((dict(s) for s in vm.sessions), key=lambda s: (s.get("device") != "win-desk", -s["updated"]))
    first = sessions[0]                                                  # grouped by device: another device's leads the list
    newest = next(s for s in sessions if not s["device"] and s["title"][:24] != first["title"][:24])
    newest["updated"] = max(s["updated"] for s in sessions) + 60        # the one last active, on this machine
    quiet.sessions = sessions
    assert first["device"] == "win-desk" and sessions.index(newest) > 0
    b = screen(quiet)
    assert text(b, 5, 136).startswith("nothing running") and text(b, 3, 136, 178).rstrip().endswith(" quiet ──")
    assert text(b, 6, 136).startswith("last: " + newest["title"][:24])  # not the first of the list: the newest of them all


# ── the scope, and one device alone ──

def test_the_title_rule_names_the_scope(vm):
    b = screen(vm)
    assert text(b, 3, 4).startswith("── all time · all 3 devices ──") and "since " in text(b, 3)
    assert inks(b, 3, "all time ·") == {"fg1"} and inks(b, 3, "all 3 devices") == {"fg0"}
    st = UiState(device="win-desk")
    b = screen(vm_with(st), st)
    assert text(b, 3, 4).startswith("── all time · win-desk ──") and "on win-desk" not in text(b, 3)
    assert inks(b, 3, "win-desk") == {"accent"} and all(c.bold for c in cells_of(b, 3, "win-desk"))
    st = UiState(device="")
    b = screen(vm_with(st), st)
    assert text(b, 3, 4).startswith("── all time · macbook · this machine ──")
    assert inks(b, 3, "macbook") == {"accent"} and inks(b, 3, "· this machine") == {"fg1"}
    b = screen(vm, cols=30, rows=30)                                     # no room for it all: cut as one, in one colour
    assert "…" in text(b, 3) and C["fg0"] not in {b.get(x, 3).fg for x in range(30)}


def test_the_strip_adds_up_to_the_number_and_dims_the_devices_out_of_scope(vm):
    assert sum(d["totals"]["all"] for d in vm.devices) == vm.alltime["tokens"]                  # the devices are the number
    b = screen(vm)
    mine = fmt_approx(vm.devices[0]["totals"]["all"], vm.devices[0]["estimated_all"])       # ≈: the demo imported days there
    assert text(b, 16, 4, 78).replace(" ", "") == "▄" * 72 and text(b, 17, 4).startswith(f"macbook · this machine {mine} ")
    assert [b.get(x, 16).fg for x in (4, 4 + 74 - 1)] == [TONES[0], TONES[2]] and len(text(b, 16, 4, 78).split(" ")) == 3
    assert not text(b, 15)[:82].strip() and not text(b, 18)[:82].strip()                        # a row off the number, and the next rule
    st = UiState(device="win-desk")
    scoped = vm_with(st)
    b = screen(scoped, st)
    tones = scope_tones(scoped, st)
    assert tones == [C["bg3"], C["fg1"], C["bg3"]]
    x = find(b, 17, "win-desk")
    assert b.get(4, 16).fg == C["bg3"] and b.get(x, 16).fg == C["fg1"] and inks(b, 17, "win-desk") == {"accent"}
    assert inks(b, 17, "macbook") == {"fg2"} and not b.get(4, 17).bold
    assert b.hit_at(x, 16) == "device:win-desk" and b.hit_at(4, 17) == "device:"


def test_the_inspected_day_says_how_it_split_by_device(vm):
    day = max(d for d, by in vm.device_daily.items() if len([v for v in by.values() if v]) == 3)
    by = vm.device_daily[day]
    b = screen(vm, UiState(day=day))
    line = text(b, 19, 4, 132)
    shares = [pct_str(by[d["id"]] / sum(by.values())) for d in vm.devices]                     # ``<1%`` for a sliver of the day
    assert f"macbook {shares[0]} · win-desk {shares[1]} · win-laptop {shares[2]} ──" in line
    st = UiState(day=day, device="win-desk")
    assert "macbook" not in text(screen(vm_with(st), st), 19, 4, 132)                           # one device in scope: nothing to split
    assert "macbook" not in text(screen(alone(vm), UiState(day=day)), 19, 4, 132)
    assert "macbook" not in text(screen(vm, UiState(day=day, metric="cost")), 19, 4, 132)       # the split is of tokens


def test_one_device_and_no_link_shows_no_empty_groups(vm):
    one = alone(vm)
    for cols, rows in SIZES:
        b = screen(one, UiState(), cols, rows)
        whole = dump(b)
        for word in ("all devices", "all 1 device", "· this machine", "only on other devices", "elsewhere", "pulled",
                     "tailnet", "in sync", "v device", "by device", "account-wide", "not used in this range", "from macbook"):
            assert word not in whole, (word, cols, rows)
        assert not re.search(r"≈\d+ from ", whole), (cols, rows)         # no split of a quota; a ≈ is an estimated total's
        assert text(b, 3).strip().startswith("── all time ──") and text(b, 1).startswith("  all   █ claude")
    b = screen(one)
    assert not any(text(b, y)[:82].strip() for y in range(15, 19))       # no strip: the water keeps its rows
    mask = b.open_mask()
    assert all(mask[y][x] for y in (16, 17) for x in range(82))
    side = [text(b, y, 136, 178).rstrip() for y in range(52)]
    assert side[3].startswith("── live ─") and side[5].startswith("█ ")  # the sessions, with no device's line over them
    q = side.index(next(r for r in side if r.startswith("── quotas ─")))
    assert side[q] == "── quotas " + "─" * 32 and side[q + 2].startswith("88%  work@acme · weekly  resets ")
    assert side[q + 4].startswith("work@acme   5h ")                     # r6's rows: no swatch, no group
    d = side.index(next(r for r in side if r.startswith("── devices ─")))
    assert side[d] == "── devices " + "─" * 31 and side[d + 2].startswith("█ macbook this machine") and side[d + 2].endswith(
        " " + fmt_approx(one.devices[0]["totals"]["all"], one.devices[0]["estimated_all"]))
    assert side[d + 4] == "not linked · run mntr link to add devices" and not "".join(side[d + 5:d + 8]).strip()
    assert not lit(b, 136, d + 2, 1, 1) - {(136, d + 2)}                 # a swatch, no ring
    tones = {b.get(x, y).fg for y in range(q + 4, d - 1) for x in range(136, 178) if b.get(x, y).ch in "▄▖"}
    assert tones <= {C["fg2"], C["warn"], C["over"], C["bg2"]}           # one tone a bar
    assert "v device" not in text(b, 51) and text(b, 51).split()[:4] == ["1-6", "tabs", "h", "harness"]
    demo = copy.copy(one)                                                # and the demo never asks to link
    demo.demo = True
    assert "mntr link" not in dump(screen(demo))


def test_quota_rows_carry_the_accounts_name_colour_and_where_it_is_used(vm):
    rows = quota_rows(vm)
    assert {r["account"] for r in rows} == {q["account"] for q in vm.quotas} and all(r["on"] is True for r in rows)
    assert [r["here_frac"] for r in rows] == [q["here_frac"] for q in vm.quotas]
    assert {r["short"] for r in rows} == {"alex@", "work@acme", "gemini free", "codex plus"}
    colours = account_colours(vm.accounts)
    assert colours["claude:alex"] == HARNESS["claude"] != colours["claude:work"]                # the second of a harness: a step
    assert colours["codex:plus"] == HARNESS["codex"] and {r["colour"] for r in rows} <= set(colours.values())
    assert live_names(vm) == {"claude:alex": "alex@", "claude:work": "work@acme"}               # only where a harness has several
    away = copy.copy(vm)                                                 # used on another device only
    away.matrix = [m for m in vm.matrix if not (m.account == "codex:plus" and m.is_self)]
    rows = {r["account"]: r for r in quota_rows(away)}
    assert rows["codex plus"]["on"] is False and rows["alex@"]["on"] is True
    b = screen(away)
    y = row_of(b, "only on other devices", 136)
    assert text(b, y + 1, 136).startswith("█ codex plus") and row_of(b, "on macbook · this machine", 136) < y - 2


def unseen(vm, here_frac, by_device):
    """The view model with nothing counted for work@acme in the range, on any linked device, and its
    windows split as given: what the model works out when the account was used somewhere it cannot see."""
    out = copy.copy(vm)
    out.matrix = [m for m in vm.matrix if m.account != "claude:work"]
    out.accounts = [{**a, "alltime": 0, "tokens": 0} if a["key"] == "claude:work" else a for a in vm.accounts]
    out.quotas = [{**q, "here_frac": here_frac, "by_device": dict(by_device)} if q["account"] == "work@acme" else q
                  for q in vm.quotas]
    return out


def bars_of(buf: Buffer, account: str) -> list[set[str]]:
    """The tones of the fill of each of an account's quota bars in the dashboard's side column."""
    y = row_of(buf, "█ " + account, 136)
    out = []
    while text(buf, y, 136).startswith("█ " + account) or (out and text(buf, y, 136, 138) == "  " and "%" in text(buf, y, 170)):
        out.append({buf.get(x, y).fg for x in range(150, 174) if buf.get(x, y).ch in "▄▖"} - {C["bg2"]})
        y += 1
    return out


def test_a_window_no_linked_device_used_is_all_elsewhere_as_on_the_accounts_tab(vm):
    """An account used only on the web or on a machine that is not linked: no linked device has a token of it.
    The model says 0.0 for it, which is a split: none of it from here. It is not the account-wide tone."""
    web = unseen(vm, 0.0, {})
    rows = [r for r in quota_rows(web) if r["account"] == "work@acme"]
    assert [r["here_frac"] for r in rows] == [0.0, 0.0] and len(rows) == 2
    account = next(a for a in web.accounts if a["key"] == "claude:work")
    assert [w["here"] for w in account_windows(web, account, quota_names(web.accounts))] == [0.0, 0.0]     # the tab's reading
    b = screen(web)
    tones = bars_of(b, "work@acme")
    assert tones == [{quota_tones(82)[1]}, {quota_tones(88)[1]}]         # 5h at 82%, weekly at 88%: dim, tips too
    assert quota_tones(88)[2] not in tones[1] and quota_tones(88)[0] not in tones[1]
    top = row_of(b, "── quotas", 136)
    assert text(b, top, 136, 178).rstrip().endswith("─ account-wide ──") and "▄" not in text(b, top, 136, 178)   # no bar is neutral
    assert text(b, top + 3, 136, 178).rstrip() == "▄ ≈0 from macbook   ▄ 88 elsewhere"
    unknown = unseen(vm, None, {})                                       # and only None is the tone that is neither
    assert bars_of(screen(unknown), "work@acme") == [{quota_tones(82)[2]}, {quota_tones(88)[2]}]
    assert text(screen(unknown), top, 136, 178).rstrip().endswith(" ▄ account-wide ──")


def test_a_window_the_device_in_scope_used_none_of_is_all_elsewhere(vm):
    """win-desk in scope, and an account last used on this machine, before the range began: nothing of it in the
    range on any device, and the scope's all-time is nothing too. The window's shares give win-desk none of it."""
    st = UiState(device="win-desk", range="24h")
    scoped = unseen(vm_with(st), 1.0, {"": 1.0})
    rows = [r for r in quota_rows(scoped, "win-desk") if r["account"] == "work@acme"]
    assert [r["here_frac"] for r in rows] == [0.0, 0.0]
    account = next(a for a in scoped.accounts if a["key"] == "claude:work")
    tab = account_windows(scoped, account, quota_names(scoped.accounts), "win-desk")
    assert [w["here"] for w in tab] == [0.0, 0.0]                        # as the accounts tab reads it for that device
    b = screen(scoped, st)
    assert bars_of(b, "work@acme") == [{quota_tones(82)[1]}, {quota_tones(88)[1]}]
    top = row_of(b, "── quotas", 136)
    assert text(b, top + 3, 136, 178).rstrip() == "▄ ≈0 from win-desk   ▄ 88 elsewhere"
    assert [r["here_frac"] for r in quota_rows(scoped) if r["account"] == "work@acme"] == [1.0, 1.0]    # this machine: all of it
    assert bars_of(screen(scoped, UiState(range="24h")), "work@acme") == [{quota_tones(82)[0]}, {quota_tones(88)[0]}]


# ── the details ──

def details(vm, st=UiState(range="30d", details=True), cols=180, rows=52, p=1.0) -> Buffer:
    b = Buffer(cols, rows)
    draw_screen(b, vm, replace(st, details=False), "octant", "blocks")
    draw_details(b, vm, st, p)
    return b


def test_details_give_the_range_by_device_then_account(vm):
    b = details(vm)
    top = row_of(b, "╭─ last 30 days · details ")
    assert top == 11 and text(b, top).index("╭") == 28 and text(b, top, 28, 152).endswith("─ enter / esc close ─╮")
    tokens = sum(m.tokens for m in vm.matrix)
    here = sum(m.tokens for m in vm.matrix if m.is_self)
    left = [text(b, y, 32, 98).rstrip() for y in range(top + 2, top + 21)]
    est = sum(m.estimated for m in vm.matrix)                            # the demo's imported day in the range: ≈
    assert est > 0 and left[0] == "all 3 devices" and left[2].split() == ["tokens", "≈" + fmt_tokens(tokens), "last", "30", "days"]
    assert left[3].split()[0] == "cost" and left[3].split()[1].startswith("$") and "an estimate at list prices" in left[3]
    assert left[4].split()[0] == "sessions" and left[4].split()[1].isdigit() and len(left[4].split()) == 2
    assert left[5].split() == ["per", "day", "≈" + fmt_tokens(tokens / 30)] and left[7].split()[0] == "today"
    assert left[7].split()[1] == fmt_tokens(sum(d["totals"]["today"] for d in vm.devices))      # nothing imported today: no ≈
    assert left[9].split()[:2] == ["top", "model"] and "opus-5-5 · $" in left[9]
    assert left[10].split()[:2] == ["top", "project"] and len(left[10].split()) == 4
    assert left[12] == "More per device on 3 devices, per account on 6 accounts,"
    assert left[13] == "per model on 12 models and per project on 10 projects." and left[15] == "Costs are estimates at list prices."

    right = [text(b, y, 102, 150).rstrip() for y in range(top + 2, top + 28)]
    assert right[0] == "by device, then account" + " " * 5 + "last 30 days share"
    assert right[2].startswith("█ macbook · this machine")
    assert right[2].split()[-2:] == ["≈" + fmt_tokens(here), f"{round(here / tokens * 100)}%"]
    lead = max((m for m in vm.matrix if m.is_self), key=lambda m: m.tokens)
    assert right[3].split()[0] == "█" and right[3].split()[-2:] == [fmt_approx(lead.tokens, lead.estimated),
                                                                    f"{round(lead.tokens / here * 100)}%"]
    assert " claude · Max " in "\n".join(right[3:9]) and " codex · Plus " in "\n".join(right[3:9])   # harness and plan
    devices = [r for r in right if r.startswith("█ ")]
    assert [r.split()[1] for r in devices] == ["macbook", "win-desk", "win-laptop"]
    share = lambda r: int(r.split()[-1].rstrip("%").lstrip("<"))
    assert 99 <= sum(map(share, devices)) <= 101                         # the devices add up
    under = [share(r) for r in right[3:9]]
    assert all(r.startswith("  █ ") for r in right[3:9]) and 98 <= sum(under) <= 102 and under == sorted(under, reverse=True)
    assert right[9] == "" and right[10].startswith("█ win-desk") and "this machine" not in right[10]
    assert inks(b, top + 4, "macbook") == {"fg0"}
    x, desk = find(b, top + 4, "█ macbook"), row_of(b, "█ win-desk", 100)
    assert x == 102 and [b.get(x, top + 4).fg, b.get(x, desk).fg] == TONES[:2]                  # the devices' tones,
    own = sorted((m for m in vm.matrix if m.is_self), key=lambda m: -m.tokens)                  # its accounts', the biggest first:
    colours = account_colours(vm.accounts)                                                      # which they are follows the clock
    assert [b.get(x + 2, top + 5).fg, b.get(x + 2, top + 6).fg] == [colours[m.account] for m in own[:2]]
    assert own[0].account == lead.account and colours["claude:alex"] == HARNESS["claude"] != colours["claude:work"]
    bottom = row_of(b, "╰─")                                             # as tall as its table: the demo's follows the clock
    assert bottom - top >= 20 and text(b, bottom, 28, 152) == "╰" + "─" * 122 + "╯"
    assert {b.get(xx, y).bg for y in range(top, bottom + 1) for xx in range(28, 152)} == {C["bg1"]}
    assert b.hit_at(5, 5) == "details:close" and b.hit_at(90, 20) == "details:close"
    assert b.get(2, 0).fg == mix(screen(vm).get(2, 0).fg, C["bg0"], DETAILS_DIM)                # the veil over the rest


def test_details_show_only_what_is_counted(vm):
    whole = dump(details(vm))
    box = "\n".join(row[28:152] for row in whole.split("\n")[11:40])
    for s in vm.sessions[:40] + vm.live:
        for field in PRIVATE_FIELDS:
            value = s.get(field)
            if isinstance(value, str) and len(value) > 6:
                assert value not in box, field
        assert str(s.get("title")) not in box
    assert "@" not in box.replace("alex@", "").replace("work@acme", "") and "/" not in box.replace("enter / esc", "")


def test_details_unfold_from_their_middle_row(vm):
    full = details(vm)
    under = screen(vm)
    top = row_of(full, "╭─ last 30 days · details ")
    h = row_of(full, "╰─") - top + 1
    b = details(vm, p=0.0)
    t0, open0 = unfold(top, h, 0.0)
    assert open0 == 3 and text(b, t0)[28] == "╭" and text(b, t0 + 2)[28] == "╰" and "details" not in text(b, t0)
    assert text(b, t0 + 1, 29, 151) == text(full, t0 + 1, 29, 151)       # its own row of the text, in place
    for y in (*range(0, t0), *range(t0 + 3, 52)):
        assert all(b.get(x, y) == under.get(x, y) for x in range(180)), y    # nothing else, and no veil yet
    assert b.open_mask() == under.open_mask() and b.hit_at(3, 3) == "details:close"
    b = details(vm, p=0.5)
    t1, open1 = unfold(top, h, 0.5)
    assert 3 < open1 < h and text(b, t1)[28] == "╭" and text(b, t1 + open1 - 1)[28] == "╰"
    for y in range(t1 + 1, t1 + open1 - 1):
        assert text(b, y, 28, 152) == text(full, y, 28, 152)
    assert text(b, t1 - 1) == text(under, t1 - 1) and "details" not in text(b, t1)              # the words on the border come last
    assert b.get(2, 0).fg == mix(under.get(2, 0).fg, C["bg0"], DETAILS_DIM * 0.5)               # the veil deepens with it
    assert all_cells(details(vm, p=1.0)) == all_cells(full)
    st, _ = apply_key(opened(UiState(range="30d"), 0.0), "enter", {"now": 50.0})                           # and through the screen
    assert st.details and st.overlay_at == 50.0
    early = screen(vm, st, motion=Motion(st, 50.0 + OVERLAY_MS / 2000))
    late = screen(vm, st, motion=Motion(st, 50.0 + OVERLAY_MS / 1000))
    still = screen(vm, st, motion=Motion(st, None))
    assert "· details" not in dump(early) and "╭" in dump(early)
    assert [text(late, y) for y in range(51)] == [text(still, y) for y in range(51)] == [text(full, y) for y in range(51)]
    closed, _ = apply_key(st, "escape", {"now": 51.0})
    assert not closed.details and closed.overlay_at is None and "by device" not in dump(screen(vm, closed))


def test_help_opens_over_the_details_which_are_open_already(vm):
    st, _ = apply_key(opened(UiState(range="30d"), 0.0), "enter", {"now": 50.0})
    st, _ = apply_key(st, "question_mark", {"now": 60.0})
    assert st.help and st.details and st.overlay_at == 60.0
    b = screen(vm, st, motion=Motion(st, 60.0))                          # help at p = 0: the details whole under it
    assert "by device, then account" in dump(b) and "╭─ last 30 days · details " in dump(b)
    back, _ = apply_key(st, "escape", {"now": 61.0})
    assert back.details and not back.help and back.overlay_at is None
    assert "by device, then account" in dump(screen(vm, back, motion=Motion(back, 61.0)))       # whole at once: no second unfolding


def test_details_follow_the_scope_and_the_terminal(vm):
    st = UiState(details=True, device="win-desk")
    scoped = vm_with(st)
    b = details(scoped, st)
    top = row_of(b, "· details ")
    assert text(b, top + 2, 32, 98).rstrip() == "win-desk"
    desk = sum(m.tokens for m in scoped.matrix if m.device_id == "win-desk")
    assert text(b, top + 4, 32, 98).split()[1] == fmt_tokens(desk) and desk > 0                 # the scope's tokens on the left
    y = row_of(b, "█ win-desk", 100)
    assert inks(b, y, "win-desk") == {"accent"} and inks(b, top + 4, "macbook") == {"fg2"}      # the others dimmed, not hidden
    assert b.get(104, top + 5).fg == C["bg3"] and b.get(104, y + 1).fg in set(HARNESS.values())

    b = details(alone(vm))                                               # one device: its accounts, and no word of devices' shares
    top = row_of(b, "· details ")
    assert text(b, top + 2, 32, 98).rstrip() == "macbook" and "all 1 device" not in dump(b)
    assert sum(text(b, yy, 102, 104) == "█ " for yy in range(top, top + 30)) == 1
    assert "More per device on 1 device, per account on 6 accounts," in dump(b)

    for cols, rows in ((140, 40), (120, 36), (100, 30), (80, 24), (64, 18), (50, 12)):
        b = details(vm, cols=cols, rows=rows)
        whole = dump(b)
        assert "· details " in whole and ("by device" in whole) == (cols - 4 >= 114), (cols, rows)
        assert ("by device, then account" in whole) == (cols >= 140) and "then…" not in whole, (cols, rows)
        top = row_of(b, "· details ")
        x0 = text(b, top).index("╭")
        bottom = row_of(b, "╰")
        assert 1 <= top < bottom <= rows - 2 and text(b, bottom).index("╰") == x0 and "╯" in text(b, bottom)
        assert text(b, top).index("╮") == text(b, bottom).index("╯") <= cols - 3
        assert "tokens" in text(b, top + 4) and x0 >= 2
    for rows, cut in ((40, False), (26, True), (20, True)):              # too short for every account: it says how many it left out
        whole = dump(details(vm, cols=140, rows=rows))
        assert (" more " in whole) == cut and whole.count("█ win-laptop") >= 1, rows
        listed = whole.count("│    █ ")
        assert listed + sum(int(m) for m in re.findall(r"and (\d+) more", whole)) == sum(m.tokens > 0 for m in vm.matrix)
    for cols, rows in ((30, 20), (180, 8), (3, 3)):                      # no room for a box: the veil alone
        b = details(vm, cols=cols, rows=rows)
        assert "· details" not in dump(b)
