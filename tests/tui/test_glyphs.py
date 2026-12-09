import importlib.util
import itertools
import re
import tomllib
import unicodedata
from pathlib import Path

import pytest
from rich.cells import get_character_cell_size

from agentmon import config
from agentmon.tui.cells import Buffer
from agentmon.tui.glyphs import GLYPH_SETS, PixelCanvas, detect_glyphs, detect_hero_font, mosaic_char
from agentmon.tui.palette import C

ROOT = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*m")

# The octant patterns Unicode encodes outside U+1CD00..U+1CDE5 (`old` in mockups/v4/r6-fish/index.html).
OCTANT_ELSEWHERE = {
    0: 0x20, 255: 0x2588, 5: 0x2598, 10: 0x259D, 15: 0x2580, 80: 0x2596, 85: 0x258C, 90: 0x259E, 95: 0x259B,
    160: 0x2597, 165: 0x259A, 170: 0x2590, 175: 0x259C, 240: 0x2584, 245: 0x2599, 250: 0x259F, 1: 0x1CEA8,
    2: 0x1CEAB, 3: 0x1FB82, 63: 0x1FB85, 64: 0x1CEA3, 128: 0x1CEA0, 192: 0x2582, 252: 0x2586, 20: 0x1FBE6,
    40: 0x1FBE7,
}


def patterns(gs: str) -> range:
    px, py = GLYPH_SETS[gs]
    return range(1 << (px * py))


# ── detection ──

@pytest.mark.parametrize("env,plat,expect", [
    ({"TERM_PROGRAM": "ghostty"}, "darwin", "octant"),
    ({"TERM": "xterm-kitty"}, "linux", "octant"),
    ({"TERM_PROGRAM": "Apple_Terminal"}, "darwin", "half"),
    ({}, "win32", "half"),                                   # legacy console
    ({"WT_SESSION": "x"}, "win32", "sextant"),
    ({"TERM_PROGRAM": "iTerm.app"}, "darwin", "sextant"),
    ({"TERM_PROGRAM": "ghostty", "AGENTMON_GLYPHS": "quadrant"}, "darwin", "quadrant"),
])
def test_detect_glyphs(env, plat, expect):
    assert detect_glyphs(env, plat, "utf-8") == expect


def test_detect_glyphs_config_wins_and_ascii_encoding():
    assert detect_glyphs({"TERM_PROGRAM": "ghostty"}, "darwin", "utf-8", cfg_value="half") == "half"
    assert detect_glyphs({"TERM_PROGRAM": "ghostty"}, "darwin", "ascii") == "half"


@pytest.mark.parametrize("env,expect", [
    ({"TERM": "xterm-256color", "VTE_VERSION": "7800"}, "octant"),    # VTE reports a plain xterm TERM
    ({"TERM": "xterm-256color", "VTE_VERSION": "8002"}, "octant"),
    ({"TERM": "xterm-256color", "VTE_VERSION": "7600"}, "half"),      # a VTE too old for octants
    ({"TERM": "xterm-256color", "VTE_VERSION": "soon"}, "half"),
    ({"TERM": "xterm-256color"}, "half"),                             # xterm itself
    ({"TERM": "xterm-256color", "KITTY_WINDOW_ID": "3"}, "octant"),
    ({"TERM": "xterm-256color", "TERM_PROGRAM": "WezTerm"}, "octant"),
    ({"TERM": "xterm-256color", "TERM_PROGRAM": "rio"}, "octant"),
    ({"TERM": "xterm-256color", "TERM_PROGRAM": "vscode"}, "sextant"),
    ({"TERM": "foot"}, "octant"),
    ({"TERM": "foot-extra"}, "octant"),
    ({"TERM": "rxvt-unicode-256color"}, "half"),
    ({"TERM": "rxvt-unicode-256color", "VTE_VERSION": "7800"}, "half"),   # rule 3 stays ahead of rule 4
    ({"TERM_PROGRAM": "Apple_Terminal", "KITTY_WINDOW_ID": "1"}, "half"),
    ({"TERM": "screen-256color"}, "sextant"),
    ({}, "sextant"),
])
def test_detect_glyphs_octant_terminals_before_plain_xterm(env, expect):
    assert detect_glyphs(env, "linux", "UTF-8") == expect


