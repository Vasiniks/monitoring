"""Drawing the aquarium into the water layer: only in open water, only the rows that changed, in time.

Only made-up data: three sessions, and the demo dashboard as the data layer.
"""

from __future__ import annotations

import time

import pytest
from conftest import demo_frame_180x52

from agentmon.tui.cells import Buffer
from agentmon.tui.glyphs import GLYPH_SETS, mosaic_char
from agentmon.tui.palette import C, HARNESS, mix
from agentmon.tui.water import World, draw_water, ground_colors
from agentmon.tui.water.render import BUBBLE, MINNOW, SPRITES, SpriteCache, fish_sprite, shape_sprite

LIVE3 = [
    {"uid": "s-claude", "harness": "claude", "tokens": 1e6},
    {"uid": "s-opencode", "harness": "opencode", "tokens": 8e6},
    {"uid": "s-codex", "harness": "codex", "tokens": 33e6},
]


def tank(gs: str = "octant", cols: int = 180, rows: int = 52) -> tuple[World, list[list[bool]]]:
    """A world whose water is open from row 2 to the row above the key bar, warmed up."""
    mask = [[2 <= y < rows - 1] * cols for y in range(rows)]
    w = World(cols, rows, gs)
    w.set_open(mask); w.sync_sessions(LIVE3, {}); w.set_rate(5e6); w.warm(3)
    return w, mask


def drawn(buf: Buffer) -> dict[tuple[int, int], tuple[str, str, str]]:
    out = {}
    for y in range(buf.rows):
        for x in range(buf.cols):
            c = buf.get(x, y)
            if c.ch != " ":
                out[x, y] = (c.ch, c.fg, c.bg)
    return out


