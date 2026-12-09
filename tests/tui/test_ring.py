"""The ring: slice angles, the pixel raster and its gaps, the drawing and the legend.

The goldens come from the mockup itself: ``pieAngles`` and ``pieRaster`` of
mockups/v4/r6-fish/index.html (lines 855-953) run under Node for the 21 rings of its
``pieTest`` sheet, in each glyph set. ``ring_golden.json`` keeps, per ring, the gap widths and
the SHA-256 of the pixel text (rows of ``.`` or the slice digit, joined by newlines);
``MOCKUP_DASHBOARD_RING`` below is the dashboard's own ring in full.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import random
from pathlib import Path

import pytest

from agentmon.tui.cells import Buffer
from agentmon.tui.glyphs import GLYPH_SETS, mosaic_char
from agentmon.tui.palette import C, harness_color
from agentmon.tui.ring import draw_legend, draw_ring, pct_str, ring_gaps, ring_pixels, slice_angles

GOLDEN = json.loads((Path(__file__).parent / "ring_golden.json").read_text())
SHEET = Path(__file__).parents[2] / "scripts" / "ringsheet.py"
TWO_PI = 2 * math.pi
SETS = ["octant", "sextant", "quadrant", "half"]
# The 12 splits of the mockup's pieTest.
SPLITS = [[80, 14, 1, 4, 0.9], [50, 50], [34, 33, 33], [25, 25, 25, 25], [40, 30, 20, 10], [20, 20, 20, 20, 20],
          [62, 21, 14, 3], [90, 4, 3, 2, 1], [45, 1, 45, 9], [30, 25, 20, 15, 10], [8, 8, 8, 8, 68], [55, 45]]
HARNESSES = ["claude", "opencode", "codex", "muse", "gemini"]


def items_for(values):
    return [(h, v, C["harness"][h]) for h, v in zip(HARNESSES, values)]


def pixel_text(px, gs, cells_w, cells_h) -> str:
    sx, sy = GLYPH_SETS[gs]
    return "\n".join("".join(str(px.get((x, y), ".")) for x in range(cells_w * sx)) for y in range(cells_h * sy))


# ── the brief's tests ──

def test_angles_cover_circle_and_min_angle():
    a, rot = slice_angles([80, 14, 1, 4, 0.9])
    spans = [e - s for s, e in a]
    assert min(spans) >= math.radians(11.6) - 1e-9
    # The brief had `0.9 * 2 * math.pi < sum(spans) < 2 * math.pi  # the rest is gaps`. In the mockup's pieAngles
    # the slices are the whole circle: a gap is a straight band cut out of the two slices beside it, not an angle.
    assert sum(spans) == pytest.approx(2 * math.pi)
    assert spans[0] == max(spans)                              # 80% stays the biggest after the minimums


@pytest.mark.parametrize("gs", ["octant", "sextant", "half"])
def test_no_cell_holds_two_slices(gs):
    px = ring_pixels([80, 14, 1, 4, 0.9], gs, 26, 13)
    sx, sy = GLYPH_SETS[gs]
    cells = {}
    for (x, y), i in px.items():
        cells.setdefault((x // sx, y // sy), set()).add(i)
    assert all(len(s) == 1 for s in cells.values())


def test_slices_stay_in_annulus():
    px = ring_pixels([50, 50], "octant", 26, 13)
    cx, cy = 26, 26  # centre in octant pixels for a 26x13 cell box
    r = [math.hypot(x + .5 - cx, y + .5 - cy) for (x, y) in px]
    assert max(r) <= 26 + 0.75 and min(r) >= 26 * 0.64 - 0.75


def test_zero_values_draw_track():
    b = Buffer(30, 14); draw_ring(b, 0, 0, 26, 13, [("claude", 0, C["harness"]["claude"])], "octant", ("0%", ""))
    assert any(b.get(x, y).fg == C["bg2"] for x in range(26) for y in range(13))


# ── slice angles ──

def test_angles_follow_one_another_from_the_rotation():
    a, rot = slice_angles([40, 30, 20, 10])
    assert a[0][0] == rot
    assert all(a[i][1] == a[i + 1][0] for i in range(3))
    assert a[-1][1] - a[0][0] == pytest.approx(TWO_PI)


@pytest.mark.parametrize("values", [[50, 50], [40, 30, 20, 10], [25, 25, 25, 25], [92, 8]])
def test_with_no_thin_slice_the_ring_starts_at_12_oclock(values):
    a, rot = slice_angles(values)
    assert rot == 0 and a[0][0] == 0
    assert [e - s for s, e in a] == pytest.approx([v / sum(values) * TWO_PI for v in values])


@pytest.mark.parametrize("values,first,last", [
    ([80, 14, 1, 4, 0.9], 2, 4),       # 1%, 4% and 0.9%: a run of three
    ([62, 21, 14, 3], 3, 3),           # one thin slice
    ([1, 50, 45, 2, 2], 3, 0),         # a run that goes round the end of the list
    ([1, 40, 1, 1, 57], 2, 3),         # the longer of two runs
])
def test_the_longest_run_of_thin_slices_is_centred_on_12_oclock(values, first, last):
    a, rot = slice_angles(values)
    start, end = a[first][0], a[last][1]
    if end < start:
        end += TWO_PI
    middle = (start + end) / 2
    assert math.cos(middle) == pytest.approx(1) and math.sin(middle) == pytest.approx(0, abs=1e-9)
    assert a[0][0] == rot


def test_thin_means_under_about_seven_percent():
    assert slice_angles([93.5, 6.5])[1] != 0        # 6.5% is thin: the ring turns
    assert slice_angles([92.5, 7.5])[1] == 0        # 7.5% is not


def test_slices_all_thin_start_at_12_oclock():
    a, rot = slice_angles([1] * 20)
    assert rot == 0
    assert [e - s for s, e in a] == pytest.approx([TWO_PI / 20] * 20)


def test_a_given_rotation_is_kept():
    a, rot = slice_angles([80, 14, 1, 4, 0.9], rot=1.25)
    assert rot == 1.25 and a[0][0] == 1.25
    assert a[-1][1] == pytest.approx(1.25 + TWO_PI)


def test_min_angle_is_a_parameter():
    a, _ = slice_angles([99, 1], min_deg=30)
    assert a[1][1] - a[1][0] == pytest.approx(math.radians(30))
    a, _ = slice_angles([99, 1], min_deg=0)
    assert a[1][1] - a[1][0] == pytest.approx(TWO_PI / 100)


def test_one_slice_is_the_whole_circle():
    assert slice_angles([7]) == ([(0, pytest.approx(TWO_PI))], 0)
    assert slice_angles([]) == ([], 0)


def test_a_slice_pushed_under_the_minimum_by_the_others_is_raised_too():
    # 33 of 938 is 3.5%, just over the minimum; paying for five thin slices would take it under.
    values = [900, 33, 1, 1, 1, 1, 1]
    a, _ = slice_angles(values)
    spans = [e - s for s, e in a]
    assert min(spans) >= math.radians(11.6) - 1e-9
    assert sum(spans) == pytest.approx(TWO_PI)
    assert spans[0] == max(spans)


def test_more_slices_than_minimums_fit_share_the_circle():
    a, _ = slice_angles([100] + [1] * 39)
    spans = [e - s for s, e in a]
    assert min(spans) > 0 and sum(spans) == pytest.approx(TWO_PI)


def test_zeros_and_junk_do_not_break_the_angles():
    for values in ([0, 0, 0], [0, 5], [-3, 5], [float("nan"), 5], [float("inf"), 5]):
        a, _ = slice_angles(values)
        spans = [e - s for s, e in a]
        assert len(a) == len(values) and min(spans) > 0 and sum(spans) == pytest.approx(TWO_PI)


# ── the raster against the mockup ──

@pytest.mark.parametrize("gs", SETS)
def test_pixels_and_gaps_equal_the_mockups_test_sheet(gs):
    assert len(GOLDEN[gs]) == 21
    for i, g in enumerate(GOLDEN[gs]):
        w, h = g["cells"]
        px = ring_pixels(g["values"], gs, w, h, rot=g["rot"], radius=24)
        got = hashlib.sha256(pixel_text(px, gs, w, h).encode()).hexdigest()
        assert got == g["sha256"], f"{gs} ring {i} {g['values']} rot {g['rot']}:\n{pixel_text(px, gs, w, h)}"
        assert ring_gaps(g["values"], gs, w, h, rot=g["rot"], radius=24) == g["gaps"], (gs, i)


# pieRaster(pieAngles(...)) for 80 / 14 / 1 / 4 / 0.9 at PIE.cx 191, PIE.cy 42: cells 83-107 x 4-16.
MOCKUP_DASHBOARD_RING = """\
..................................................
..................................................
....................22.3333.44....................
..................2222.3333.4444..................
..............111.2222.3333.4444.000..............
............111111.222.3333.444.000000............
...........1111111.222.3333.444.0000000...........
..........11111111.222.3333.444.00000000..........
.........1111111111.22.3333.44.0000000000.........
........11111111111.22.3333.44.00000000000........
.......111111111111.22.3333.44.000000000000.......
......11111111111111..........00000000000000......
.....1111111111111..............0000000000000.....
....111111111111..................000000000000....
....11111111111....................00000000000....
....1111111111......................00000000000...
......1111111........................0000000000...
........1111..........................000000000...
..00......11..........................0000000000..
..0000.................................000000000..
..000000...............................000000000..
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
.000000000..............................000000000.
..000000000............................000000000..
..000000000............................000000000..
..0000000000..........................0000000000..
...000000000..........................000000000...
...0000000000........................0000000000...
...00000000000......................00000000000...
....00000000000....................00000000000....
....000000000000..................000000000000....
.....0000000000000..............0000000000000.....
......00000000000000..........00000000000000......
.......000000000000000000000000000000000000.......
........0000000000000000000000000000000000........
.........00000000000000000000000000000000.........
..........000000000000000000000000000000..........
...........0000000000000000000000000000...........
............00000000000000000000000000............
..............0000000000000000000000..............
.................0000000000000000.................
....................0000000000....................
..................................................
.................................................."""


def test_the_dashboard_ring_equals_the_mockups():
    px = ring_pixels([80, 14, 1, 4, 0.9], "octant", 25, 13, radius=24)
    assert pixel_text(px, "octant", 25, 13) == MOCKUP_DASHBOARD_RING
    assert ring_gaps([80, 14, 1, 4, 0.9], "octant", 25, 13, radius=24) == [1, 3, 1, 1, 1]


# ── the raster's own rules ──

def many_splits() -> list[list[float]]:
    rnd = random.Random(6)
    out = [list(s) for s in SPLITS]
    for _ in range(10):
        out.append([round(rnd.random() ** 3 * 100 + 0.1, 2) for _ in range(rnd.randint(2, 5))])
    return out


@pytest.mark.parametrize("gs", SETS)
@pytest.mark.parametrize("size", [(26, 13), (25, 13)])
def test_no_cell_holds_two_slices_at_any_split(gs, size):
    sx, sy = GLYPH_SETS[gs]
    for values in many_splits():
        cells = {}
        for (x, y), i in ring_pixels(values, gs, *size).items():
            cells.setdefault((x // sx, y // sy), set()).add(i)
        assert all(len(s) == 1 for s in cells.values()), (gs, size, values)


@pytest.mark.parametrize("gs", SETS)
def test_slices_never_touch(gs):
    for values in many_splits():
        px = ring_pixels(values, gs, 26, 13)
        for (x, y), i in px.items():
            assert px.get((x + 1, y), i) == i and px.get((x, y + 1), i) == i, (gs, values, x, y)


@pytest.mark.parametrize("values", SPLITS)
def test_every_slice_shows_in_octants(values):
    px = ring_pixels(values, "octant", 26, 13)
    count = [0] * len(values)
    for i in px.values():
        count[i] += 1
    assert min(count) >= 8, count          # the thinnest still has its two pixels across, all the way out


def test_gaps_are_one_to_three_pixels_in_octants():
    for values in many_splits():
        gaps = ring_gaps(values, "octant", 25, 13, radius=24)       # the mockup's ring
        assert len(gaps) == len(values) and all(1 <= g <= 3 for g in gaps), (values, gaps)
        gaps = ring_gaps(values, "octant", 26, 13)                  # a little larger: the odd diagonal needs four
        assert len(gaps) == len(values) and all(1 <= g <= 4 for g in gaps), (values, gaps)


def annulus(gs: str, w: int, h: int, **kw) -> set[tuple[int, int]]:
    """Every pixel of the ring: one slice has no gaps."""
    return set(ring_pixels([1], gs, w, h, **kw))


def test_one_slice_is_the_whole_ring_and_its_area_is_the_annulus():
    px = ring_pixels([5], "octant", 26, 13)
    assert set(px.values()) == {0}
    assert len(px) == pytest.approx(math.pi * (26 ** 2 - (26 * 15.4 / 24) ** 2), rel=0.01)
    assert ring_gaps([5], "octant", 26, 13) == []


def test_the_ring_is_the_same_in_all_four_quarters():
    full = annulus("octant", 26, 13)
    assert full == {(51 - x, y) for x, y in full} == {(x, 51 - y) for x, y in full}


def test_a_gap_at_12_and_6_oclock_is_one_straight_pixel_column():
    px = ring_pixels([50, 50], "octant", 26, 13)
    water = annulus("octant", 26, 13) - set(px)
    assert {x for x, _ in water} == {26}
    assert {i for (x, _), i in px.items() if x > 26} == {0}       # clockwise from the top: the first slice
    assert {i for (x, _), i in px.items() if x < 26} == {1}


def test_a_gap_at_3_and_9_oclock_is_level_and_as_wide_as_its_cell_row_needs():
    # In a box 13 cells high the centre line runs through the middle of a cell row (pixel rows 24-27).
    # A one-pixel gap there would leave that row's cells a slice above and one below, so it takes three.
    px = ring_pixels([50, 50], "octant", 26, 13, rot=math.pi / 2)
    assert ring_gaps([50, 50], "octant", 26, 13, rot=math.pi / 2) == [3, 3]
    water = annulus("octant", 26, 13) - set(px)
    for half in ({(x, y) for x, y in water if x < 26}, {(x, y) for x, y in water if x > 26}):
        rows = {y for _, y in half}
        assert rows in ({24, 25, 26}, {25, 26, 27})
        assert all({y for x2, y in half if x2 == x} == rows for x, _ in half)       # the same rows all the way


def test_a_level_gap_on_the_edge_of_a_cell_row_is_one_pixel():
    px = ring_pixels([50, 50], "octant", 26, 12, rot=math.pi / 2)     # 12 rows: the centre line is between two cells
    assert ring_gaps([50, 50], "octant", 26, 12, rot=math.pi / 2) == [1, 1]
    water = annulus("octant", 26, 12) - set(px)
    assert {y for _, y in water} <= {23, 24} and len({y for x, y in water if x < 26}) == 1


@pytest.mark.parametrize("w,radius", [(26, None), (25, 24)])
@pytest.mark.parametrize("deg", [-8.5, -8, -5, -2, 2, 5, 8, 8.5])
def test_a_gap_within_8_6_degrees_of_upright_or_level_is_drawn_exactly_so(deg, w, radius):
    """One pixel column or row, with no step and no notch, from the inner edge to the outer.

    8.5 degrees at the mockup's radius is where its own code leaves a notch at the rim: the
    ray is a whole pixel away from the upright gap there. A level gap can only be one pixel
    on the first or last pixel row of a cell row; on the two rows between, a cell would hold
    the slice above and the slice below, so it gets the width it needs, as in the mockup.
    """
    full = annulus("octant", w, 13, radius=radius)
    px = ring_pixels([25, 25, 25, 25], "octant", w, 13, rot=math.radians(deg), radius=radius)
    top, right, bottom, left = ring_gaps([25, 25, 25, 25], "octant", w, 13, rot=math.radians(deg), radius=radius)
    assert top == bottom == 1
    water = full - set(px)
    upright = {(x, y) for x, y in water if abs(y + .5 - 26) > abs(x + .5 - w)}
    level = water - upright
    found = 0
    for gap, axis, width in (({p for p in upright if p[1] < 26}, 0, top), ({p for p in upright if p[1] >= 26}, 0, bottom),
                             ({p for p in level if p[0] < w}, 1, left), ({p for p in level if p[0] >= w}, 1, right)):
        if width != 1:
            continue
        found += 1
        lines = {p[axis] for p in gap}
        assert len(lines) == 1, (deg, sorted(gap))
        # the whole column or row on that side of the ring is water: every ring pixel of it
        (line,) = lines
        far = min(p[1 - axis] for p in gap) < 26
        assert gap == {p for p in full if p[axis] == line and (p[1 - axis] < 26) == far}, (deg, sorted(gap))
    assert found >= 2


def test_a_gap_further_from_upright_keeps_its_slant():
    full = annulus("octant", 26, 13)
    px = ring_pixels([50, 50], "octant", 26, 13, rot=math.radians(12))
    top = {x for x, y in full - set(px) if y < 26}
    assert len(top) > 1


def test_a_gap_is_as_wide_all_the_way():
    # 45 degrees: counted across, every pixel row of the gap holds the same number of pixels
    full = annulus("octant", 26, 13)
    px = ring_pixels([50, 50], "octant", 26, 13, rot=math.radians(40))
    (width, _) = ring_gaps([50, 50], "octant", 26, 13, rot=math.radians(40))
    rows: dict[int, int] = {}
    for x, y in full - set(px):
        if y < 20:                          # the upper gap, clear of the ring's left and right ends
            rows[y] = rows.get(y, 0) + 1
    inner = sorted(rows)[1:-1]              # the first and last row are cut by the ring's edge
    assert inner and all(rows[y] == width for y in inner), rows


def test_slices_are_not_trimmed():
    """Away from its two gaps a slice has every pixel of the ring."""
    full = annulus("octant", 26, 13)
    for values in SPLITS:
        angles, _ = slice_angles(values)
        px = ring_pixels(values, "octant", 26, 13)
        for (x, y) in full - set(px):
            phi = math.atan2(x + .5 - 26, -(y + .5 - 26))
            r = math.hypot(x + .5 - 26, y + .5 - 26)
            near = min(abs(math.remainder(phi - a0, TWO_PI)) for a0, _ in angles) * r
            assert near <= 3.5, (values, x, y)          # water only within a gap's reach of a cut


def test_zero_slices_are_left_out_and_indices_stay():
    px = ring_pixels([0, 50, 0, 50], "octant", 26, 13)
    assert set(px.values()) == {1, 3}
    assert pixel_text(px, "octant", 26, 13).replace("3", "1").replace("1", "x") == \
        pixel_text(ring_pixels([50, 50], "octant", 26, 13), "octant", 26, 13).replace("1", "x").replace("0", "x")


@pytest.mark.parametrize("values", [[], [0], [0, 0, 0], [-1, 0]])
def test_nothing_to_show_is_the_whole_track(values):
    px = ring_pixels(values, "octant", 26, 13)
    assert set(px.values()) == {-1}
    assert set(px) == annulus("octant", 26, 13)


@pytest.mark.parametrize("gs", SETS)
def test_radii_scale_to_the_box(gs):
    sx, sy = GLYPH_SETS[gs]
    for w, h in [(26, 13), (25, 13), (20, 10), (30, 9), (12, 13)]:
        r1 = min(w, 2 * h)
        slack = math.hypot(2 / sx, 4 / sy) / 2
        for x, y in annulus(gs, w, h):
            assert 0 <= x < w * sx and 0 <= y < h * sy
            r = math.hypot((x + .5) * 2 / sx - w, (y + .5) * 4 / sy - 2 * h)
            assert r1 * 15.4 / 24 - slack <= r <= r1 + slack, (gs, w, h)


def test_a_given_radius_is_kept():
    r = [math.hypot(x + .5 - 25, y + .5 - 26) for x, y in annulus("octant", 25, 13, radius=24)]
    assert 23.3 < max(r) <= 24.75 and 15.4 - 0.75 <= min(r) < 16.1


def test_the_ring_is_drawn_from_shares_not_from_amounts():
    assert ring_pixels([80, 20], "octant", 26, 13) == ring_pixels([8e9, 2e9], "octant", 26, 13)


def test_boxes_too_small_draw_nothing_and_do_not_fail():
    for w, h in [(0, 0), (0, 5), (5, 0), (1, 1), (2, 1), (-3, 4)]:
        assert isinstance(ring_pixels([50, 50], "octant", w, h), dict)
        draw_ring(Buffer(10, 5), 0, 0, w, h, items_for([50, 50]), "octant", ("50%", "claude"))


# ── drawing ──

def decode(buf: Buffer, gs: str, x0: int, y0: int, w: int, h: int) -> dict[tuple[int, int], str]:
    """Pixel -> colour of the mosaic cells in a rectangle."""
    sx, sy = GLYPH_SETS[gs]
    back = {mosaic_char(gs, bits): bits for bits in range(1, 1 << (sx * sy))}
    out = {}
    for cy in range(h):
        for cx in range(w):
            c = buf.get(x0 + cx, y0 + cy)
            for i in range(sx * sy):
                if back.get(c.ch, 0) >> i & 1:
                    out[(cx * sx + i % sx, cy * sy + i // sx)] = c.fg
    return out


@pytest.mark.parametrize("gs", SETS)
def test_draw_ring_writes_the_pixels_in_each_slices_colour(gs):
    values = [80, 14, 1, 4, 0.9]
    items = items_for(values)
    b = Buffer(40, 20)
    draw_ring(b, 3, 2, 26, 13, items, gs, ("", ""))
    want = {p: items[i][2] for p, i in ring_pixels(values, gs, 26, 13).items()}
    assert decode(b, gs, 3, 2, 26, 13) == want
    assert {c for c in want.values()} == {C["harness"][h] for h in HARNESSES}


def test_draw_ring_keeps_the_background_and_writes_nothing_outside():
    b = Buffer(40, 20)
    b.fill(0, 0, 40, 20, C["water"])
    before = [[b.get(x, y) for x in range(40)] for y in range(20)]
    draw_ring(b, 3, 2, 26, 13, items_for([80, 14, 1, 4, 0.9]), "octant", ("80%", "claude"))
    for y in range(20):
        for x in range(40):
            c = b.get(x, y)
            assert c.bg == C["water"]
            if not (3 <= x < 29 and 2 <= y < 15):
                assert c == before[y][x]


def test_draw_ring_claims_its_box():
    b = Buffer(40, 20)
    draw_ring(b, 3, 2, 26, 13, items_for([50, 50]), "octant", ("50%", "claude"))
    assert all(b.claimed(x, y) for x in range(3, 29) for y in range(2, 15))
    assert not b.claimed(2, 8) and not b.claimed(29, 8) and not b.claimed(10, 1) and not b.claimed(10, 15)


def row_text(b: Buffer, y: int, x0: int, x1: int) -> str:
    return "".join(b.get(x, y).ch for x in range(x0, x1))


def test_the_centre_is_plain_text():
    b = Buffer(40, 20)
    draw_ring(b, 3, 2, 25, 13, items_for([80, 14, 1, 4, 0.9]), "octant", ("80%", "claude"), radius=24)
    # the middle cell of a 25 x 13 box is (12, 6): the mockup's putC(xc, yc) and putC(xc, yc + 1)
    assert row_text(b, 8, 3 + 11, 3 + 14) == "80%"
    assert all(b.get(x, 8).fg == C["fg0"] and b.get(x, 8).bold for x in range(14, 17))
    assert row_text(b, 9, 3 + 9, 3 + 15) == "claude"
    assert all(b.get(x, 9).fg == C["fg2"] and not b.get(x, 9).bold for x in range(12, 18))
    assert row_text(b, 8, 3 + 6, 3 + 11).strip() == "" and row_text(b, 8, 3 + 14, 3 + 19).strip() == ""


def test_a_long_name_in_the_centre_is_cut_to_the_hole():
    b = Buffer(40, 20)
    draw_ring(b, 0, 0, 25, 13, [("a-very-long-harness-name", 1, C["fg1"])], "octant", ("100%", "a-very-long-harness-name"),
              radius=24)
    assert row_text(b, 7, 7, 18) == "a-very-lon…"          # 11 cells, as the mockup's trunc(name, 11)
    assert row_text(b, 6, 10, 14) == "100%"
    ring_only = Buffer(40, 20)
    draw_ring(ring_only, 0, 0, 25, 13, [("x", 1, C["fg1"])], "octant", ("", ""), radius=24)
    for y in range(13):
        for x in range(25):
            if ring_only.get(x, y).ch != " ":
                assert b.get(x, y) == ring_only.get(x, y)


def test_text_never_overwrites_the_ring_in_a_small_box():
    for w, h in [(6, 3), (8, 4), (10, 5), (14, 7)]:
        ring_only, b = Buffer(20, 10), Buffer(20, 10)
        draw_ring(ring_only, 0, 0, w, h, items_for([50, 50]), "octant", ("", ""))
        draw_ring(b, 0, 0, w, h, items_for([50, 50]), "octant", ("100%", "opencode"))
        for y in range(h):
            for x in range(w):
                if ring_only.get(x, y).ch != " ":
                    assert b.get(x, y) == ring_only.get(x, y), (w, h, x, y)


@pytest.mark.parametrize("items", [[], [("claude", 0, C["harness"]["claude"])],
                                   [("claude", 0, C["harness"]["claude"]), ("codex", 0, C["harness"]["codex"])]])
def test_empty_data_is_a_full_track_in_bg2_and_zero_percent(items):
    b = Buffer(30, 14)
    draw_ring(b, 0, 0, 26, 13, items, "octant", ("0%", ""))
    px = decode(b, "octant", 0, 0, 26, 13)
    assert set(px.values()) == {C["bg2"]}
    assert set(px) == annulus("octant", 26, 13)
    assert row_text(b, 6, 12, 14) == "0%" and b.get(12, 6).fg == C["fg0"] and b.get(12, 6).bold


def test_a_harness_outside_the_five_is_fg1():
    b = Buffer(30, 14)
    draw_ring(b, 0, 0, 26, 13, [("claude", 60, harness_color("claude")), ("aider", 40, harness_color("aider"))],
              "octant", ("60%", "claude"))
    assert set(decode(b, "octant", 0, 0, 26, 13).values()) == {C["claude"], C["fg1"]}


def test_draw_ring_is_clipped_by_the_buffer():
    b = Buffer(12, 6)
    draw_ring(b, -5, -3, 26, 13, items_for([80, 14, 1, 4, 0.9]), "octant", ("80%", "claude"))
    draw_ring(b, 8, 4, 26, 13, items_for([80, 14, 1, 4, 0.9]), "octant", ("80%", "claude"))


def test_the_ring_is_not_worked_out_again_for_the_same_values():
    import agentmon.tui.ring as ring
    ring.ring_pixels([61, 39], "octant", 26, 13)
    before = ring._ring.cache_info().misses
    for _ in range(3):
        draw_ring(Buffer(30, 14), 0, 0, 26, 13, items_for([61, 39]), "octant", ("61%", "claude"))
    assert ring._ring.cache_info().misses == before


# ── legend ──

@pytest.mark.parametrize("frac,want", [
    (0, "0%"), (0.004, "<1%"), (0.0099, "<1%"), (0.01, "1%"), (0.125, "13%"), (0.144, "14%"), (0.8, "80%"),
    (0.994, "99%"), (0.995, "100%"), (1, "100%"), (-0.2, "0%"), (float("nan"), "0%"),
])
def test_pct_str(frac, want):
    assert pct_str(frac) == want


def test_legend_rows():
    values = [80, 14, 1, 4, 0.9]
    b = Buffer(40, 20)
    draw_legend(b, 10, 3, 20, items_for(values), sum(values))
    for i, (name, pct) in enumerate(zip(HARNESSES, ["80%", "14%", "1%", "4%", "<1%"])):
        y = 3 + i * 2
        assert row_text(b, y, 10, 12) == "██" and b.get(10, y).fg == b.get(11, y).fg == C["harness"][name]
        assert row_text(b, y, 13, 13 + len(name)) == name
        assert row_text(b, y, 10, 30).endswith(" " + pct)
        on = i == 0                                 # the biggest share is the one named in the hole
        assert b.get(13, y).fg == (C["fg0"] if on else C["fg1"]) and b.get(13, y).bold == on
        assert b.get(29, y).fg == (C["fg0"] if on else C["fg2"]) and b.get(29, y).bold == on
        if i < 4:
            assert row_text(b, y + 1, 10, 30).strip() == ""


def test_legend_shows_five_at_most_and_shares_of_the_given_total():
    items = [(f"m{i}", 10, C["fg1"]) for i in range(7)]
    b = Buffer(40, 20)
    draw_legend(b, 0, 0, 20, items, 70)
    assert [row_text(b, y, 3, 5) for y in range(0, 14, 2)] == ["m0", "m1", "m2", "m3", "m4", "  ", "  "]
    assert row_text(b, 0, 0, 20).endswith(" 14%")


def test_legend_focus_can_be_given():
    b = Buffer(40, 20)
    draw_legend(b, 0, 0, 20, items_for([80, 14, 6]), 100, focus=2)
    assert not b.get(3, 0).bold and b.get(3, 0).fg == C["fg1"]
    assert b.get(3, 4).bold and b.get(3, 4).fg == C["fg0"] and b.get(19, 4).fg == C["fg0"]


def test_legend_cuts_a_long_name_and_keeps_the_share():
    b = Buffer(40, 20)
    draw_legend(b, 0, 0, 20, [("a-very-long-model-name", 3, C["fg1"])], 4)
    assert row_text(b, 0, 0, 20) == "██ a-very-lon…   75%"


def test_legend_with_no_total_shows_zero_percent_and_marks_no_row():
    b = Buffer(40, 20)
    draw_legend(b, 0, 0, 20, [("claude", 0, C["claude"])], 0)
    assert row_text(b, 0, 0, 20) == "██ claude         0%"
    assert not b.get(3, 0).bold and b.get(3, 0).fg == C["fg1"]


def test_legend_claims_its_rows_and_stays_in_its_width():
    b = Buffer(40, 20)
    draw_legend(b, 10, 3, 20, items_for([50, 30, 20]), 100)
    assert all(b.claimed(x, y) for x in range(10, 30) for y in range(3, 8))
    assert not b.claimed(9, 3) and not b.claimed(30, 3) and not b.claimed(10, 8) and not b.claimed(10, 2)
    for w in range(0, 12):
        n = Buffer(40, 20)
        draw_legend(n, 10, 3, w, items_for([50, 30, 20]), 100)
        assert all(n.get(x, y).ch == " " for y in range(20) for x in list(range(10)) + list(range(10 + w, 40))), w


def test_legend_with_no_items_draws_nothing():
    b = Buffer(40, 20)
    draw_legend(b, 0, 0, 20, [], 0)
    assert not any(b.claimed(x, y) for x in range(40) for y in range(20))


# ── scripts/ringsheet.py ──

def test_ringsheet_prints_the_21_rings_with_the_mockups_gaps(capsys):
    spec = importlib.util.spec_from_file_location("ringsheet", SHEET)
    sheet = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sheet)
    assert sheet.main(["--glyphs", "octant", "--width", "180", "--plain"]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    labels = [part.split("  ")[0].strip() for line in out.splitlines() for part in line.split("gaps ")[1:]]
    assert labels == [" ".join(map(str, g["gaps"])) for g in GOLDEN["octant"]]
    assert sheet.main(["--glyphs", "half", "--width", "60"]) == 0
    assert "\x1b[38;2;" in capsys.readouterr().out
