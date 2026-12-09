"""The dashboard's layout: where each section goes at a terminal size, and what it gives up.

At 180 x 52 the rows are the table in mockups/v4/r6-fish/NOTES.md ("Main column") and the columns
are the mockup's constants (LX 4, LW 128, the ring at col 83, its legend at col 112, the side
column from col 136). Smaller terminals are not in the mockup: the tests pin what goes first.
"""

from __future__ import annotations

from datetime import date

import pytest

from agentmon.demo import build_demo_store
from agentmon.query import Query
from agentmon.store import Store
from agentmon.tui.cells import Buffer
from agentmon.tui.layout import dashboard_layout, main_span
from agentmon.tui.model import LiveTracker, build_view_model
from agentmon.tui.state import UiState
from agentmon.tui.views import draw_screen
from agentmon.tui.views.dashboard import ring_slices

SIZES = [(180, 52), (140, 45), (120, 40), (100, 30), (80, 24)]
KEYS = {"hero", "ring", "legend", "calendar", "models", "side", "tank"}


def overlaps(a, b):
    """Two rectangles share at least one cell."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def check(cols, rows):
    L = dashboard_layout(cols, rows)
    assert set(L) == KEYS
    rects = [r for r in L.values() if r]
    for (x, y, w, h) in rects:
        assert w > 0 and h > 0
        assert x >= 0 and y >= 2 and x + w <= cols and y + h <= rows - 1
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not overlaps(a, b), (a, b)
    return L


# ── the brief's tests ──

@pytest.mark.parametrize("cols,rows", SIZES)
def test_layout_sizes(cols, rows):
    L = dashboard_layout(cols, rows)
    rects = [r for r in L.values() if r]
    for (x, y, w, h) in rects:
        assert x >= 0 and y >= 2 and x + w <= cols and y + h <= rows - 1
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not overlaps(a, b), (a, b)


def test_layout_180x52_matches_notes():
    L = dashboard_layout(180, 52)
    assert L["calendar"][1] == 19 and L["models"][1] == 29 and L["tank"][1] == 46 and L["side"] is not None


# ── the mockup's frame ──

def test_layout_180x52_is_the_mockup():
    L = check(180, 52)
    assert L["hero"] == (4, 3, 78, 12)            # the rule on row 3, the number on rows 5-14
    assert L["ring"] == (83, 4, 25, 13)           # cols 83-107, rows 4-16
    assert L["legend"] == (112, 6, 20, 9)         # col 112 to col 131, every other row from 6
    assert L["calendar"] == (4, 19, 128, 9)       # rows 19-27
    assert L["models"] == (4, 29, 128, 17)        # rows 29-45: the rule, an empty row, five charts (R2)
    assert L["tank"] == (0, 46, 180, 5)           # rows 46-50, the whole width
    assert L["side"] == (134, 2, 46, 44)          # 46 wide; its text starts two cells in, at col 136
    assert main_span(180) == (4, 128)


def test_side_column_from_140_columns():
    assert dashboard_layout(139, 52)["side"] is None and main_span(139) == (4, 131)
    L = check(140, 52)
    assert L["side"] == (94, 2, 46, 44) and main_span(140) == (4, 88)
    for name in ("calendar", "models"):
        assert L[name][0] == 4 and L[name][2] == 88         # the main column stops two cells short of the side


def test_ring_hides_under_100_and_legend_under_128():
    assert check(108, 52)["ring"] == (79, 4, 25, 13)        # main width 100: the ring at the right edge
    assert check(108, 52)["legend"] is None
    assert check(108, 52)["hero"] == (4, 3, 74, 12)         # room for 48.71B in blocks beside it
    L = check(107, 52)
    assert L["ring"] is None and L["legend"] is None and L["hero"] == (4, 3, 99, 12)
    assert check(136, 52)["legend"] == (112, 6, 20, 9) and check(135, 52)["legend"] is None


def test_rows_go_in_order_tank_water_models_calendar():
    def rows_of(rows, cols=180):
        L = check(cols, rows)
        return {k: (v[1], v[3]) if v else None for k, v in L.items()}

    assert rows_of(52)["tank"] == (46, 5)
    assert rows_of(60)["tank"] == (46, 13)                  # a taller terminal has more open water
    for rows, tank in ((51, 4), (50, 3), (48, 1)):          # 1. the tank, down to nothing
        got = rows_of(rows)
        assert got["tank"] == (46, tank) and got["calendar"] == (19, 9) and got["models"] == (29, 17)
    got = rows_of(47)
    assert got["tank"] is None and got["calendar"] == (19, 9) and got["models"] == (29, 17)
    got = rows_of(46)                                       # 2. the water under the number
    assert got["calendar"] == (18, 9) and got["models"] == (28, 17) and got["tank"] is None
    got = rows_of(45)                                       # the ring ends on row 16: the calendar stops at 17
    assert got["calendar"] == (17, 9) and got["models"] == (27, 17)
    got = rows_of(44)                                       # 3. the models, from five to two
    assert got["calendar"] == (19, 9) and got["models"] == (29, 14)     # the rows a chart freed go to the water
    assert rows_of(36)["models"] == (27, 8) and rows_of(36)["calendar"] == (17, 9)
    got = rows_of(29)                                       # 4. the calendar, under 30 rows
    assert got["calendar"] is None and got["models"][1] == 11
    assert rows_of(30)["calendar"] is not None

    # without the ring the number ends on row 14, so the water can go to nothing
    got = rows_of(43, cols=100)
    assert got["calendar"] == (15, 9) and got["models"] == (25, 17) and got["tank"] is None


def test_degraded_sizes():
    L = check(140, 45)
    assert L["ring"] is None and L["side"] == (94, 2, 46, 42)
    assert L["calendar"] == (4, 17, 88, 9) and L["models"] == (4, 27, 88, 17) and L["tank"] is None
    L = check(120, 40)
    assert L["side"] is None and L["ring"] == (91, 4, 25, 13) and L["legend"] is None
    assert L["calendar"] == (4, 18, 112, 9) and L["models"] == (4, 28, 112, 11)
    L = check(100, 30)                                      # one chart, and no row between it and the calendar
    assert L["ring"] is None and L["calendar"] == (4, 15, 92, 9) and L["models"] == (4, 24, 92, 5)
    L = check(80, 24)                                       # narrower margins under 100 columns
    assert L["hero"] == (2, 3, 76, 12) and L["calendar"] is None and L["models"] == (2, 15, 76, 8)
    assert L["tank"] is None and L["side"] is None


def test_every_size_is_safe():
    for cols in (0, 1, 2, 5, 10, 23, 24, 30, 60, 79, 99, 100, 139, 140, 179, 181, 240, 400):
        for rows in (0, 1, 2, 3, 4, 8, 15, 16, 20, 21, 23, 29, 30, 33, 34, 51, 53, 90):
            check(cols, rows)
    assert not any(dashboard_layout(20, 52).values())       # too narrow for anything but the bars
    assert not any(dashboard_layout(180, 7).values())
    L = check(180, 12)                                      # room for the number in the line font only
    assert L["hero"] == (4, 3, 128, 8) and L["ring"] is None and L["models"] is None


# ── drawing into the layout ──

@pytest.fixture(scope="module")
def demo_vm():
    store, live = build_demo_store()
    return build_view_model(Query(store.reader()), UiState(), live, LiveTracker(), True)


def rows_text(buf):
    return [buf.row_text(y) for y in range(buf.rows)]


def find_row(text, word):
    return next((y for y, row in enumerate(text) if word in row), None)


def test_demo_frame_follows_the_notes_table(demo_vm):
    buf = Buffer(180, 52)
    draw_screen(buf, demo_vm, UiState(), "octant", "blocks")
    text = rows_text(buf)
    assert text[0].lstrip().startswith("mntr") and "1 dashboard" in text[0] and "6 projects" in text[0]
    assert text[1].lstrip().startswith("all") and "range 30d" in text[1] and "daily" in text[1]
    assert text[3][4:].startswith("── all time ─") and "since " in text[3][:132]
    assert text[19][4:].startswith("── activity ─") and "less" in text[19] and "more" in text[19]
    assert text[29][4:].startswith("── models ─") and "tokens per day · each row to its own peak" in text[29]
    assert text[45][22:132].rstrip().endswith("today") and not text[45][:22].strip()    # the axis, on the last row
    assert all(not text[y].strip() for y in range(46, 51))                               # the tank is open water
    assert text[51].lstrip().startswith("1-6 tabs") and "? help" in text[51]
    for y, title in ((3, "live"), (19, "quotas"), (37, "sync")):                         # the side column
        assert text[y][136:].startswith(f"── {title} ─"), (y, text[y][136:])
        assert text[y][132:136] == "    "
    assert any(buf.get(x, 5).ch != " " for x in range(4, 16)) and not text[4][:82].strip()   # the number: from row 5
    assert text[14][4:80].strip() and not text[15][:82].strip()                          # to row 14, its shadow
    ring = [y for y in range(4, 19) if any(buf.get(x, y).ch != " " for x in range(83, 108))]
    assert ring == list(range(4, 17))                                                    # the ring: rows 4-16
    assert text[6][112:].startswith("██ claude") and text[6][:132].rstrip().endswith("%")
    assert text[10][95 - 2:95 + 3].strip().endswith("%")                                 # the share in the hole
    mask = buf.open_mask()
    assert all(mask[y][x] for y in range(47, 50) for x in range(180))                    # the tank, clear of text
    assert all(mask[46][x] for x in range(22)) and all(mask[50][x] for x in range(130, 160))
    assert not mask[46][120] and not mask[50][4]                                         # a cell next to text is not
    assert all(mask[y][x] for y in (16, 17) for x in range(82))                          # the water under the number
    assert not any(mask[y][x] for y in range(4, 19) for x in range(82, 109))             # the ring keeps its column


@pytest.mark.parametrize("cols,rows", SIZES + [(240, 70), (180, 12), (150, 20), (60, 20), (30, 8), (12, 3), (1, 1)])
@pytest.mark.parametrize("font", ["blocks", "lines"])
def test_text_stays_inside_its_section(demo_vm, cols, rows, font):
    """Nothing is written between the sections, so no section runs into another."""
    buf = Buffer(cols, rows)
    draw_screen(buf, demo_vm, UiState(day=date(2026, 12, 1)), "octant", font)
    L = dashboard_layout(cols, rows)
    rects = [r for r in L.values() if r]
    title_row = L["hero"][1] if L["hero"] else -1
    for y in range(rows):
        if y in (0, 1, rows - 1, title_row):
            continue
        for x in range(cols):
            if buf.get(x, y).ch.strip():
                assert any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in rects), (x, y, buf.row_text(y))
    if L["hero"]:                                           # the title rule spans the main column, not the side
        lx, w = main_span(cols)
        assert not buf.row_text(title_row)[:lx].strip() and not buf.row_text(title_row)[lx + w:lx + w + 2].strip()


@pytest.mark.parametrize("cols,rows", SIZES)
def test_sections_shown_at_each_size(demo_vm, cols, rows):
    buf = Buffer(cols, rows)
    draw_screen(buf, demo_vm, UiState(), "octant", "blocks")
    text = rows_text(buf)
    L = dashboard_layout(cols, rows)
    for name, word in (("hero", "── all time"), ("calendar", "── activity"), ("models", "── models")):
        assert (find_row(text, word) == L[name][1]) if L[name] else find_row(text, word) is None, name
    assert (find_row(text, "── live") is not None) == (L["side"] is not None)
    shown = sum("peak " in row and "──" not in row for row in text)
    assert shown == ((L["models"][3] - 2) // 3 if L["models"] else 0)
    hx, _, hw, _ = L["hero"]
    assert any(buf.get(x, 5).ch in "▀▄█" for x in range(hx, hx + hw))                                          # the demo's number fits in blocks at all five


def test_hero_falls_back_to_lines_when_blocks_do_not_fit(demo_vm):
    buf = Buffer(60, 30)                                    # a main column of 56: the demo's blocks need 60
    draw_screen(buf, demo_vm, UiState(), "octant", "blocks")
    assert any(buf.get(x, 5).ch in "┏┓┃━╺" for x in range(60))
    assert not buf.row_text(9).strip()                      # three rows of line digits, then nothing


def test_empty_store_draws_every_section(tmp_path):
    q = Query(Store(tmp_path / "e.sqlite", device_id="empty").reader())
    vm = build_view_model(q, UiState(), {}, LiveTracker(), False)
    for cols, rows in SIZES:
        buf = Buffer(cols, rows)
        draw_screen(buf, vm, UiState(), "octant", "blocks")
        text = "\n".join(rows_text(buf))
        assert "all time" in text and "no usage in this range" in text
    buf = Buffer(180, 52)
    draw_screen(buf, vm, UiState(), "octant", "blocks")
    text = rows_text(buf)
    assert "no usage yet" in text[3] and "nothing running" in text[5] and "no quota windows" in "\n".join(text)
    assert "activity" in text[19] and any(buf.get(x, 5).ch != " " for x in range(4, 16))    # the hero's 0
    assert any(buf.get(x, 4).ch != " " for x in range(83, 108))          # the ring's empty track


# ── the ring's slices ──

def test_ring_slices_keep_entity_order():
    items = ring_slices([("codex", 5), ("claude", 9), ("gemini", 1), ("opencode", 3), ("muse", 2)])
    assert [it[0] for it in items] == ["claude", "opencode", "codex", "muse", "gemini"]
    assert [it[1] for it in items] == [9, 3, 5, 2, 1]


def test_ring_slices_group_the_tail_into_other():
    from agentmon.tui.palette import HARNESS, C

    raw = [("claude", 50), ("opencode", 20), ("codex", 10), ("muse", 8), ("gemini", 6), ("qwen", 4), ("antigravity", 2)]
    items = ring_slices(raw)
    assert [it[0] for it in items] == ["claude", "opencode", "codex", "muse", "other"]
    assert items[-1][1] == 12 and items[-1][2] == C["fg1"]
    assert [it[2] for it in items[:4]] == [HARNESS[h] for h in ("claude", "opencode", "codex", "muse")]
    assert sum(it[1] for it in items) == sum(v for _, v in raw)
    # a harness outside the five is text colour, and is kept by name while there is a legend row for it
    assert ring_slices([("qwen", 4), ("claude", 1)]) == [("claude", 1, HARNESS["claude"]), ("qwen", 4, C["fg1"])]
    assert ring_slices([("claude", 0), ("codex", None)]) == []
    many = ring_slices([(f"h{i}", i + 1) for i in range(40)])
    assert len(many) == 5 and many[-1][0] == "other"
