import importlib.util
from pathlib import Path

import pytest

from agentmon.tui.cells import Buffer
from agentmon.tui.hero import BLOCKS, LINES, DigitFlash, draw_hero, hero_size, hero_text
from agentmon.tui.palette import C, mix

ROOT = Path(__file__).resolve().parents[2]
INK_ROWS = 18  # pixel rows of a block glyph; the shadow adds one more


# ── the text ──

def test_hero_text():
    assert hero_text(48_712_000_000) == "48.71B" and hero_text(0) == "0"


# The bands of the mockup's odoFormat (index.html lines 727-733), each with both of its ends.
@pytest.mark.parametrize("tokens,want", [
    # under 10M: M, two decimals
    (1, "0.00M"), (9_999, "0.00M"), (10_000, "0.01M"), (450_000, "0.45M"), (999_999, "0.99M"),
    (1_000_000, "1.00M"), (9_120_000, "9.12M"), (9_999_999, "9.99M"),
    # from 10M: M, one decimal
    (10_000_000, "10.0M"), (91_200_000, "91.2M"), (99_960_000, "99.9M"), (99_999_999, "99.9M"),
    # from 100M: M, no decimals
    (100_000_000, "100M"), (912_400_000, "912M"), (999_500_000, "999M"), (999_999_999, "999M"),
    # from 1B: B, two decimals
    (1_000_000_000, "1.00B"), (4_870_000_000, "4.87B"), (9_999_999_999, "9.99B"),
    (10_000_000_000, "10.00B"), (48_719_999_999, "48.71B"), (99_999_999_999, "99.99B"),
    (115_800_000_000, "115.8B"), (999_999_999_999, "999.9B"), (1_000_000_000_000, "1.00T"),
    (1_200_000_000_000, "1.20T"), (500_000_000_000_000, "500.0T"),
    (123_456_000_000, "123.4B"),             # from 100B one decimal: four figures at most
    (-5, "0"), (None, "0"), (2_500_000.0, "2.50M"),
])
def test_hero_text_follows_the_mockups_bands(tokens, want):
    assert hero_text(tokens) == want


def test_hero_text_keeps_four_figures_so_the_big_font_fits():
    for tokens in (18_900_000_000, 115_800_000_000, 999_900_000_000, 1_200_000_000_000, 500_000_000_000_000):
        assert hero_size(hero_text(tokens), "blocks")[0] <= 74, hero_text(tokens)
    assert hero_size(hero_text(18_900_000_000), "blocks")[0] == 74
    assert hero_text(999_999_999_999) == "999.9B" and hero_text(99_960_000) == "99.9M"   # cut, never rounded up


def test_hero_text_has_no_thousands_unit():
    assert all(hero_text(n).endswith("M") for n in (1, 999, 1_000, 56_789, 999_999))


def test_every_character_of_a_hero_text_has_a_glyph_in_both_fonts():
    chars = set("".join(hero_text(n) for n in (0, 7, 5_678_901, 98_789_012, 345_678_901, 23_456_789_012, 10**13)))
    assert chars == set("0123456789.BMT")
    assert chars <= set(BLOCKS) and chars <= set(LINES)


# ── the block font ──

def pixel_grid(b: Buffer, w: int, h: int, x0: int = 0, y0: int = 0) -> list[list[str]]:
    """The colour of every half-block pixel in a w x h cell rectangle, as rows of ``2 * h``."""
    grid = []
    for cy in range(h):
        top, bot = [], []
        for cx in range(w):
            c = b.get(x0 + cx, y0 + cy)
            assert c.ch in " █▀▄", repr(c.ch)
            t, u = {" ": (c.bg, c.bg), "█": (c.fg, c.fg), "▀": (c.fg, c.bg), "▄": (c.bg, c.fg)}[c.ch]
            top.append(t)
            bot.append(u)
        grid += [top, bot]
    return grid


def is_ink(color: str) -> bool:
    return color not in (C["bg0"], C["bg2"])


def ink_dump(grid: list[list[str]]) -> list[str]:
    """The lit pixels as half-block text, shadow left out: what the shapes look like."""
    out = []
    for r in range(0, len(grid), 2):
        out.append("".join(
            "█" if is_ink(t) and is_ink(u) else "▀" if is_ink(t) else "▄" if is_ink(u) else " "
            for t, u in zip(grid[r], grid[r + 1])).rstrip())
    return out