def pixels(sprite) -> set[tuple[int, int]]:
    """An octant sprite's lit pixels, from the corner of the cell its fish or shape is placed in."""
    return {(x * 2 + i % 2, y * 4 + i // 2) for x, y, bits, _ in sprite[0] for i in range(8) if bits >> i & 1}


def holes(p: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """Unlit pixels with a lit one on all four sides."""
    xs, ys = [x for x, _ in p], [y for _, y in p]
    return [(x, y) for x in range(min(xs) + 1, max(xs)) for y in range(min(ys) + 1, max(ys)) if (x, y) not in p
            and all(n in p for n in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))]


# ── the brief's tests ──

def test_water_never_writes_claimed_cells():
    data = Buffer(180, 52); data.fill(0, 0, 180, 30, C["bg1"])
    w = World(180, 52, "octant"); w.set_open(data.open_mask()); w.sync_sessions(LIVE3, {}); w.warm(6)
    water = Buffer(180, 52); draw_water(water, w, data.open_mask(), "octant")
    assert all(water.get(x, y).ch == " " for y in range(30) for x in range(180))
    assert any(water.get(x, y).ch != " " for y in range(30, 52) for x in range(180))     # and it does draw


def test_frame_budget():
    data = demo_frame_180x52(); w = World(180, 52, "octant"); w.set_open(data.open_mask())
    w.sync_sessions(LIVE3, {}); w.warm(2); water = Buffer(180, 52)
    t0 = time.perf_counter()
    for _ in range(60):
        w.step(1 / 15); draw_water(water, w, data.open_mask(), "octant")
    assert (time.perf_counter() - t0) / 60 < 0.012   # 12 ms per frame on CI hardware; NOTES targets 2–4 ms


# ── the water itself ──

def test_the_water_is_a_gradient_down_the_screen():
    ground = ground_colors(52)
    assert ground[0] == ground[2] == C["water"] and ground[46] == ground[51] == C["bg0"]
    assert ground[24] == mix(C["water"], C["bg0"], 0.5)                  # smooth((24 - 2) / 44) is a half
    assert ground_colors(52, 0.66)[2] == mix(C["water"], C["bg0"], 0.66) and ground_colors(3) == [C["water"]] * 3
    w, mask = tank()
    water = Buffer(180, 52)
    assert draw_water(water, w, mask, "octant") == set(range(52))        # the first frame is every row
    cells = drawn(water)
    assert all(water.get(x, y).bg == ground[y] for y in range(52) for x in range(180) if (x, y) not in cells)


def test_what_swims_has_its_colour_dimmed_toward_the_water():
    w, mask = tank()
    water = Buffer(180, 52); draw_water(water, w, mask, "octant")
    cells, ground = drawn(water), ground_colors(52)
    assert len(cells) > 60 and all(2 <= y < 51 for _, y in cells)
    tokens = {f.color for f in w.fish} | {C["fish"], C["bubble"]}
    shades = {(tok, y): {mix(ground[y], tok, a / 40) for a in range(1, 41)} for tok in tokens for y in range(52)}
    for (x, y), (ch, fg, bg) in cells.items():
        assert any(fg in shades[tok, y] for tok in tokens), (x, y, fg)   # a token toward that row's water
        assert bg == ground[y] or any(bg in shades[tok, y] for tok in tokens)
    assert {f.color for f in w.fish} == {HARNESS[h] for h in ("claude", "opencode", "codex")}
    for f in w.fish:                                                     # each fish is there, in its harness colour
        near = [fg for (x, y), (ch, fg, bg) in cells.items() if abs(x - f.x / 2) < 12 and abs(y - f.y / 4) < 4]
        assert any(fg in shades[f.color, int(f.y // 4)] for fg in near), f.uid


def test_only_changed_rows_are_reported():
    w, mask = tank()
    water = Buffer(180, 52)
    draw_water(water, w, mask, "octant")
    assert draw_water(water, w, mask, "octant") == set()                 # nothing moved: nothing to repaint
    before = Buffer(180, 52); draw_water(before, w, mask, "octant")
    w.step(1 / 15)
    rows = draw_water(water, w, mask, "octant")
    assert rows and rows == water.changed_rows(before) and len(rows) < 40
    fresh = Buffer(180, 52); draw_water(fresh, w, mask, "octant")        # and the buffer is what a first draw gives
    assert water.changed_rows(fresh) == set()


def test_a_closed_cell_is_given_back():
    w, mask = tank()
    water = Buffer(180, 52); draw_water(water, w, mask, "octant")
    f = w.fish[0]
    shut = [[mask[y][x] and not (abs(x - f.x / 2) < 14 and abs(y - f.y / 4) < 5) for x in range(180)] for y in range(52)]
    rows = draw_water(water, w, shut, "octant")
    assert rows and all(water.get(x, y).ch == " " for y in range(52) for x in range(180) if not shut[y][x])


def test_help_dims_the_water():
    w, mask = tank()
    water = Buffer(180, 52); draw_water(water, w, mask, "octant")
    lit = drawn(water)
    assert draw_water(water, w, mask, "octant", dim=0.66) == set(range(52))
    dim, ground = drawn(water), ground_colors(52, 0.66)
    assert dim.keys() == lit.keys() and water.get(0, 2).bg == ground[2] == mix(C["water"], C["bg0"], 0.66)
    assert all(dim[k][0] == lit[k][0] and dim[k][1] == mix(lit[k][1], C["bg0"], 0.66) for k in lit)


@pytest.mark.parametrize("gs", list(GLYPH_SETS))
def test_every_glyph_set_draws_with_its_own_characters(gs):
    w, mask = tank(gs)
    water = Buffer(180, 52); draw_water(water, w, mask, gs)
    cells = drawn(water)
    sx, sy = GLYPH_SETS[gs]
    own = {mosaic_char(gs, b) for b in range(1, 1 << (sx * sy))}
    assert len(cells) > 40 and {ch for ch, _, _ in cells.values()} <= own
    for f in w.fish:                                                     # a fish is as many columns long in every set
        xs = [x for (x, y), (ch, fg, bg) in cells.items()
              if abs(x - f.x / 2) < 14 and abs(y - f.y / 4) < 3 and fg.upper() != C["fish"]]
        assert xs and max(xs) - min(xs) + 1 <= 0.5 * f.draw_length + 6, f.uid


def test_drawing_is_the_same_for_the_same_water():
    a, mask = tank()
    b, _ = tank()
    wa, wb = Buffer(180, 52), Buffer(180, 52)
    for _ in range(20):
        a.step(1 / 15); b.step(1 / 15)
        draw_water(wa, a, mask, "octant")
    draw_water(wb, b, mask, "octant")                                    # 20 frames, or only the last one
    assert wa.changed_rows(wb) == set()


# ── sprites ──

def test_sprites_are_kept_per_glyph_set():
    cache = SpriteCache()
    a = fish_sprite(cache, "round", 24.0, 3, 0, 4, 0, 1, 2, "octant")
    assert fish_sprite(cache, "round", 24.0, 3, 0, 4, 0, 1, 2, "octant") is a and len(cache) == 1
    b = fish_sprite(cache, "round", 24.0, 3, 0, 4, 0, 1, 2, "half")
    assert b is not a and len(cache) == 2
    cells, total = a
    assert total == sum(n for _, _, _, n in cells)
    assert all(bits.bit_count() == n and 0 < bits < 256 for _, _, bits, n in cells)
    assert 10 <= max(x for x, _, _, _ in cells) - min(x for x, _, _, _ in cells) + 1 <= 14    # 24 units: 12 columns
    assert all(0 < bits < 4 for _, _, bits, _ in b[0])                   # a half block has two pixels
    assert SPRITES is not cache and isinstance(SPRITES, SpriteCache)


def test_a_fish_has_an_eye_and_turns_through_a_short_view():
    cache = SpriteCache()
    right = pixels(fish_sprite(cache, "round", 30.0, 0, 0, 4, 0, 0, 0, "octant"))
    left = pixels(fish_sprite(cache, "round", 30.0, 0, 16, 4, 0, 0, 0, "octant"))
    head_on = pixels(fish_sprite(cache, "round", 30.0, 0, 8, 4, 0, 0, 0, "octant"))

    def width(p) -> int:
        return max(x for x, _ in p) - min(x for x, _ in p) + 1

    assert 26 <= width(right) <= 32 and 26 <= width(left) <= 32 and width(head_on) <= 0.45 * width(right)
    assert -min(x for x, _ in right) > max(x for x, _ in right)          # the tail is the long end: behind a fish facing right
    assert max(x for x, _ in left) > -min(x for x, _ in left)
    assert any(x > 0 for x, _ in holes(right))                           # the eye and the gill: in the head
    assert any(x < 0 for x, _ in holes(left))
    small = pixels(fish_sprite(cache, "round", 10.0, 0, 0, 4, 0, 0, 0, "octant"))
    assert not holes(small)                                              # too small for an eye
    quad = fish_sprite(cache, "round", 30.0, 0, 0, 4, 0, 0, 0, "quadrant")
    assert quad[1] > sum(n for _, _, _, n in fish_sprite(cache, "round", 30.0, 0, 0, 4, 0, 0, 0, "half")[0])


def test_the_school_and_the_bubbles_are_the_mockups_sprites():
    assert MINNOW[1]["a"] == ["#...###..", "##.###.#.", ".########", "##.#####.", "#...###.."]
    assert MINNOW[0]["t"] == [".#.", "###", ".#."] and BUBBLE[2] == [".##.", "#..#", "#..#", ".##."]
    cache = SpriteCache()
    cells, total = shape_sprite(cache, ("bubble", 1), BUBBLE[1], False, 0, 0, "octant")
    assert total == 4 and cells == ((0, 0, 0b100110, 3), (1, 0, 0b000100, 1))   # .#. / #.# / .#. from the cell's corner
    a = shape_sprite(cache, ("minnow", 1, "a"), MINNOW[1]["a"], False, 0, 0, "octant")
    b = shape_sprite(cache, ("minnow", 1, "a"), MINNOW[1]["a"], True, 0, 0, "octant")
    assert a[1] == b[1] == sum(row.count("#") for row in MINNOW[1]["a"]) and a is not b
    assert {(8 - x, y) for x, y in pixels(a)} == pixels(b)               # flipped: the mirror image
    moved = shape_sprite(cache, ("minnow", 1, "a"), MINNOW[1]["a"], False, 1, 3, "octant")
    assert {(x + 1, y + 3) for x, y in pixels(a)} == pixels(moved)       # a pixel on: the same shape in other cells
