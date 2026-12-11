from rich.cells import cell_len

from agentmon.tui.cells import Buffer, Cell, hbar, rule, truncate
from agentmon.tui.palette import C, harness_color, mix


def row(b: Buffer, y: int = 0, x0: int = 0, x1: int | None = None) -> str:
    return "".join(b.get(i, y).ch for i in range(x0, b.cols if x1 is None else x1))


# ── palette ──

def test_tokens_exact():
    want = {
        "bg0": "#0A0F14", "bg1": "#11161D", "bg2": "#1B2129", "bg3": "#272E38",
        "fg0": "#E9EDF2", "fg1": "#AFB8C4", "fg2": "#6F7A88",
        "rule": "#2F3742", "accent": "#F4A9B6",
        "warn": "#F4CD4B", "over": "#E0364A",
        "water": "#0D1B27", "fish": "#86A7BD", "bubble": "#C6D7E6",
    }
    harness = {
        "claude": "#BE5F04", "opencode": "#5480DE", "codex": "#83A64A",
        "muse": "#A65CAB", "gemini": "#00ACB8",
    }
    for name, value in {**want, **harness}.items():
        assert C[name] == value, name
    assert C["harness"] == harness
    assert set(C) == set(want) | set(harness) | {"harness"}


def test_mix_endpoints():
    assert mix("#000000", "#FFFFFF", 0) == "#000000"
    assert mix("#000000", "#FFFFFF", 1) == "#FFFFFF"
    assert mix("#000000", "#FFFFFF", 0.5) == "#808080"


def test_mix_clamps_and_blends_each_channel():
    assert mix("#102030", "#FFFFFF", -3) == "#102030"
    assert mix("#102030", "#FFFFFF", 7) == "#FFFFFF"
    # 0x10 + (0x30 - 0x10) * .25 = 0x18, 0x20 -> 0x40 gives 0x28, 0x30 -> 0x50 gives 0x38
    assert mix("#102030", "#304050", 0.25) == "#182838"
    # same token case as the table, so a blend can be compared with a token
    assert mix(C["bg0"], C["fg0"], 0.5) == mix(C["bg0"], C["fg0"], 0.5).upper()
    assert mix("#000000", "#0000ff", 1 / 3) == mix("#000000", "#0000FF", 0.33)


def test_harness_color_unknown_is_fg1():
    assert harness_color("qwen") == C["fg1"] and harness_color(None) == C["fg1"]


def test_harness_color_known():
    assert harness_color("claude") == "#BE5F04" and harness_color("gemini") == "#00ACB8"


# ── cells and writes ──

def test_cell_defaults():
    assert Cell() == Cell(" ", C["fg1"], C["bg0"], False)
    b = Buffer(3, 2)
    assert b.cols == 3 and b.rows == 2
    assert b.get(1, 1) == Cell() and not b.claimed(1, 1)


def test_set_none_keeps_current_colours():
    b = Buffer(4, 1)
    b.set(1, 0, "a", fg=C["accent"], bg=C["bg1"], bold=True)
    assert b.get(1, 0) == Cell("a", C["accent"], C["bg1"], True)
    b.set(1, 0, "b")
    assert b.get(1, 0) == Cell("b", C["accent"], C["bg1"], False)
    assert b.claimed(1, 0) and not b.claimed(0, 0)


def test_set_outside_is_ignored():
    b = Buffer(3, 2)
    for x, y in ((-1, 0), (3, 0), (0, -1), (0, 2)):
        b.set(x, y, "x")
        assert b.get(x, y) == Cell() and not b.claimed(x, y)
    assert row(b, 0) == "   " and row(b, 1) == "   "


def test_put_returns_end_and_claims_spaces():
    b = Buffer(10, 1)
    assert b.put(2, 0, "a b", fg=C["fg0"]) == 5
    assert row(b) == "  a b     "
    assert [b.claimed(i, 0) for i in range(6)] == [False, False, True, True, True, False]