def drawn(text: str, font: str = "blocks", flash=None, cols: int = 140, rows: int = 14):
    b = Buffer(cols, rows)
    w = draw_hero(b, 0, 0, text, font, flash)
    return b, w


# What mockups/v4/r6-fish/index.html draws: its BIG/HCW/HRW/HUGE code (lines 697-721) run under
# Node, the glyphs placed 14 apart (5 after the point) as drawOdometer does, lit pixels only.
MOCKUP_48_71B = [
    "███      ███  ▄██████████▄       ████████████     ▄███       ███████████▄",
    "███      ███  ███▀▀▀▀▀▀███       ▀▀▀▀▀▀▀▀▀███   ▄▄████       ███▀▀▀▀▀▀███",
    "███      ███  ███      ███              ▄▄██▀  ▀▀▀ ███       ███      ███",
    "███▄▄▄▄▄▄███  ▀██▄▄▄▄▄▄██▀             ▄██▀▀       ███       ███▄▄▄▄▄▄██▀",
    " ███████████   ██████████            ███           ███       ███████████",
    "         ███  ███      ███           ███           ███       ███      ███",
    "         ███  ███      ███           ███           ███       ███      ███",
    "         ███  ███▄▄▄▄▄▄███  ▄▄▄      ███        ▄▄▄███▄▄▄▄   ███▄▄▄▄▄▄███",
    "         ███  ▀██████████▀  ███      ███        ██████████   ███████████▀",
    "",
]
MOCKUP_0 = [
    "▄██████████▄",
    "████▀▀▀█████",
    "███      ███",
    "███      ███",
    "███      ███",
    "███      ███",
    "███▄   ▄▄███",
    "████▄▄▄█████",
    "▀██████████▀",
    "",
]
MOCKUP_MK = [
    "███▄   ▄▄███  ███    ▄▄██▀",
    "████▄▄▄█████  ███   ▄██▀▀",
    "███ ▀▀▀  ███  ███▄██▀",
    "███      ███  ████▀▀",
    "███      ███  ██████",
    "███      ███  ███ ███",
    "███      ███  ███   ▀██▄▄",
    "███      ███  ███    ▀▀██▄",
    "███      ███  ███      ███",
    "",
]


@pytest.mark.parametrize("text,want", [("48.71B", MOCKUP_48_71B), ("0", MOCKUP_0), ("MK", MOCKUP_MK)])
def test_block_shapes_are_the_mockups(text, want):
    b, w = drawn(text)
    assert ink_dump(pixel_grid(b, w, 10)) == want


def test_hero_blocks_unit_uses_accent_family():
    b = Buffer(120, 14); w = draw_hero(b, 0, 0, "48.71B", "blocks")
    uw = hero_size("B", "blocks")[0]
    fgs = {b.get(x, y).fg for y in range(14) for x in range(w - uw, w) if b.get(x, y).ch.strip()}
    digit_fgs = {b.get(x, y).fg for y in range(14) for x in range(0, uw) if b.get(x, y).ch.strip()}
    assert C["accent"] in fgs or any(f == mix(C["accent"], C["fg1"], t) for f in fgs for t in (0.25, 0.5))
    assert not (fgs & digit_fgs - {C["bg2"]})   # shading of the unit never reuses the digits' colours


def test_block_sizes():
    assert hero_size("0", "blocks") == (13, 10)          # 12 of glyph and 1 of shadow; 9 rows and the shadow's
    assert hero_size(".", "blocks") == (4, 10)
    assert hero_size("48.71B", "blocks") == (4 * 14 + 5 + 13, 10)
    assert hero_size("", "blocks")[0] == 0 and hero_size("", "lines")[0] == 0


@pytest.mark.parametrize("font", ["blocks", "lines"])
@pytest.mark.parametrize("text", ["0", "7", "48.71B", "912M", "91.2M", "0.45M", "1234.56B", ""])
def test_draw_returns_the_width_of_hero_size_and_stays_inside_it(text, font):
    w, h = hero_size(text, font)
    b = Buffer(w + 6, h + 4)
    assert draw_hero(b, 3, 2, text, font) == w
    for y in range(b.rows):
        for x in range(b.cols):
            inside = 3 <= x < 3 + w and 2 <= y < 2 + h
            if not inside:
                assert b.get(x, y).ch == " " and not b.claimed(x, y), (x, y)
    if text:  # the last column and the last row are in use: the size is not padded
        assert any(b.get(3 + w - 1, y).ch != " " for y in range(2, 2 + h))
        assert any(b.get(x, 2 + h - 1).ch != " " for x in range(3, 3 + w))


