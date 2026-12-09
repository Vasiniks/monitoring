"""The activity squares: levels, the width rule, the arrow keys and the drawing.

The goldens come from the mockup itself: ``calData``, ``calLevel``, ``calColor`` and
``drawCalendar`` of mockups/v4/r6-fish/index.html (lines 999-1042), with its grid, ``rule``,
``mix`` and date helpers, run under Node on the days of ``demo_days``. ``calendar_golden.json``
keeps, per case, the rule and the month row in full, the SHA-256 of the nine rows of text
(joined by newlines) and of their colours (a row is its cells' colours joined by commas), the
colours used, the bold cells, the span claimed in each row, and the SHA-256 of the click
targets (``row,column,days before the last`` for both cells of every square, joined by ``;``).
The narrow case runs the same code with ``CAL.weeks`` and ``LW`` set to the narrower grid,
which the mockup itself never shows.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from agentmon.tui.calendar import RAMP, WEEKS, day_span, draw_calendar, levels, move_day, weeks_fit
from agentmon.tui.cells import Buffer
from agentmon.tui.glyphs import mosaic_char
from agentmon.tui.palette import C, mix

GOLDEN = json.loads((Path(__file__).parent / "calendar_golden.json").read_text())
SETS = ["octant", "sextant", "quadrant", "half"]
TODAY = date(2026, 12, 9)   # a Wednesday


def demo_days(last: date, n: int, seed: int, zero: bool = False) -> list[tuple[date, int]]:
    """``n`` days ending on ``last``: about one in six empty, the rest 1M to 900M, a few in the billions."""
    out = []
    s = seed
    for i in range(n):
        s = (s * 1103515245 + 12345) % 2 ** 31
        v = 0 if zero or s % 6 == 0 else 1_000_000 + s % 899_000_000
        if s % 41 == 0:
            v *= 3
        out.append((last - timedelta(days=n - 1 - i), v))
    return out


def year(values=None) -> list[tuple[date, int]]:
    """385 days ending today; the value is the day's index unless ``values`` gives it."""
    return [(TODAY - timedelta(days=384 - i), i if values is None else values(i)) for i in range(385)]


def text(buf: Buffer, y: int, x0: int = 0, x1: int | None = None) -> str:
    return "".join(buf.get(x, y).ch for x in range(x0, buf.cols if x1 is None else x1))


def square_x(day: date, last: date = TODAY, w: int = 128, x: int = 0) -> int:
    """The column of a day's left cell."""
    first = last - timedelta(days=last.weekday() + (weeks_fit(w) - 1) * 7)
    return x + 18 + (day - first).days // 7 * 2


# ── the brief's four ──

def test_levels_quintiles():
    assert levels([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) == [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]


def test_weeks_fit():
    assert weeks_fit(128) == 55 and weeks_fit(80) == 31


def test_move_day_clamps():
    last = date(2026, 12, 9); first = last - timedelta(days=384)
    # The mockup's calMove: the first key press only brings up the cursor, on the last day.
    assert move_day(None, "left", first, last) == last
    assert move_day(last, "left", first, last) == last - timedelta(days=7)
    assert move_day(first, "left", first, last) == first


def test_calendar_draws_selected_in_accent():
    b = Buffer(130, 9); days = [(date(2026, 12, 9) - timedelta(days=i), i) for i in range(384, -1, -1)]
    draw_calendar(b, 0, 0, 128, days, None, "half", date(2026, 12, 9))
    assert any(b.get(x, y).fg == C["accent"] for x in range(128) for y in range(9))


# ── levels ──

def test_levels_of_nothing():
    assert levels([]) == []
    assert levels([0, 0, 0]) == [0, 0, 0]


def test_levels_count_only_the_days_with_usage():
    # the zeros do not pull the thresholds down
    assert levels([0] * 50 + [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])[50:] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]