def test_put_clip_and_wide():
    b = Buffer(20, 2)
    end = b.put(0, 0, "a-very-long-project-name", maxw=8)
    assert "".join(b.get(i, 0).ch for i in range(8)) == "a-very-…" and end == 8
    b.put(0, 1, "日本語abc", maxw=5)          # wide chars take 2 cells; never split one
    assert b.get(4, 1).ch in ("…", " ") and not b.claimed(5, 1)


def test_put_never_spills_past_maxw():
    name = "p" * 60
    for text in (name, "日本語のタイトルはとても長い", "aに" * 20):
        for maxw in range(0, 12):
            b = Buffer(40, 1)
            end = b.put(3, 0, text, maxw=maxw)
            assert end <= 3 + maxw
            assert not any(b.claimed(i, 0) for i in range(3 + maxw, 40)), (text, maxw)
            assert not any(b.claimed(i, 0) for i in range(0, 3))
            if maxw:
                assert "…" in row(b)


def test_put_fits_exactly_without_ellipsis():
    b = Buffer(10, 1)
    assert b.put(0, 0, "日本語", maxw=6) == 6
    assert [b.get(i, 0).ch for i in range(6)] == ["日", "", "本", "", "語", ""]


def test_truncate():
    assert truncate("abc", 3) == "abc"
    assert truncate("abcd", 3) == "ab…"
    assert truncate("abcd", 1) == "…" and truncate("abcd", 0) == ""
    assert truncate("日本語", 5) == "日本…"
    assert truncate("日本語", 4) == "日…" and cell_len(truncate("日本語", 4)) == 3


def test_put_control_and_zero_width_chars_take_no_cell():
    b = Buffer(12, 1)
    end = b.put(0, 0, "a\nb\tc‍d")
    assert row(b, 0, 0, end) == "a b cd" and end == 6
    b = Buffer(12, 1)
    assert b.put(0, 0, "éx") == 2      # e + combining acute is one cell
    assert b.get(0, 0).ch == "é"


def test_wide_char_at_the_right_edge_is_not_split():
    b = Buffer(4, 1)
    b.put(1, 0, "a日本")
    assert [b.get(i, 0).ch for i in range(4)] == [" ", "a", "日", ""]
    b = Buffer(4, 1)
    b.put(3, 0, "日")
    assert b.get(3, 0).ch == " "
    assert sum(seg.cell_length for seg in b.strip(0)) == 4


def test_overwriting_half_a_wide_char_clears_the_other_half():
    b = Buffer(6, 1)
    b.put(0, 0, "日本語")
    b.set(3, 0, "x")                         # the second half of 本
    assert [b.get(i, 0).ch for i in range(6)] == ["日", "", " ", "x", "語", ""]
    b.set(4, 0, "y")                         # the first half of 語
    assert [b.get(i, 0).ch for i in range(6)] == ["日", "", " ", "x", "y", " "]
    b.fill(1, 0, 1, 1, C["bg1"])             # the second half of 日
    assert [b.get(i, 0).ch for i in range(2)] == [" ", " "]
    assert sum(seg.cell_length for seg in b.strip(0)) == 6


def test_put_right():
    b = Buffer(10, 1)
    assert b.put_right(9, 0, "12.4M", fg=C["fg0"]) == 5
    assert row(b) == "     12.4M" and b.get(9, 0).fg == C["fg0"]
    b = Buffer(10, 1)
    assert b.put_right(9, 0, "日本", bold=True) == 6
    assert [b.get(i, 0).ch for i in range(6, 10)] == ["日", "", "本", ""]
    b = Buffer(10, 1)
    assert b.put_right(9, 0, "abcdefgh", maxw=4) == 6
    assert row(b) == "      abc…"