def test_block_digits_shade_from_fg0_down_toward_fg1():
    b, w = drawn("8")
    grid = pixel_grid(b, w, 10)
    for py in range(INK_ROWS):
        inks = {c for c in grid[py] if is_ink(c)}
        assert inks == {mix(C["fg0"], C["fg1"], 0.55 * py / (INK_ROWS - 1))}, py
    assert C["fg0"] in grid[0] and mix(C["fg0"], C["fg1"], 0.55) in grid[INK_ROWS - 1]
    assert not any(is_ink(c) for c in grid[INK_ROWS])     # under the glyph: shadow only


def test_block_unit_shades_from_accent_toward_the_ground():
    b, w = drawn("B")
    grid = pixel_grid(b, w, 10)
    for py in range(INK_ROWS):
        inks = {c for c in grid[py] if is_ink(c)}
        assert inks == {mix(C["accent"], C["bg0"], 0.28 * py / (INK_ROWS - 1))}, py


def test_block_shadow_is_bg2_one_pixel_down_and_right():
    b, w = drawn("48.71B")
    grid = pixel_grid(b, w, 10)
    shadows = 0
    for py, line in enumerate(grid):
        for px, c in enumerate(line):
            if is_ink(c):
                continue
            lit_up_left = px > 0 and py > 0 and is_ink(grid[py - 1][px - 1])
            assert (c == C["bg2"]) == lit_up_left, (px, py)
            shadows += lit_up_left
    assert shadows > 100


def test_block_cells_keep_the_background_where_a_pixel_is_empty():
    b = Buffer(20, 12)
    b.fill(0, 0, 20, 12, C["bg1"])
    draw_hero(b, 0, 0, "1", "blocks")
    colors = {c for line in pixel_grid(b, 13, 10) for c in line}
    assert C["bg1"] in colors and C["bg2"] in colors and C["bg0"] not in colors


def test_hero_claims_its_whole_block():
    """The number stays clean: the water passes behind the block, counters of an 8 included."""
    for font in ("blocks", "lines"):
        w, h = hero_size("48.71B", font)
        b = Buffer(w + 4, h + 4)
        draw_hero(b, 2, 2, "48.71B", font)
        assert all(b.claimed(x, y) for y in range(2, 2 + h) for x in range(2, 2 + w)), font


def test_hero_is_clipped_by_the_buffer():
    for font in ("blocks", "lines"):
        b = Buffer(20, 4)
        assert draw_hero(b, -5, -1, "48.71B", font) == hero_size("48.71B", font)[0]
        assert any(b.get(x, y).ch != " " for y in range(4) for x in range(20))
        draw_hero(b, 500, 500, "48.71B", font)


def test_unknown_characters_take_no_room():
    assert hero_size("4x8", "blocks") == hero_size("48", "blocks")
    assert hero_size("4x8", "lines") == hero_size("48", "lines")
    b, w = drawn("4x8")
    c, _ = drawn("48")
    assert ink_dump(pixel_grid(b, w, 10)) == ink_dump(pixel_grid(c, w, 10))


# ── the brightening of a changed digit ──

def glyph_inks(b: Buffer, x0: int, w: int = 12) -> set[str]:
    grid = pixel_grid(b, w, 9, x0)
    return {c for line in grid for c in line if is_ink(c)}


def test_flash_brightens_only_its_own_digit():
    still, _ = drawn("48.71B")
    lit, _ = drawn("48.71B", flash=[0.0, 1.0, 0.0, 0.0, 0.0, 0.0])
    assert glyph_inks(lit, 14) == {C["fg0"]}                       # the 8, at full brightness
    assert glyph_inks(lit, 0) == glyph_inks(still, 0) and len(glyph_inks(still, 0)) > 10
    assert ink_dump(pixel_grid(lit, 74, 10)) == ink_dump(pixel_grid(still, 74, 10))  # nothing moves


def test_flash_fades_back_in_between():
    still, _ = drawn("8")
    half, _ = drawn("8", flash=[0.5])
    bottom = lambda b: pixel_grid(b, 13, 10)[INK_ROWS - 1][5]  # noqa: E731
    r = lambda h: int(h[1:3], 16)  # noqa: E731
    assert r(bottom(still)) < r(bottom(half)) < r(C["fg0"])