def test_levels_one_value_is_the_top_step():
    assert levels([0, 7, 0]) == [0, 5, 0]
    assert levels([3, 3, 3]) == [5, 5, 5]


def test_levels_junk_is_no_usage():
    assert levels([-5, None, 2.5, 0.0]) == [0, 0, 5, 0]


def test_levels_take_fractions():
    assert levels([0.01, 0.02, 0.03, 0.04, 0.05]) == [1, 2, 3, 4, 5]


# ── the width ──

def test_weeks_fit_caps_and_floors():
    assert weeks_fit(400) == WEEKS == 55
    assert weeks_fit(129) == 55 and weeks_fit(127) == 54
    assert weeks_fit(20) == 1 and weeks_fit(19) == 0 and weeks_fit(0) == 0 and weeks_fit(-4) == 0


# ── the arrow keys ──

def test_move_day_steps():
    last = TODAY
    first = last - timedelta(days=384)
    mid = last - timedelta(days=30)
    assert move_day(mid, "left", first, last) == mid - timedelta(days=7)
    assert move_day(mid, "right", first, last) == mid + timedelta(days=7)
    assert move_day(mid, "up", first, last) == mid - timedelta(days=1)
    assert move_day(mid, "down", first, last) == mid + timedelta(days=1)


def test_move_day_clamps_at_both_ends():
    last = TODAY
    first = last - timedelta(days=384)
    assert move_day(last, "right", first, last) == last
    assert move_day(last, "down", first, last) == last
    assert move_day(last - timedelta(days=3), "right", first, last) == last
    assert move_day(first + timedelta(days=3), "left", first, last) == first
    assert move_day(first, "up", first, last) == first


@pytest.mark.parametrize("key", ["left", "right", "up", "down"])
def test_move_day_from_nothing_is_the_last_day(key):
    assert move_day(None, key, TODAY - timedelta(days=10), TODAY) == TODAY


def test_move_day_brings_a_day_from_outside_back_in():
    last = TODAY
    first = last - timedelta(days=100)
    assert move_day(first - timedelta(days=50), "right", first, last) == first
    assert move_day(last + timedelta(days=50), "left", first, last) == last


def test_move_day_other_keys_move_nothing():
    first = TODAY - timedelta(days=10)
    assert move_day(TODAY - timedelta(days=2), "x", first, TODAY) == TODAY - timedelta(days=2)


def test_day_span_is_what_the_grid_shows():
    days = year()
    assert day_span(days, 128) == (TODAY - timedelta(days=2 + 54 * 7), TODAY)       # a Monday, 55 columns back
    assert day_span(days, 128)[0].weekday() == 0
    assert day_span(days, 80) == (TODAY - timedelta(days=2 + 30 * 7), TODAY)
    assert day_span(days[-30:], 128) == (TODAY - timedelta(days=29), TODAY)         # fewer days than the grid
    assert day_span([], 128) is None and day_span(days, 19) is None


# ── the drawing against the mockup ──

def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_drawing_equals_the_mockups(name):
    g = GOLDEN[name]
    last = date.fromisoformat(g["last"])
    days = demo_days(last, g["nd"], g["seed"], g["zero"])
    selected = None if g["sel"] is None else last - timedelta(days=g["sel"])
    cols, y0 = g["cols"], g["y"]
    buf = Buffer(cols, y0 + 10)
    draw_calendar(buf, g["x"], y0, g["w"], days, g["harness"], g["gs"], selected)
    rows = range(y0, y0 + 9)
    assert [text(buf, y) for y in (y0, y0 + 1)] == g["head"]
    assert sha("\n".join(text(buf, y) for y in rows)) == g["text"]
    assert sorted({buf.get(x, y).fg for y in rows for x in range(cols)}) == g["palette"]
    assert sha("\n".join(",".join(buf.get(x, y).fg for x in range(cols)) for y in rows)) == g["fg"]
    assert {buf.get(x, y).bg for y in range(buf.rows) for x in range(cols)} == {C["bg0"]}
    assert [[x, y - y0] for y in rows for x in range(cols) if buf.get(x, y).bold] == g["bold"]
    for y, (a, b) in zip(rows, g["solid"]):
        assert [x for x in range(cols) if buf.claimed(x, y)] == list(range(a, b + 1)), y - y0
    # nothing above or below the nine rows
    for y in set(range(buf.rows)) - set(rows):
        assert text(buf, y).strip() == "" and not any(buf.claimed(x, y) for x in range(cols))
    # the click targets: both cells of every square name its day
    cells = []
    for y in range(buf.rows):
        for x in range(cols):
            action = buf.hit_at(x, y)
            if action is not None:
                kind, _, iso = action.partition(":")
                assert kind == "day"
                cells.append(f"{y},{x},{(last - date.fromisoformat(iso)).days}")
    assert len(cells) == 2 * g["squares"]
    assert sha(";".join(cells)) == g["hits"]