def test_fill_and_claim():
    b = Buffer(6, 4)
    b.put(1, 1, "ab", fg=C["fg0"], bold=True)
    b.fill(1, 1, 3, 2, C["bg1"])
    for y in (1, 2):
        for x in (1, 2, 3):
            assert b.get(x, y) == Cell(" ", b.get(x, y).fg, C["bg1"], False) and b.claimed(x, y)
    assert b.get(1, 1).fg == C["fg0"]                    # fill keeps the foreground
    assert b.get(0, 1).bg == C["bg0"] and not b.claimed(4, 1)
    b.claim(4, 0, 9, 9)                                   # clipped to the buffer
    assert b.claimed(4, 0) and b.claimed(5, 3) and not b.claimed(3, 0)
    assert b.get(5, 3) == Cell()                          # a claim writes nothing
    b.fill(-2, -2, 3, 3, C["bg2"])
    assert b.get(0, 0).bg == C["bg2"] and b.get(1, 0).bg == C["bg0"]


# ── open mask ──

def test_open_mask_excludes_text_neighbours():
    b = Buffer(10, 5); b.put(4, 2, "x")
    m = b.open_mask()
    assert not m[2][4] and not m[1][3] and not m[3][5] and m[0][0] and m[2][7]


def test_open_mask_shape_and_exact_ring():
    b = Buffer(10, 5); b.put(4, 2, "x")
    m = b.open_mask()
    assert len(m) == 5 and all(len(r) == 10 for r in m)
    closed = {(x, y) for y in range(5) for x in range(10) if not m[y][x]}
    assert closed == {(x, y) for y in (1, 2, 3) for x in (3, 4, 5)}


def test_open_mask_claims_and_spaces_have_no_margin():
    b = Buffer(8, 4)
    b.claim(0, 0, 2, 2)
    b.put(5, 3, " ")
    b.fill(7, 0, 1, 1, C["bg1"])
    m = b.open_mask()
    closed = {(x, y) for y in range(4) for x in range(8) if not m[y][x]}
    assert closed == {(0, 0), (1, 0), (0, 1), (1, 1), (5, 3), (7, 0)}


def test_open_mask_edges_and_wide_chars():
    b = Buffer(6, 3)
    b.put(0, 0, "a")
    b.put(4, 2, "日")
    m = b.open_mask()
    closed = {(x, y) for y in range(3) for x in range(6) if not m[y][x]}
    assert closed == {(0, 0), (1, 0), (0, 1), (1, 1)} | {(x, y) for y in (1, 2) for x in (3, 4, 5)}


# ── hits ──

def test_an_overlay_holds_the_open_mask():
    b = Buffer(12, 6)
    b.put(1, 1, "ab", C["fg0"])
    under = b.open_mask()
    b.hold_open()                                       # what is drawn from here on lies over the water
    b.fill(4, 2, 6, 3, C["bg1"]); b.put(5, 3, "box", C["fg1"], C["bg1"])
    assert b.open_mask() == under and b.open_mask()[3][5] and b.claimed(5, 3)
    b.hold_open()                                       # a second overlay: the first hold stays
    assert b.open_mask() == under
    plain = Buffer(12, 6); plain.put(1, 1, "ab", C["fg0"]); plain.fill(4, 2, 6, 3, C["bg1"])
    assert plain.open_mask() != under and not plain.open_mask()[3][5]


def test_same_open_tells_whether_the_open_cells_moved():
    def frame(clock: str, extra: bool = False) -> Buffer:
        b = Buffer(20, 4)
        b.put(1, 1, clock, C["fg0"])
        if extra:
            b.claim(10, 2, 3, 1)
        return b

    a = frame("12:00")
    assert a.same_open(frame("12:01")) and a.open_mask() == frame("12:01").open_mask()   # other digits, the same cells
    assert not a.same_open(frame("12:00", extra=True)) and not a.same_open(frame("2:00"))
    assert not a.same_open(None) and not a.same_open(Buffer(20, 5)) and a.same_open(a)
    held = frame("12:00"); held.hold_open(); held.fill(8, 0, 4, 4, C["bg1"])
    again = frame("12:00"); again.hold_open(); again.fill(8, 0, 4, 4, C["bg1"])
    assert held.same_open(again) and not held.same_open(a) and held.same_open(held)
    other = frame("2:00"); other.hold_open(); other.fill(0, 0, 20, 4, C["bg1"])
    cover = frame("12:00"); cover.hold_open(); cover.fill(0, 0, 20, 4, C["bg1"])
    assert not other.same_open(cover) and other.open_mask() != cover.open_mask()         # held masks are compared as held