def test_flash_leaves_the_point_and_the_unit_alone():
    still, w = drawn("4.1B")
    lit, _ = drawn("4.1B", flash=[0.0, 1.0, 1.0, 1.0])
    for x0, gw in ((14, 3), (w - 13, 12)):
        assert glyph_inks(lit, x0, gw) == glyph_inks(still, x0, gw) and glyph_inks(still, x0, gw)
    assert glyph_inks(lit, 19) == {C["fg0"]}                       # the 1 between them does light up


def test_flash_list_may_be_short_or_long():
    still, w = drawn("48")
    for flash in ([], [0.0], [0.0, 0.0, 1.0, 1.0]):
        b, _ = drawn("48", flash=flash)
        assert pixel_grid(b, w, 10) == pixel_grid(still, w, 10)


def test_digit_flash_only_changed():
    f = DigitFlash(); f.update("48.71B", 0.0)
    v = f.update("48.72B", 1.0)
    assert v[4] == pytest.approx(1.0) and v[0] == 0
    assert f.update("48.72B", 1.2)[4] == 0


def test_digit_flash_is_still_at_the_start_and_after_180ms():
    f = DigitFlash()
    assert f.update("48.71B", 5.0) == [0.0] * 6
    f.update("48.72B", 6.0)
    assert f.update("48.72B", 6.18) == pytest.approx([0.0] * 6, abs=1e-9)
    assert f.update("48.72B", 99.0) == [0.0] * 6


def test_digit_flash_eases_out():
    f = DigitFlash(); f.update("1.00M", 0.0); f.update("1.01M", 10.0)
    seen = [f.update("1.01M", 10.0 + ms / 1000)[3] for ms in (0, 45, 90, 135, 180)]
    assert seen == sorted(seen, reverse=True) and seen[0] == pytest.approx(1.0) and seen[-1] == pytest.approx(0.0)
    assert seen[2] == pytest.approx(0.125)                 # 1 - (1 - (1 - p)^3) at half time
    assert seen[0] - seen[1] > seen[3] - seen[4]           # fast first, then settling


def test_digit_flash_every_changed_character():
    f = DigitFlash(); f.update("48.99B", 0.0)
    v = f.update("49.00B", 1.0)
    assert [x > 0 for x in v] == [False, True, False, True, True, False]


def test_digit_flash_a_new_length_or_key_starts_still():
    f = DigitFlash(); f.update("999M", 0.0)
    assert f.update("1.00B", 1.0) == [0.0] * 5              # the number was laid out anew: no flash
    f.update("1.00B", 2.0, key="all")
    assert f.update("7.31B", 3.0, key="claude") == [0.0] * 5  # another filter, another number
    assert f.update("7.32B", 4.0, key="claude")[3] == pytest.approx(1.0)


# ── the line font ──

@pytest.fixture(scope="module")
def glyphcheck():
    spec = importlib.util.spec_from_file_location("glyphcheck", ROOT / "scripts" / "glyphcheck.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def text_rows(b: Buffer, w: int, h: int) -> list[str]:
    return ["".join(b.get(x, y).ch for x in range(w)) for y in range(h)]


def test_hero_lines_font_three_rows():
    assert hero_size("48.71B", "lines")[1] == 3


def test_line_font_is_the_one_glyphcheck_prints(glyphcheck):
    for ch, rows in glyphcheck.LINES.items():
        assert list(LINES[ch]) == rows, ch
    b, w = drawn("48.71B", "lines")
    assert w == 21
    assert text_rows(b, w, 3) == glyphcheck.big_lines("48.71B")


def test_line_glyphs_are_three_rows_of_one_width():
    for ch, rows in LINES.items():
        assert len(rows) == 3 and len({len(r) for r in rows}) == 1, ch
        assert len(rows[0]) == (1 if ch == "." else 3), ch


def test_line_font_digits_fg0_unit_accent():
    b, w = drawn("91.2M", "lines")
    uw = hero_size("M", "lines")[0]
    unit = {b.get(x, y).fg for y in range(3) for x in range(w - uw, w) if b.get(x, y).ch.strip()}
    rest = {b.get(x, y).fg for y in range(3) for x in range(w - uw) if b.get(x, y).ch.strip()}
    assert unit == {C["accent"]} and rest == {C["fg0"]}
    assert not any(b.get(x, y).bold for y in range(3) for x in range(w))


def test_line_font_keeps_the_background():
    b = Buffer(30, 3)
    b.fill(0, 0, 30, 3, C["bg1"])
    draw_hero(b, 0, 0, "48.71B", "lines", [1.0] * 6)
    assert {b.get(x, y).bg for y in range(3) for x in range(30)} == {C["bg1"]}