def test_detect_glyphs_override_order():
    ghostty = {"TERM_PROGRAM": "ghostty"}
    assert detect_glyphs({**ghostty, "AGENTMON_GLYPHS": "half"}, "darwin", "utf-8", cfg_value="sextant") == "sextant"
    assert detect_glyphs({**ghostty, "AGENTMON_GLYPHS": " Sextant "}, "darwin", "utf-8") == "sextant"
    assert detect_glyphs({**ghostty, "AGENTMON_GLYPHS": "unicode"}, "darwin", "utf-8") == "octant"   # not a set
    assert detect_glyphs(ghostty, "darwin", "utf-8", cfg_value="braille") == "octant"                # not a set
    assert detect_glyphs({"AGENTMON_GLYPHS": "octant"}, "win32", "cp1252") == "octant"   # an override beats rule 3
    assert detect_glyphs({}, "win32", "utf-8", cfg_value="octant") == "octant"
    assert detect_glyphs(ghostty, "darwin", None) == "half"                              # encoding unknown


def test_hero_font():
    assert detect_hero_font({"TERM_PROGRAM": "Apple_Terminal"}, "darwin") == "lines"
    assert detect_hero_font({}, "linux") == "blocks"


def test_hero_font_override_wins_both_ways():
    terminal_app = {"TERM_PROGRAM": "Apple_Terminal"}
    assert detect_hero_font({"TERM_PROGRAM": "ghostty", "AGENTMON_HERO": "lines"}, "darwin") == "lines"
    assert detect_hero_font({"TERM_PROGRAM": "ghostty", "AGENTMON_HERO": "blocks"}, "darwin") == "blocks"
    assert detect_hero_font({**terminal_app, "AGENTMON_HERO": "blocks"}, "darwin") == "blocks"
    assert detect_hero_font({"AGENTMON_HERO": "lines"}, "win32") == "lines"
    for other in ("", "auto", "big", "Lines"):                      # not a font: detection decides
        assert detect_hero_font({**terminal_app, "AGENTMON_HERO": other}, "darwin") == "lines"
        assert detect_hero_font({"TERM_PROGRAM": "ghostty", "AGENTMON_HERO": other}, "darwin") == "blocks"


def test_hero_font_legacy_console_keeps_blocks():
    # its fonts hold the block characters but not the heavy box drawing of the line digits
    assert detect_hero_font({}, "win32") == "blocks"
    assert detect_glyphs({}, "win32", "utf-8") == "half"
    assert detect_hero_font({"WT_SESSION": "x"}, "win32") == "blocks"
    assert detect_hero_font({"ConEmuANSI": "ON"}, "win32") == "blocks"
    assert detect_hero_font({"TERM": "xterm-256color"}, "win32") == "blocks"


# ── tables ──

def test_glyph_sets():
    assert GLYPH_SETS == {"octant": (2, 4), "sextant": (2, 3), "quadrant": (2, 2), "half": (1, 2)}


def test_mosaic_chars_known():
    assert mosaic_char("half", 0b01) == "▀" and mosaic_char("half", 0b11) == "█"
    assert mosaic_char("quadrant", 0b1111) == "█" and mosaic_char("quadrant", 0b0001) == "▘"
    assert mosaic_char("octant", 0) == " " and mosaic_char("octant", 0xFF) == "█"
    assert mosaic_char("octant", 0b00001111) == "▀"          # top two rows
    assert all(len(mosaic_char("octant", b)) == 1 for b in range(256))
    assert all(len(mosaic_char("sextant", b)) == 1 for b in range(64))


def test_bit_order_is_row_major_from_top_left():
    assert [mosaic_char("half", b) for b in range(4)] == [" ", "▀", "▄", "█"]
    assert "".join(mosaic_char("quadrant", b) for b in range(16)) == " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
    for gs in ("sextant", "octant"):
        px, py = GLYPH_SETS[gs]
        left = sum(1 << (r * px) for r in range(py))
        assert mosaic_char(gs, left) == "▌" and mosaic_char(gs, left << 1) == "▐"
    assert mosaic_char("octant", 0b11110000) == "▄"
    assert mosaic_char("octant", 0b00000101) == "▘" and mosaic_char("octant", 0b10100000) == "▗"


@pytest.mark.parametrize("gs", list(GLYPH_SETS))
def test_every_pattern_has_its_own_one_cell_character(gs):
    chars = [mosaic_char(gs, b) for b in patterns(gs)]
    assert len(set(chars)) == len(chars)
    assert all(get_character_cell_size(ch) == 1 for ch in chars)
    b = Buffer(1, 1)
    for ch in chars:                    # the buffer keeps each one as it is
        b.set(0, 0, ch)
        assert b.get(0, 0).ch == ch