def test_the_goldens_cover_every_glyph_set_and_a_filter():
    assert {g["gs"] for g in GOLDEN.values()} == set(SETS)
    assert {g["harness"] for g in GOLDEN.values()} >= {None, "claude", "opencode", "codex"}


# ── the squares ──

def test_squares_per_glyph_set():
    for gs, pair in (("octant", "▆" + mosaic_char("octant", 0b01010100)),
                     ("sextant", mosaic_char("sextant", 0b111100) + mosaic_char("sextant", 0b010100)),
                     ("quadrant", "■ "), ("half", "■ ")):
        b = Buffer(128, 9)
        draw_calendar(b, 0, 0, 128, year(), None, gs, None)
        x = square_x(TODAY)
        assert text(b, 2 + TODAY.weekday(), x, x + 2) == pair, gs
        assert text(b, 2, 18, 128) == pair * 55, gs


def test_the_octant_square_leaves_a_gap_above_and_to_the_right():
    # ▆ is the lower three quarters of its cell, and its neighbour the left column of the same height
    assert mosaic_char("octant", 0b11111100) == "▆"
    assert mosaic_char("octant", 0b01010100) not in " ▆█▌"


def test_monday_is_on_top_and_the_week_runs_down():
    marks = {TODAY - timedelta(days=d): 5 for d in range(3)}    # Mon 7, Tue 8, Wed 9 December
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: marks.get(TODAY - timedelta(days=384 - i), 0)), None, "half", None)
    x = square_x(TODAY)
    assert x == 126                                             # this week is the last column
    top = mix(C["bg2"], C["fg1"], 1)
    assert [b.get(x, 2 + r).fg for r in range(3)] == [top, top, top]
    assert [b.get(x, 2 + r).ch for r in range(7)] == ["■", "■", "■", " ", " ", " ", " "]   # no days after today
    assert b.get(x - 2, 2 + 6).fg == C["bg2"] and b.get(x - 2, 2 + 6).ch == "■"             # last Sunday, empty


def test_labels_and_title():
    b = Buffer(132, 12)
    draw_calendar(b, 2, 1, 128, year(), None, "octant", None)
    assert text(b, 1, 2, 17) == "── activity ───"
    assert all(b.get(x, 1).fg == C["fg1"] for x in range(5, 13))
    for row, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
        assert text(b, 3 + row, 2 + 14, 2 + 17) == name
        assert all(b.get(x, 3 + row).fg == C["fg2"] for x in range(16, 19))
    for row in (1, 3, 5, 6):
        assert text(b, 3 + row, 2, 2 + 18).strip() == ""