def test_hit_at():
    b = Buffer(20, 10)
    assert b.hit_at(3, 3) is None
    b.hit(2, 2, 5, 2, "tab:1")
    assert b.hit_at(2, 2) == "tab:1" and b.hit_at(6, 3) == "tab:1"
    assert b.hit_at(7, 2) is None and b.hit_at(2, 4) is None and b.hit_at(1, 2) is None
    b.hit(4, 2, 10, 1, "close")              # drawn later, so it is on top
    assert b.hit_at(4, 2) == "close" and b.hit_at(3, 2) == "tab:1" and b.hit_at(4, 3) == "tab:1"


# ── rule and bars ──

def test_rule_shape():
    b = Buffer(30, 1); rule(b, 0, 0, 30, "live", "3 running")
    s = "".join(b.get(i, 0).ch for i in range(30))
    assert s.startswith("── live ") and s.endswith(" 3 running ──") and "─" * 5 in s


def test_rule_colours_and_claim():
    b = Buffer(34, 3)
    end = rule(b, 2, 1, 30, "live", "3 running")
    assert end == 2 + len("── live ")
    assert row(b, 1, 0, 2) == "  " and row(b, 1, 32) == "  "
    assert b.get(2, 1).fg == C["rule"] and b.get(5, 1).fg == C["fg1"] and b.get(20, 1).fg == C["fg2"]
    assert all(b.claimed(i, 1) for i in range(2, 32)) and not b.claimed(1, 1) and not b.claimed(32, 1)
    assert not b.claimed(5, 0) and not b.claimed(5, 2)


def test_rule_without_right_and_with_segments():
    b = Buffer(20, 2)
    rule(b, 0, 0, 20, "quotas")
    assert row(b, 0) == "── quotas " + "─" * 10
    rule(b, 0, 1, 20, "sync", [("in ", C["fg2"]), ("sync", C["fg0"], True)])
    assert row(b, 1) == "── sync ─ in sync ──"
    assert b.get(13, 1).fg == C["fg0"] and b.get(13, 1).bold and not b.get(10, 1).bold


def test_rule_never_spills():
    b = Buffer(40, 1)
    rule(b, 4, 0, 20, "a very long section title indeed", "and a long note")
    assert row(b, 0, 0, 4) == "    " and row(b, 0, 24) == " " * 16
    s = row(b, 0, 4, 24)
    assert s.startswith("── a very") and s.endswith("──") and "…" in s
    b = Buffer(40, 1)
    rule(b, 0, 0, 24, "live", "a note that is far too long")     # the title stays, the note is cut
    assert row(b, 0) == "── live ─ a note tha… ──" + " " * 16
    assert not any(b.claimed(i, 0) for i in range(24, 40))
    b = Buffer(40, 1)
    rule(b, 0, 0, 3, "live", "now")
    assert row(b, 0) == "───" + " " * 37


def test_hbar_eighth_tip():
    b = Buffer(8, 3)
    hbar(b, 0, 0, 4, 0.5, C["claude"], C["bg2"])
    assert row(b, 0, 0, 4) == "██  "
    assert b.get(0, 0).fg == C["claude"] and b.get(3, 0).bg == C["bg2"]
    hbar(b, 0, 1, 4, 11 / 32, C["claude"], C["bg2"])     # 11 eighths: one full cell and three eighths
    assert row(b, 1, 0, 4) == "█▍  "
    assert b.get(1, 1) == Cell("▍", C["claude"], C["bg2"], False)
    hbar(b, 2, 2, 4, 5.0, C["warn"], None)                # clamped, and no track keeps the ground
    assert row(b, 2) == "  ████  " and b.get(2, 2).bg == C["bg0"]
    hbar(b, 2, 2, 4, -1, C["warn"], None)
    assert row(b, 2) == "        "
    assert all(b.claimed(i, 2) for i in range(2, 6)) and not b.claimed(6, 2)