def test_octant_table_follows_the_mockup_rule():
    block = iter(range(0x1CD00, 0x1CDE6))
    for bits in range(256):
        want = OCTANT_ELSEWHERE[bits] if bits in OCTANT_ELSEWHERE else next(block)
        assert ord(mosaic_char("octant", bits)) == want, bits
    assert next(block, None) is None    # all 230 characters of the block are used


def test_sextant_table_matches_unicode_names():
    for bits in range(1, 63):
        if bits in (0b010101, 0b101010):
            continue
        digits = "".join(str(i + 1) for i in range(6) if bits >> i & 1)
        assert unicodedata.name(mosaic_char("sextant", bits)) == f"BLOCK SEXTANT-{digits}"
    assert [mosaic_char("sextant", b) for b in (0, 0b010101, 0b101010, 63)] == [" ", "▌", "▐", "█"]


@pytest.mark.skipif(tuple(map(int, unicodedata.unidata_version.split("."))) < (16, 0, 0),
                    reason="octants are in Unicode 16; this Python's unicodedata is older")
def test_octant_table_matches_unicode_names():
    for bits in range(256):
        if bits in OCTANT_ELSEWHERE:
            continue
        digits = "".join(str(i + 1) for i in range(8) if bits >> i & 1)
        assert unicodedata.name(mosaic_char("octant", bits)) == f"BLOCK OCTANT-{digits}"


# ── pixel canvas ──

def test_pixel_canvas_two_colours_per_cell():
    b = Buffer(2, 1); pc = PixelCanvas(2, 1, "half")
    pc.set(0, 0, "#FF0000"); pc.set(1, 1, "#00FF00")
    pc.blit(b, 0, 0, lambda x, y: "#000000")
    assert (b.get(0, 0).ch, b.get(0, 0).fg) == ("▀", "#FF0000")
    assert (b.get(1, 0).ch, b.get(1, 0).fg) == ("▄", "#00FF00")


@pytest.mark.parametrize("gs", list(GLYPH_SETS))
def test_pixel_canvas_size(gs):
    px, py = GLYPH_SETS[gs]
    pc = PixelCanvas(7, 3, gs)
    assert (pc.cols, pc.rows, pc.gs) == (7, 3, gs)
    assert (pc.px_w, pc.px_h) == (7 * px, 3 * py)