def test_month_labels_sit_over_the_week_with_the_first():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(), None, "octant", None)
    months = text(b, 1)
    names = {date(2025, 12, 1): "Dec", date(2026, 1, 1): "2026", date(2026, 2, 1): "Feb", date(2026, 6, 1): "Jun",
             date(2026, 9, 1): "Sep", date(2026, 12, 1): "Dec"}
    for first, name in names.items():
        x = square_x(first)
        assert months[x:x + len(name)] == name, first
    assert months.split() == ["Dec", "2026", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    # the grid starts on Monday 24 November 2025, but December is the very next column: no room to name November
    assert months[:20].strip() == "" and square_x(date(2025, 12, 1)) == 20
    assert all(b.get(x, 1).fg == C["fg2"] for x in range(128) if months[x] != " ")


def test_the_first_column_names_its_month_when_the_next_label_is_two_columns_on():
    last = TODAY + timedelta(days=14)
    days = [(last - timedelta(days=384 - i), 1) for i in range(385)]
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, days, None, "octant", None)
    months = text(b, 1)
    assert months[18:21] == "Dec"                               # Monday 8 December 2025
    assert months[24:28] == "2026" and square_x(date(2026, 1, 1), last) == 24
    assert months.split()[:3] == ["Dec", "2026", "Feb"]


def test_the_first_column_is_not_named_when_its_day_is_not_in_the_data():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year()[-200:], None, "octant", None)
    assert text(b, 1).split()[0] == "Jun"                       # the data starts on 24 May 2026


def test_a_label_that_would_pass_the_right_edge_is_left_out():
    last = date(2026, 3, 1)     # a Sunday, and the first of its month: the label would need three cells
    days = [(last - timedelta(days=399 - i), 1) for i in range(400)]
    b = Buffer(130, 9)
    draw_calendar(b, 0, 0, 128, days, None, "half", None)
    assert text(b, 1, 124, 130).strip() == ""
    assert "Feb" in text(b, 1) and "Mar" in text(b, 1)      # March of the year before is there


# ── colours ──

def test_five_steps_from_bg2_toward_fg1():
    assert RAMP == [0.2, 0.38, 0.57, 0.78, 1]
    values = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: values[384 - i] if i > 373 else 0), None, "octant", None)
    want = [C["bg2"]] + [mix(C["bg2"], C["fg1"], RAMP[lv - 1]) for lv in (1, 1, 2, 2, 3, 3, 4, 4, 5, 5)]
    for back, colour in enumerate(want):
        day = TODAY - timedelta(days=back)
        x = square_x(day)
        assert b.get(x, 2 + day.weekday()).fg == colour, back
        assert b.get(x + 1, 2 + day.weekday()).fg == colour, back
    assert len(set(want)) == 6 and want[-1] == C["fg1"]


@pytest.mark.parametrize("harness", ["claude", "opencode", "codex", "muse", "gemini"])
def test_a_harness_filter_takes_the_harness_colour(harness):
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: i % 50), harness, "octant", None)
    seen = {b.get(x, y).fg for y in range(2, 9) for x in range(18, 128)}
    steps = {mix(C["bg2"], C[harness], t) for t in RAMP}
    assert seen == steps | {C["bg2"], C["fg1"]}     # fg1 is the untouched cell after today, not a square
    assert C[harness] in seen
    key = {b.get(x, 0).fg for x in range(128) if b.get(x, 0).ch == "▆"}
    assert key == steps


def test_all_harnesses_is_fg1_under_either_name():
    a, b = Buffer(128, 9), Buffer(128, 9)
    draw_calendar(a, 0, 0, 128, year(), None, "octant", None)
    draw_calendar(b, 0, 0, 128, year(), "all", "octant", None)
    assert [a.get(x, y) for y in range(9) for x in range(128)] == [b.get(x, y) for y in range(9) for x in range(128)]
    assert C["fg1"] in {a.get(x, y).fg for y in range(2, 9) for x in range(18, 128, 2)}


def test_colours_are_tokens_or_ramp_steps():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(), "codex", "sextant", TODAY - timedelta(days=9))
    allowed = {C["rule"], C["fg0"], C["fg1"], C["fg2"], C["bg2"], C["accent"]} | {mix(C["bg2"], C["codex"], t) for t in RAMP}
    assert {b.get(x, y).fg for y in range(9) for x in range(128)} <= allowed
    assert {b.get(x, y).bg for y in range(9) for x in range(128)} == {C["bg0"]}