# ── strips ──

def test_strip_merges_runs():
    b = Buffer(6, 1); b.put(0, 0, "ab", fg=C["fg0"])
    strip = b.strip(0)
    assert strip.cell_length == 6 and len(list(strip)) <= 2


def test_strip_text_and_styles():
    b = Buffer(8, 2)
    b.put(0, 0, "ab", fg=C["fg0"], bold=True)
    b.put(2, 0, "cd", fg=C["fg0"], bg=C["bg1"])
    segs = list(b.strip(0))
    assert [s.text for s in segs] == ["ab", "cd", "    "]
    assert sum(s.cell_length for s in segs) == 8
    assert segs[0].style.color.triplet.hex.upper() == C["fg0"]
    assert segs[0].style.bgcolor.triplet.hex.upper() == C["bg0"] and segs[0].style.bold
    assert segs[1].style.bgcolor.triplet.hex.upper() == C["bg1"] and not segs[1].style.bold
    assert segs[2].style.color.triplet.hex.upper() == C["fg1"]
    assert [s.text for s in b.strip(1)] == [" " * 8]
    assert list(b.strip(0))[0].style is list(b.strip(0))[0].style     # styles are cached


def test_strip_wide_chars_keep_the_row_width():
    b = Buffer(10, 1)
    b.put(1, 0, "日本語", fg=C["fg0"])
    b.put(7, 0, "x", fg=C["accent"])
    segs = list(b.strip(0))
    assert "".join(s.text for s in segs) == " 日本語x  "
    assert sum(cell_len(s.text) for s in segs) == 10 and b.strip(0).cell_length == 10
    assert all(s.text for s in segs)


def test_row_text():
    b = Buffer(8, 2)
    b.put(1, 0, "日本x")
    assert b.row_text(0) == " 日本x  " and b.row_text(1) == " " * 8        # a wide character counts once
    assert b.row_text(2) == "" and b.row_text(-1) == ""


def test_changed_rows():
    def frame():
        b = Buffer(6, 4)
        b.put(0, 0, "abc", C["fg0"])
        b.put(0, 2, "xyz", C["fg1"])
        return b

    a = frame()
    assert a.changed_rows(None) == {0, 1, 2, 3} and a.changed_rows(frame()) == set()
    assert a.changed_rows(Buffer(6, 3)) == {0, 1, 2, 3} and a.changed_rows(Buffer(5, 4)) == {0, 1, 2, 3}
    b = frame()
    b.put(1, 0, "B", C["fg0"])                      # a character
    b.put(0, 2, "xyz", C["accent"])                 # a colour
    assert b.changed_rows(a) == {0, 2}
    c = frame()
    c.put(0, 0, "abc", C["fg0"], bold=True)         # a weight
    c.fill(0, 1, 6, 1, C["bg1"])                    # a ground
    c.claim(0, 3, 2, 1)                             # a claim, with nothing to see
    assert c.changed_rows(a) == {0, 1, 3}


def test_strip_shows_the_buffer_under_it_where_nothing_is_claimed():
    b = Buffer(6, 2)
    b.put(2, 0, "ab", C["fg0"])
    b.claim(5, 0, 1, 1)
    under = Buffer(6, 1)
    for x in range(6):
        under.set(x, 0, "~", C["fish"], C["water"])
    assert "".join(s.text for s in b.strip(0, under)) == "~~ab~ "
    assert next(iter(b.strip(0, under))).style.bgcolor.name == C["water"].lower()
    assert "".join(s.text for s in b.strip(0)) == "  ab  "                 # the buffer itself is as it was
    assert "".join(s.text for s in b.strip(1, under)) == " " * 6           # no row under this one
    assert "".join(s.text for s in b.strip(0, Buffer(5, 1))) == "  ab  "   # another width: left out