@pytest.mark.parametrize("gs", list(GLYPH_SETS))
def test_pixel_canvas_every_pattern_round_trips(gs):
    px, py = GLYPH_SETS[gs]
    n = len(patterns(gs))
    b = Buffer(n, 1)
    pc = PixelCanvas(n, 1, gs)
    for bits in range(n):
        for i in range(px * py):
            if bits >> i & 1:
                pc.set(bits * px + i % px, i // px, C["fish"])
    pc.blit(b, 0, 0, lambda x, y: C["water"])
    assert b.get(0, 0) == Buffer(1, 1).get(0, 0)        # pattern 0: no pixels, nothing written
    for bits in range(1, n):
        assert b.get(bits, 0) == (mosaic_char(gs, bits), C["fish"], C["water"], False)


def test_pixel_canvas_last_write_wins_and_edges_are_ignored():
    b = Buffer(1, 1)
    pc = PixelCanvas(1, 1, "quadrant")
    pc.set(0, 0, C["claude"])
    pc.set(0, 0, C["codex"])
    for x, y in ((-1, 0), (0, -1), (2, 0), (0, 2), (-1, -1), (2, 2)):
        pc.set(x, y, C["over"])
    pc.blit(b, 0, 0, lambda x, y: C["bg0"])
    assert b.get(0, 0) == ("▘", C["codex"], C["bg0"], False)


def test_pixel_canvas_most_common_colour_is_the_foreground():
    b = Buffer(1, 1)
    pc = PixelCanvas(1, 1, "octant")
    for x, y in ((0, 0), (1, 0), (0, 1)):
        pc.set(x, y, C["claude"])
    for x, y in ((1, 1), (0, 2), (1, 2), (0, 3), (1, 3)):
        pc.set(x, y, C["opencode"])
    pc.blit(b, 0, 0, lambda x, y: C["water"])
    # the three claude pixels give way: the cell shows only the bottom five
    assert b.get(0, 0) == (mosaic_char("octant", 0b11111000), C["opencode"], C["water"], False)


def test_pixel_canvas_tie_goes_to_the_colour_met_first():
    b = Buffer(2, 1)
    pc = PixelCanvas(2, 1, "quadrant")
    pc.set(1, 1, C["codex"]); pc.set(0, 0, C["muse"])                 # written second, met first
    pc.set(2, 0, C["codex"]); pc.set(3, 0, C["muse"]); pc.set(2, 1, C["muse"]); pc.set(3, 1, C["codex"])
    pc.blit(b, 0, 0, lambda x, y: C["bg0"])
    assert (b.get(0, 0).ch, b.get(0, 0).fg) == ("▘", C["muse"])
    assert (b.get(1, 0).ch, b.get(1, 0).fg) == ("▚", C["codex"])


def test_pixel_canvas_full_cell_and_three_colours():
    b = Buffer(2, 1)
    pc = PixelCanvas(2, 1, "sextant")
    for y in range(3):
        for x in range(2):
            pc.set(x, y, C["gemini"])
    colours = [C["claude"], C["codex"], C["codex"], C["muse"], C["codex"], C["claude"]]
    for i, col in enumerate(colours):
        pc.set(2 + i % 2, i // 2, col)
    pc.blit(b, 0, 0, lambda x, y: C["bg1"])
    assert b.get(0, 0) == ("█", C["gemini"], C["bg1"], False)
    assert b.get(1, 0) == (mosaic_char("sextant", 0b010110), C["codex"], C["bg1"], False)


def test_pixel_canvas_blit_offset_background_and_untouched_cells():
    b = Buffer(6, 4)
    b.put(0, 0, "ab", C["fg0"], C["bg1"])
    pc = PixelCanvas(3, 2, "half")
    pc.set(0, 0, C["fish"])             # canvas cell (0, 0) -> buffer (2, 1)
    pc.set(2, 3, C["bubble"])           # canvas cell (2, 1) -> buffer (4, 2)
    asked = []

    def bg(x, y):
        asked.append((x, y))
        return C["water"] if y == 1 else None

    pc.blit(b, 2, 1, bg)
    assert sorted(asked) == [(2, 1), (4, 2)]            # buffer coordinates, only cells with pixels
    assert b.get(2, 1) == ("▀", C["fish"], C["water"], False)
    assert b.get(4, 2) == ("▄", C["bubble"], C["bg0"], False)    # None keeps the buffer's background
    assert b.get(0, 0) == ("a", C["fg0"], C["bg1"], False)
    written = {(x, y) for y in range(4) for x in range(6) if b.claimed(x, y)}
    assert written == {(0, 0), (1, 0), (2, 1), (4, 2)}


def test_pixel_canvas_blit_clips_to_the_buffer():
    b = Buffer(2, 2)
    pc = PixelCanvas(4, 4, "half")
    for y in range(pc.px_h):
        for x in range(pc.px_w):
            pc.set(x, y, C["fish"])
    pc.blit(b, -1, -1, lambda x, y: C["bg0"])
    assert all(b.get(x, y).ch == "█" for x in range(2) for y in range(2))
    pc.blit(b, 5, 5, lambda x, y: C["bg0"])             # wholly outside: nothing happens


def test_pixel_canvas_erase_and_clear():
    b = Buffer(2, 1)
    pc = PixelCanvas(2, 1, "half")
    pc.set(0, 0, C["fish"]); pc.set(0, 1, C["fish"]); pc.set(1, 0, C["fish"])
    pc.set(0, 0, None)                  # rubbing one pixel out
    pc.set(1, 0, None)                  # and the only pixel of a cell
    pc.blit(b, 0, 0, lambda x, y: C["bg0"])
    assert b.get(0, 0).ch == "▄" and not b.claimed(1, 0)
    pc.clear()
    b2 = Buffer(2, 1)
    pc.blit(b2, 0, 0, lambda x, y: C["bg0"])
    assert not b2.claimed(0, 0) and not b2.claimed(1, 0)
    pc.set(1, 1, C["bubble"])           # usable again after a clear
    pc.blit(b2, 0, 0, lambda x, y: C["bg0"])
    assert (b2.get(1, 0).ch, b2.get(1, 0).fg) == ("▄", C["bubble"])


def test_pixel_canvas_unknown_set_and_empty_canvas():
    with pytest.raises(ValueError):
        PixelCanvas(2, 2, "braille")
    pc = PixelCanvas(0, 0, "octant")
    pc.set(0, 0, C["fish"])
    pc.blit(Buffer(2, 2), 0, 0, lambda x, y: C["bg0"])


# ── config ──

def test_config_glyphs_and_motion(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    cfg = config.load()
    assert (cfg.glyphs, cfg.motion) == ("auto", "full")
    assert (config.Config().glyphs, config.Config().motion) == ("auto", "full")
    (tmp_path / "config.toml").write_text('glyphs = "Sextant"\nmotion = "still"\n', "utf-8")
    cfg = config.load()
    assert (cfg.glyphs, cfg.motion) == ("sextant", "still")
    (tmp_path / "config.toml").write_text('glyphs = ""\nmotion = 3\n', "utf-8")
    cfg = config.load()
    assert (cfg.glyphs, cfg.motion) == ("auto", "3")


def test_default_config_documents_glyphs_and_motion():
    data = tomllib.loads(config.DEFAULT_TOML)
    assert "glyphs" not in data and "motion" not in data       # commented out
    lines = config.DEFAULT_TOML.splitlines()
    assert '# glyphs = "auto"' in lines and '# motion = "full"' in lines
    live = tomllib.loads("\n".join(ln[2:] if ln.startswith(("# glyphs =", "# motion =")) else ln for ln in lines))
    assert (live["glyphs"], live["motion"]) == ("auto", "full")    # top-level keys once uncommented
    for word in ("octant", "sextant", "quadrant", "half", "still", "AGENTMON_GLYPHS", "AGENTMON_MOTION"):
        assert word in config.DEFAULT_TOML


# ── scripts/glyphcheck.py keeps its own copy of the rules ──

@pytest.fixture(scope="module")
def glyphcheck():
    spec = importlib.util.spec_from_file_location("glyphcheck", ROOT / "scripts" / "glyphcheck.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_glyphcheck_rules_match_the_app(glyphcheck):
    options = {
        "TERM_PROGRAM": (None, "ghostty", "WezTerm", "rio", "Apple_Terminal", "iTerm.app"),
        "TERM": (None, "xterm-256color", "xterm-kitty", "foot", "rxvt-unicode", "screen"),
        "VTE_VERSION": (None, "7600", "7800", "x"),
        "KITTY_WINDOW_ID": (None, "1"),
        "WT_SESSION": (None, "x"),
        "AGENTMON_GLYPHS": (None, "quadrant", "basic"),
        "AGENTMON_HERO": (None, "lines", "blocks", "big"),
    }
    n = 0
    for values in itertools.product(*options.values()):
        env = {k: v for k, v in zip(options, values) if v is not None}
        for plat in ("darwin", "win32"):
            for enc in ("utf-8", "cp1252"):
                assert glyphcheck.detect_glyphs(env, plat, enc) == detect_glyphs(env, plat, enc), (env, plat, enc)
            assert glyphcheck.detect_hero_font(env, plat) == detect_hero_font(env, plat), (env, plat)
            n += 1
    assert n > 1000


def test_glyphcheck_rows_cover_the_tables(glyphcheck):
    assert len(glyphcheck.OCTANTS) == 238 and len(glyphcheck.SEXTANTS) == 60
    for row, gs in ((glyphcheck.OCTANTS, "octant"), (glyphcheck.SEXTANTS, "sextant")):
        beyond_block_elements = {ch for ch in (mosaic_char(gs, b) for b in patterns(gs)) if ord(ch) > 0x25FF}
        assert set(row) == beyond_block_elements


def test_glyphcheck_prints(glyphcheck, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["glyphcheck.py"])
    monkeypatch.setattr("sys.platform", "linux")
    for k in ("AGENTMON_GLYPHS", "AGENTMON_HERO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "ghostty")
    glyphcheck.main()
    out = capsys.readouterr().out
    assert "octants" in out.lower() and "sextants" in out.lower()
    assert "".join(glyphcheck.SEXTANTS[:10]) in out and "".join(glyphcheck.OCTANTS[-8:]) in out
    assert all(out.count(ch) == 1 for ch in glyphcheck.OCTANTS + glyphcheck.SEXTANTS)
    box = [ANSI.sub("", ln) for ln in out.splitlines()[:-2]]
    start = next(i for i, ln in enumerate(box) if "Octants" in ln)
    assert len(box) - start == 10 and {len(ln) for ln in box[start:]} == {len(box[0])}    # the new rows fit the box
    assert "octant glyphs" in out and "blocks number" in out
    monkeypatch.setenv("AGENTMON_GLYPHS", "half")
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    glyphcheck.main()
    out = capsys.readouterr().out
    assert "half glyphs" in out and "lines number" in out
    monkeypatch.setenv("AGENTMON_HERO", "blocks")
    glyphcheck.main()
    assert "blocks number" in capsys.readouterr().out