def test_the_background_under_the_squares_is_kept():
    b = Buffer(128, 9)
    b.fill(0, 0, 128, 9, C["water"])
    draw_calendar(b, 0, 0, 128, year(), None, "octant", TODAY)
    assert {b.get(x, y).bg for y in range(9) for x in range(128)} == {C["water"]}


# ── the selected day ──

def test_only_the_selected_day_is_accent():
    day = TODAY - timedelta(days=40)
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(), None, "octant", day)
    accent = {(x, y) for y in range(9) for x in range(128) if b.get(x, y).fg == C["accent"]}
    x = square_x(day)
    assert accent == {(x, 2 + day.weekday()), (x + 1, 2 + day.weekday())}


def test_the_rule_names_the_selected_day_and_its_total():
    day = date(2026, 12, 3)
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: 87_300_000 if i == 378 else i), None, "octant", day)
    line = text(b, 0)
    assert line.endswith("─ Thu 3 Dec 2026   87.3M ──")
    at = line.index("Thu")
    assert all(b.get(x, 0).fg == C["fg1"] and not b.get(x, 0).bold for x in range(at, at + 14))
    at = line.index("87.3M")
    assert all(b.get(x, 0).fg == C["fg0"] and b.get(x, 0).bold for x in range(at, at + 5))
    assert "less" not in line


def test_the_total_is_written_by_the_callers_formatter():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: 12.5), None, "octant", TODAY, fmt=lambda v: f"${v:.2f}")
    assert text(b, 0).endswith("─ Wed 9 Dec 2026   $12.50 ──")


def test_with_no_day_selected_the_rule_has_the_key():
    for gs, sq in (("octant", "▆" + mosaic_char("octant", 0b01010100)), ("half", "■ ")):
        b = Buffer(128, 9)
        draw_calendar(b, 0, 0, 128, year(), None, gs, None)
        line = text(b, 0)
        assert line.endswith("─ less " + sq * 5 + " more ──"), gs
        at = line.index("less") + 5
        assert [b.get(at + 2 * i, 0).fg for i in range(5)] == [mix(C["bg2"], C["fg1"], t) for t in RAMP]
        assert b.get(line.index("less"), 0).fg == C["fg2"] and b.get(line.index("more"), 0).fg == C["fg2"]


@pytest.mark.parametrize("day", [TODAY + timedelta(days=1), TODAY - timedelta(days=384), date(2020, 1, 1)])
def test_a_selected_day_that_is_not_shown_selects_nothing(day):
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(), None, "octant", day)
    assert "less" in text(b, 0)
    assert not any(b.get(x, y).fg == C["accent"] for y in range(9) for x in range(128))


def test_a_click_on_a_square_names_its_day():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(), None, "half", None)
    day = TODAY - timedelta(days=100)
    x = square_x(day)
    assert b.hit_at(x, 2 + day.weekday()) == b.hit_at(x + 1, 2 + day.weekday()) == "day:" + day.isoformat()
    assert b.hit_at(square_x(TODAY), 2 + 3) is None     # tomorrow
    assert b.hit_at(5, 0) is None and b.hit_at(14, 2) is None


# ── what the calendar must cope with ──

def test_fewer_days_than_the_grid_are_blank_before_the_data():
    days = year()[-30:]
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, days, None, "octant", None)
    first = days[0][0]
    shown = {(x, y) for y in range(2, 9) for x in range(18, 128, 2) if b.get(x, y).ch != " "}
    assert len(shown) == 30
    assert min(x for x, _ in shown) == square_x(first)
    assert (square_x(first), 2 + first.weekday()) in shown
    assert text(b, 2, 18, square_x(first)).strip() == ""
    assert "Dec" in text(b, 1) and text(b, 1, 0, square_x(first)).strip() == ""
    assert all(b.claimed(x, y) for y in range(1, 9) for x in range(13, 128))    # still one block for the water


def test_an_all_zero_year_is_all_bg2():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: 0), "claude", "octant", None)
    squares = [b.get(x, y) for y in range(2, 9) for x in range(18, 128) if b.get(x, y).ch != " "]
    assert len(squares) == 2 * (54 * 7 + 3)
    assert {c.fg for c in squares} == {C["bg2"]}
    assert text(b, 0).endswith(" more ──")


def test_an_all_zero_year_can_hold_the_selected_day():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, year(lambda i: 0), None, "octant", TODAY)
    assert text(b, 0).endswith("─ Wed 9 Dec 2026   0 ──")
    assert b.get(square_x(TODAY), 2 + 2).fg == C["accent"]


def test_no_days_at_all():
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, [], None, "octant", TODAY)
    assert text(b, 0).startswith("── activity ─") and text(b, 0).endswith(" more ──")
    assert text(b, 2, 14, 17) == "Mon"
    assert all(text(b, y, 18).strip() == "" for y in range(1, 9))


@pytest.mark.parametrize("w", [80, 60, 40, 21, 20])
def test_a_narrow_width_shows_the_weeks_that_fit(w):
    b = Buffer(w + 6, 9)
    draw_calendar(b, 3, 0, w, year(), None, "octant", None)
    weeks = weeks_fit(w)
    for y in range(9):
        assert text(b, y, 0, 3).strip() == "" and text(b, y, 3 + w).strip() == "", y
    assert b.get(3 + 18 + (weeks - 1) * 2, 2).ch == "▆" and b.get(3 + 18, 2).ch == "▆"
    assert sum(1 for x in range(b.cols) if b.get(x, 2).ch == "▆") == weeks
    # the last column is still this week
    assert b.get(3 + 18 + (weeks - 1) * 2, 2 + 2).ch == "▆" and b.get(3 + 18 + (weeks - 1) * 2, 2 + 3).ch == " "
    assert text(b, 0, 3).startswith("── activity ")


@pytest.mark.parametrize("w", [19, 12, 5, 0])
def test_too_narrow_for_a_week_is_only_the_rule(w):
    b = Buffer(40, 9)
    draw_calendar(b, 0, 0, w, year(), None, "octant", TODAY)
    assert text(b, 0, 0, w).startswith("──"[:w]) and " " not in text(b, 0, 0, min(w, 2))
    assert text(b, 0, w).strip() == ""
    assert all(text(b, y).strip() == "" for y in range(1, 9))


def test_levels_follow_the_days_shown_not_the_days_given():
    # 100 old days of huge numbers lie before the grid: they must not push the year shown into the bottom step
    old = [(TODAY - timedelta(days=484 - i), 10 ** 12) for i in range(100)]
    b = Buffer(128, 9)
    draw_calendar(b, 0, 0, 128, old + year(lambda i: i + 1), None, "octant", None)
    assert b.get(square_x(TODAY), 2 + 2).fg == C["fg1"]


def test_a_buffer_too_small_clips_the_drawing():
    b = Buffer(60, 4)
    draw_calendar(b, -10, -1, 128, year(), None, "octant", TODAY)     # no error
    assert text(b, 1).strip()


def test_it_draws_nothing_outside_its_nine_rows():
    b = Buffer(134, 13)
    draw_calendar(b, 3, 2, 128, year(), None, "octant", TODAY)
    for y in (0, 1, 11, 12):
        assert text(b, y).strip() == "" and not any(b.claimed(x, y) for x in range(134))
    for y in range(2, 11):
        assert text(b, y, 0, 3).strip() == "" and text(b, y, 131).strip() == ""
        assert not b.claimed(2, y) and not b.claimed(131, y)
