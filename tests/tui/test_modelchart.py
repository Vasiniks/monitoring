"""The per-model charts: the area levels, the time axis, the drawing and today's growth.

The goldens come from the mockup itself: ``getGraph`` and ``drawModels`` of
mockups/v4/r6-fish/index.html (lines 1048-1122), with its grid, ``rule``, ``mix``, ``series``,
``pctStr`` and date helpers and ``fmtTokens`` of mockups/v4/shared/data.js, run under Node on the
series of ``demo_series``. ``modelchart_golden.json`` keeps, per case, the rule, the first chart's
two rows and the axis in full, the SHA-256 of all rows of text (trailing spaces cut, joined by
newlines) and of every cell's colour (a row is its cells' colours joined by commas), the colours of
the cells that hold a character, the bold cells, the span claimed in each row and the click
targets. The narrow cases run the same code with ``LW`` and ``MOD.pw`` set to the narrower grid,
which the mockup itself never shows.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from agentmon.query import fmt_tokens
from agentmon.tui.cells import Buffer
from agentmon.tui.modelchart import GROW_SECONDS, TodayGrow, area_levels, axis_ticks, draw_model_charts, short_model
from agentmon.tui.palette import C, mix

GOLDEN = json.loads((Path(__file__).parent / "modelchart_golden.json").read_text())
TODAY = date(2026, 12, 9)
MODELS = [("claude-opus-5-5", "claude"), ("claude-sonnet-5-5", "claude"), ("gpt-5.5-codex", "codex"),
          ("muse-spark-1.3", "muse"), ("gemini-3-pro", "gemini"), ("claude-haiku-5", "claude"),
          ("deepseek-v4.1-reasoner-preview", "opencode")]
SCALES = [240_000_000, 90_000_000, 30_000_000, 12_000_000, 4_000_000, 900_000, 40_000]
# How the mockup tells one harness's models apart: the hue blended toward fg0 or bg0, by the model's place.
STEPS = [None, ("fg0", 0.36), ("bg0", 0.36), ("bg0", 0.6), ("fg0", 0.62)]
VB = " ▁▂▃▄▅▆▇█"


def demo_series(n_bins: int, seed: int, sparse: bool = False) -> list[list[int]]:
    """A series of ``n_bins`` for each of MODELS, each model about a third of the one before.

    ``sparse`` empties one bin in three, the last one of the first model among them.
    """
    out = []
    s = seed
    for k, scale in enumerate(SCALES):
        row = []
        for i in range(n_bins):
            s = (s * 1103515245 + 12345) % 2 ** 31
            v = scale * (150 + s % 1000) // 1000
            if sparse and (s % 3 == 0 or (k == 0 and i == n_bins - 1)):
                v = 0
            row.append(v)
        out.append(row)
    return out


def day_bins(n: int, last: date = TODAY) -> list[float]:
    """The local midnights of ``n`` days ending on ``last``."""
    days = [last - timedelta(days=n - 1 - i) for i in range(n)]
    return [datetime(d.year, d.month, d.day).timestamp() for d in days]


def hour_bins(n: int, last: datetime = datetime(2026, 12, 9, 14)) -> list[float]:
    return [last.timestamp() - 3600 * (n - 1 - i) for i in range(n)]


def make_rows(series: list[list[float]], models=MODELS, lit_from: int = 0) -> list[dict]:
    """Rows as ``Query.model_series`` returns them: models with usage in the range, the largest first."""
    rows = []
    for (model, harness), s in zip(models, series):
        value = sum(s[lit_from:])
        if value > 0:
            rows.append({"model": model, "harness": harness, "tokens": value, "value": float(value),
                         "peak": float(max(s)), "series": [float(v) for v in s]})
    rows.sort(key=lambda r: -r["value"])
    grand = sum(r["value"] for r in rows) or 1.0
    for r in rows:
        r["share"] = r["value"] / grand
    return rows


def simple_rows(k: int = 6, series=(1, 2, 3, 4, 5)) -> list[dict]:
    rows = [{"model": f"m{i}", "harness": "claude", "tokens": (k - i) * 1000, "value": float((k - i) * 1000),
             "peak": float(max(series)), "series": [float(v) for v in series]} for i in range(k)]
    total = sum(r["value"] for r in rows)
    for r in rows:
        r["share"] = r["value"] / total
    return rows


def text(buf: Buffer, y: int, x0: int = 0, x1: int | None = None) -> str:
    return "".join(buf.get(x, y).ch for x in range(x0, buf.cols if x1 is None else x1))


def column_level(buf: Buffer, x: int, y: int) -> int:
    """The height, 0 to 16, of the area in column ``x`` of the chart whose first row is ``y``."""
    bottom = buf.get(x, y + 1)
    if bottom.fg == C["bg2"]:           # the baseline of an empty stretch
        assert bottom.ch == "▁" and buf.get(x, y).ch == " "
        return 0
    return VB.index(buf.get(x, y).ch) + VB.index(bottom.ch)


# ── the brief's tests (the height follows ruling R2: the axis is on the last chart's third row) ──

def test_area_levels_peak_is_16():
    lv = area_levels([0, 5, 10], 3, 10)
    assert lv[-1] == 16 and lv[0] == 0


def test_draw_models_empty():
    b = Buffer(128, 20)
    used = draw_model_charts(b, 0, 0, 128, [], [], 5, True)
    assert "no usage in this range" in "".join(b.get(i, 2).ch for i in range(128)) and used >= 3


def test_draw_models_rows_and_axis():
    rows = [{"model": f"m{i}", "harness": "claude", "tokens": 10 - i, "share": .2, "peak": 5,
             "series": [1, 2, 3, 4, 5]} for i in range(6)]
    b = Buffer(128, 20)
    used = draw_model_charts(b, 0, 0, 128, rows, [0, 1, 2, 3, 4], 5, True)
    assert used == 2 + 5 * 3


# ── area_levels ──

def test_area_levels_interpolates_between_points():
    # column centres fall at -0.25, 0.25, 0.75 and 1.25 points: 0, 2.5, 7.5 and 10 of 10
    assert area_levels([0, 10], 4, 10) == [0, 4, 12, 16]
    assert area_levels([10, 0, 10], 3, 10) == [16, 0, 16]      # one column per point: the points themselves
    assert area_levels([7], 5, 7) == [16] * 5                  # one point is a level line


def test_area_levels_rounding_and_limits():
    assert area_levels([17, 17], 2, 32) == [9, 9]              # 8.5 rounds up, as Math.round does
    assert area_levels([1, 1000], 2, 1000)[0] == 1             # anything above zero shows
    assert area_levels([0, 0], 2, 10) == [0, 0]
    assert area_levels([30, 10], 2, 10) == [16, 16]            # above the peak stops at the top
    assert area_levels([-5, 10], 2, 10)[0] == 0
    assert area_levels([None, 10], 2, 10)[0] == 0


def test_area_levels_degenerate():
    assert area_levels([], 4, 10) == [0, 0, 0, 0]
    assert area_levels([1, 2], 0, 2) == []
    assert area_levels([1, 2], 3, 0) == [0, 0, 0]              # no peak: nothing to scale to


def test_area_levels_more_points_than_columns_keeps_peaks():
    series = [0.0] * 300
    series[137] = 50.0
    series[299] = 25.0
    lv = area_levels(series, 100, 50)
    assert lv[45] == 16 and lv[99] == 8                        # the spike and the last point are both shown
    assert sum(1 for v in lv if v) == 2
    hours = [float(i % 8 == 3) for i in range(45 * 24)]        # one busy hour in eight, 45 days of hours
    assert area_levels(hours, 100, 1) == [16] * 100            # every column covers ten or eleven hours


# ── the drawing ──

def test_rule_names_the_count_the_unit_and_the_scale():
    b = Buffer(128, 20)
    draw_model_charts(b, 0, 0, 128, simple_rows(10), day_bins(5), 5, True)
    assert text(b, 0).startswith("── models ──")
    assert text(b, 0).endswith(" top 5 of 10 · tokens per day · each row to its own peak ──")
    b = Buffer(128, 20)
    draw_model_charts(b, 0, 0, 128, simple_rows(10), day_bins(5), 5, False)
    assert text(b, 0).endswith(" top 5 of 10 · tokens per day · one scale for all five ──")
    b = Buffer(128, 20)
    draw_model_charts(b, 0, 0, 128, simple_rows(3), day_bins(5), 5, False, unit="cost per day")
    assert text(b, 0).endswith("─ cost per day · one scale for all three ──")      # nothing left out: no count
    b = Buffer(128, 20)
    draw_model_charts(b, 0, 0, 128, simple_rows(6), hour_bins(24), 2, True, unit="output per hour")
    assert text(b, 0).endswith(" top 2 of 6 · output per hour · last 24 hours · each row to its own peak ──")
    rule_colours = {b.get(x, 0).fg for x in range(128) if b.get(x, 0).ch not in " ─"}
    assert rule_colours == {C["fg1"], C["fg2"]}
    plain = "─ tokens per hour · each row to its own peak ──"
    for bins, own, want in [(hour_bins(96), False, "─ tokens per hour · last 96 hours · one scale for both ──"),
                            (hour_bins(168), True, plain),                              # too many to count in hours
                            (hour_bins(24, datetime(2026, 12, 1, 9)), True, plain)]:    # a past day: not the last
        b = Buffer(128, 20)
        draw_model_charts(b, 0, 0, 128, simple_rows(2, [1] * len(bins)), bins, 5, own, unit="tokens per hour",
                          now=datetime(2026, 12, 9, 14, 30).timestamp())
        assert text(b, 0).endswith(want), want
    b = Buffer(128, 20)
    draw_model_charts(b, 0, 0, 128, simple_rows(1), day_bins(5), 5, False)
    assert text(b, 0).endswith("─ tokens per day ──")              # one row has nothing to share a scale with


def test_rows_used_follow_the_models_shown():
    for k, n, want in [(6, 5, 17), (3, 5, 11), (1, 5, 5), (6, 2, 8), (6, 0, 3)]:
        b = Buffer(128, 24)
        assert draw_model_charts(b, 0, 0, 128, simple_rows(k), day_bins(5), n, True) == want, (k, n)


def test_a_row_names_the_model_its_peak_its_total_and_its_share():
    rows = make_rows([[10_000_000, 244_300_000, 0], [1_200, 0, 300], [5, 5, 5]],
                     [("claude-opus-5-5", "claude"), ("a-model-with-a-very-long-name", "codex"), ("local", "ollama")])
    b = Buffer(140, 24)
    draw_model_charts(b, 4, 3, 128, rows, day_bins(3), 5, True)
    y = 5                                                       # the rule, an empty row, then the first chart
    assert text(b, 4).strip() == ""
    assert text(b, y, 4, 22) == "██ opus-5-5       " and text(b, y + 1, 4, 22) == "   peak 244M      "
    assert [b.get(x, y).fg for x in (4, 5)] == [C["claude"]] * 2
    assert all(b.get(x, y).fg == C["fg0"] and b.get(x, y).bold for x in range(7, 15))
    assert all(b.get(x, y + 1).fg == C["fg2"] and not b.get(x, y + 1).bold for x in range(7, 16))
    assert text(b, y, 122, 132) == "      254M" and text(b, y + 1, 122, 132) == "      100%"
    assert all(b.get(x, y).fg == C["fg0"] and b.get(x, y).bold for x in range(128, 132))
    assert all(b.get(x, y + 1).fg == C["fg2"] for x in range(128, 132))
    # the second row: plain text colour, the name cut inside the gutter, its own harness colour
    assert text(b, y + 3, 4, 22) == "██ a-model-with-… " and text(b, y + 4, 4, 22) == "   peak 1.2K      "
    assert b.get(4, y + 3).fg == C["codex"] and b.get(7, y + 3).fg == C["fg1"] and not b.get(7, y + 3).bold
    assert text(b, y + 3, 122, 132) == "      1.5K" and text(b, y + 4, 122, 132) == "       <1%"
    assert b.get(131, y + 3).fg == C["fg1"] and not b.get(131, y + 3).bold
    # a harness outside the five is plain text colour, swatch and area alike
    assert b.get(4, y + 6).fg == C["fg1"]
    assert {b.get(x, y + 7).fg for x in range(22, 122)} == {C["fg1"]}
    assert text(b, y + 6, 122, 132) == "        15" and text(b, y + 7, 4, 22) == "   peak 5         "


def test_the_area_is_eighth_blocks_over_two_rows_in_the_harness_colour():
    rows = make_rows([[0, 4, 8, 12, 16]], [("gemini-3-pro", "gemini")])
    b = Buffer(128, 8)
    draw_model_charts(b, 0, 0, 128, rows, day_bins(5), 5, True)
    want = area_levels([0, 4, 8, 12, 16], 100, 16)
    assert [column_level(b, 18 + c, 2) for c in range(100)] == want
    assert want[0] == 0 and want[-1] == 16 and sorted(want) == want
    for c, e in enumerate(want):
        top, bottom = b.get(18 + c, 2), b.get(18 + c, 3)
        if e == 0:
            assert (top.ch, bottom.ch, bottom.fg) == (" ", "▁", C["bg2"])       # the baseline of an empty stretch
        elif e <= 8:
            assert (top.ch, bottom.ch, bottom.fg) == (" ", VB[e], C["gemini"])
        else:
            assert (top.ch, bottom.ch, top.fg, bottom.fg) == (VB[e - 8], "█", C["gemini"], C["gemini"])
    assert text(b, 2, 118, 122).strip() == "" and text(b, 3, 16, 18).strip() == ""    # the plot is 100 columns


def test_each_row_to_its_own_peak_or_one_scale_for_all():
    rows = make_rows([[100, 200, 400], [10, 20, 100]], MODELS[:2])
    own, shared = Buffer(128, 12), Buffer(128, 12)
    draw_model_charts(own, 0, 0, 128, rows, day_bins(3), 5, True)
    draw_model_charts(shared, 0, 0, 128, rows, day_bins(3), 5, False)
    for b in (own, shared):
        assert max(column_level(b, x, 2) for x in range(18, 118)) == 16
    assert max(column_level(own, x, 5) for x in range(18, 118)) == 16
    assert max(column_level(shared, x, 5) for x in range(18, 118)) == 4       # 100 of 400
    assert "peak 100" in text(shared, 6)                                        # the label stays the row's own peak


def test_today_grow_scales_the_last_bin_only():
    rows = make_rows([[8, 8, 8, 8, 16]], MODELS[:1])
    levels = {}
    for g in (1.0, 0.5, 0.0):
        b = Buffer(128, 8)
        draw_model_charts(b, 0, 0, 128, rows, day_bins(5), 5, True, g)
        levels[g] = [column_level(b, x, 2) for x in range(18, 118)]
    assert levels[1.0][-1] == 16 and levels[0.5][-1] == 8 and levels[0.0][-1] == 0
    assert levels[1.0][:70] == levels[0.5][:70] == levels[0.0][:70] == [8] * 70   # up to the fourth day: untouched
    assert levels[0.5][70:] == [8] * 30                                           # 16 at half is the level before it


def test_days_before_the_range_are_bg3():
    rows = make_rows(demo_series(30, 7)[:2], MODELS[:2], lit_from=23)
    b = Buffer(128, 12)
    draw_model_charts(b, 0, 0, 128, rows, day_bins(30), 5, True, lit_from=23)
    for y in (2, 3, 5, 6):
        fgs = [b.get(x, y).fg for x in range(18, 118) if b.get(x, y).ch != " "]
        assert set(fgs) == {C["bg3"], C["claude"]}
    assert b.get(18 + 76, 3).fg == C["bg3"] and b.get(18 + 77, 3).fg == C["claude"]   # day 23 starts at column 76.7
    assert b.get(0, 2).fg == C["claude"]                                              # the swatch stays lit


def test_a_row_may_carry_its_own_colour():
    step = mix(C["claude"], C["fg0"], 0.36)
    rows = make_rows([[1, 2, 3]], MODELS[:1])
    rows[0]["color"] = step
    b = Buffer(128, 8)
    draw_model_charts(b, 0, 0, 128, rows, day_bins(3), 5, True)
    assert b.get(0, 2).fg == step and {b.get(x, 3).fg for x in range(18, 118)} == {step}


def test_fmt_writes_totals_and_peaks():
    rows = make_rows([[1.5, 2.25, 0.5]], MODELS[:1])
    b = Buffer(128, 8)
    draw_model_charts(b, 0, 0, 128, rows, day_bins(3), 5, True, unit="cost per day", fmt=lambda v: f"${v:.2f}")
    assert text(b, 2).endswith(" $4.25") and "peak $2.25" in text(b, 3)


def test_default_format_is_fmt_tokens_with_k():
    rows = make_rows([[1_234, 99_940, 812_400]], MODELS[:1])
    b = Buffer(128, 8)
    draw_model_charts(b, 0, 0, 128, rows, day_bins(3), 5, True)
    assert text(b, 2).endswith(" " + fmt_tokens(913_574)) and fmt_tokens(913_574) == "914K"
    assert "peak 812K" in text(b, 3)


def test_colours_are_tokens_and_the_accent_is_only_today():
    rows = make_rows(demo_series(30, 3))
    b = Buffer(140, 30)
    used = draw_model_charts(b, 4, 2, 128, rows, day_bins(30), 5, True)
    cells = [(x, y, b.get(x, y)) for y in range(30) for x in range(140)]
    assert {c.bg for _, _, c in cells} == {C["bg0"]}
    harness = {C[h] for _, h in MODELS}
    assert {c.fg for _, _, c in cells if c.ch != " "} <= {C["rule"], C["fg0"], C["fg1"], C["fg2"], C["bg2"],
                                                         C["accent"]} | harness
    accent = [(x, y) for x, y, c in cells if c.fg == C["accent"] and c.ch != " "]
    axis = 2 + used - 1
    assert accent == [(x, axis) for x in range(117, 122)] and text(b, axis, 117, 122) == "today"
    # nothing outside the block
    assert all(c.ch == " " for x, y, c in cells if not (4 <= x < 132 and 2 <= y < 2 + used))


def test_the_block_is_claimed_and_opens_the_models_tab():
    rows = make_rows(demo_series(30, 3))
    b = Buffer(140, 30)
    used = draw_model_charts(b, 4, 2, 128, rows, day_bins(30), 5, True)
    assert used == 17
    for y in [2] + list(range(4, 19)):                                 # the rule and the fifteen chart rows
        assert all(b.claimed(x, y) for x in range(4, 132)), y
        assert not b.claimed(3, y) and not b.claimed(132, y)
    assert not any(b.claimed(x, y) for x in range(140) for y in (1, 3, 19))
    for i in range(5):
        y = 4 + i * 3
        assert b.hit_at(4, y) == b.hit_at(131, y + 1) == "tab:4"
        assert b.hit_at(60, y + 2) is None and b.hit_at(3, y) is None and b.hit_at(132, y) is None
    assert b.hit_at(60, 2) is None


def test_empty_range():
    b = Buffer(140, 12)
    used = draw_model_charts(b, 4, 2, 128, [], day_bins(30), 5, True)
    assert used == 3
    assert text(b, 2).rstrip().endswith(" tokens per day ──") and "peak" not in text(b, 2)
    assert text(b, 4, 22, 44) == "no usage in this range"
    assert {b.get(x, 4).fg for x in range(22, 44) if b.get(x, 4).ch != " "} == {C["fg2"]}
    assert all(b.get(x, y).ch == " " for y in range(12) for x in range(140) if y not in (2, 4))
    assert b.hit_at(30, 4) is None


def test_narrow_and_tiny_widths_do_not_spill():
    rows = make_rows(demo_series(30, 3))
    for w in (90, 60, 40, 28, 12, 3):
        b = Buffer(w + 8, 24)
        used = draw_model_charts(b, 4, 1, w, rows, day_bins(30), 5, True)
        assert used == 17
        assert all(b.get(x, y).ch == " " for y in range(24) for x in range(w + 8)
                   if not (4 <= x < 4 + w and 1 <= y < 18)), w
    b = Buffer(98, 24)
    draw_model_charts(b, 4, 1, 90, rows, day_bins(30), 5, True)
    assert text(b, 3, 4, 22) == "██ opus-5-5       " and text(b, 3, 22, 84).strip("█▁▂▃▄▅▆▇ ") == ""
    assert text(b, 3, 84, 94).strip() == fmt_tokens(rows[0]["value"])


def test_a_short_buffer_clips():
    b = Buffer(128, 6)
    assert draw_model_charts(b, 0, 0, 128, simple_rows(6), day_bins(5), 5, True) == 17


def test_short_model():
    assert short_model("claude-opus-5-5") == "opus-5-5"
    assert short_model("gpt-5.5-codex") == "gpt-5.5-codex" and short_model("my-claude-proxy") == "my-claude-proxy"
    assert short_model(None) == "" and short_model("") == ""


# ── the time axis ──

def labels(ticks) -> list[str]:
    return [s for _, s, _ in ticks]


def test_ticks_thirty_days_go_back_by_weeks_from_today():
    t = axis_ticks(day_bins(30), 100)
    assert t == [(1, "Nov 11", False), (8, "Nov 18", False), (15, "Nov 25", False), (22, "Dec 02", False),
                 (29, "today", True)]


def test_ticks_ninety_days_name_the_months():
    assert axis_ticks(day_bins(90), 100) == [(20, "Oct", False), (51, "Nov", False), (81, "Dec", False),
                                             (89, "today", True)]
    assert labels(axis_ticks(day_bins(90, date(2027, 2, 10)), 100)) == ["Dec", "Jan", "Feb", "today"]


def test_ticks_a_week_names_every_day():
    assert labels(axis_ticks(day_bins(7), 100)) == ["Dec 03", "Dec 04", "Dec 05", "Dec 06", "Dec 07", "Dec 08", "today"]
    assert labels(axis_ticks(day_bins(12), 100)) == ["Nov 29", "Dec 01", "Dec 03", "Dec 05", "Dec 07", "today"]
    assert labels(axis_ticks(day_bins(7), 40)) == ["Dec 03", "Dec 05", "Dec 07", "today"]
    assert axis_ticks(day_bins(1), 100) == [(0, "today", True)]
    assert axis_ticks([], 100) == []


def test_ticks_long_ranges_name_months_then_quarters_and_january_is_the_year():
    year = labels(axis_ticks(day_bins(365), 100))
    assert year == ["2026", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "today"]
    two = labels(axis_ticks(day_bins(800), 100))
    assert two == ["Oct", "2025", "Apr", "Jul", "Oct", "2026", "Apr", "Jul", "Oct", "today"]
    assert labels(axis_ticks(day_bins(3000), 100))[-4:] == ["2024", "2025", "2026", "today"]


def test_ticks_hours():
    day = axis_ticks(hour_bins(24), 100)
    assert day == [(3, "18:00", False), (9, "00:00", False), (15, "06:00", False), (21, "12:00", False),
                   (23, "now", True)]
    four = axis_ticks(hour_bins(96), 100)
    assert four == [(9, "Sun", False), (33, "Mon", False), (57, "Tue", False), (81, "Wed", False), (95, "now", True)]
    month = labels(axis_ticks(hour_bins(720), 100))
    assert month[0] == "Nov 10" and month[-2:] == ["Dec 09", "now"] and len(month) == 31


def test_ticks_a_last_bin_that_is_not_now_gets_its_own_label():
    noon = datetime(2026, 12, 9, 12).timestamp()
    assert axis_ticks(day_bins(30), 100, now=noon)[-1] == (29, "today", True)
    past = axis_ticks(day_bins(30, date(2026, 12, 1)), 100, now=noon)
    assert past[-1] == (29, "Dec 01", False) and not any(cur for _, _, cur in past)
    assert axis_ticks(hour_bins(24), 100, now=datetime(2026, 12, 9, 14, 59).timestamp())[-1] == (23, "now", True)
    assert axis_ticks(hour_bins(24), 100, now=datetime(2026, 12, 9, 15, 0).timestamp())[-1] == (23, "14:00", False)


def test_axis_is_drawn_under_the_last_chart():
    rows = make_rows(demo_series(30, 3))
    b = Buffer(128, 20)
    used = draw_model_charts(b, 0, 0, 128, rows, day_bins(30), 5, True)
    axis = text(b, used - 1)
    assert axis.split() == ["Nov", "11", "Nov", "18", "Nov", "25", "Dec", "02", "today"]
    assert axis.index("Nov 11") == 18 + int(1.5 / 30 * 100) - 3       # centred on its day
    assert axis.rstrip().endswith("today") and len(axis.rstrip()) == 118   # today ends with the plot
    assert {b.get(x, used - 1).fg for x in range(18, 113) if axis[x] != " "} == {C["fg2"]}
    assert text(b, used - 2).strip() != "" and text(b, used - 3).strip() != ""   # the last chart's two rows


def test_axis_drops_labels_that_would_touch():
    rows = make_rows(demo_series(30, 3))
    b = Buffer(60, 20)
    used = draw_model_charts(b, 0, 0, 60, rows, day_bins(30), 5, True)     # a plot of 32 columns
    assert text(b, used - 1).split() == ["Nov", "11", "Nov", "25", "today"]
    past = Buffer(128, 20)
    noon = datetime(2026, 12, 9, 12).timestamp()
    used = draw_model_charts(past, 0, 0, 128, rows, day_bins(30, date(2026, 12, 1)), 5, True, now=noon)
    axis = text(past, used - 1)
    assert axis.rstrip().endswith("Dec 01") and "today" not in axis
    assert not any(past.get(x, y).fg == C["accent"] for x in range(128) for y in range(20))


# ── today's growth ──

def test_today_grow_starts_still_and_eases_out():
    g = TodayGrow()
    assert g.update(1000, 10.0, "k") == 1.0
    assert g.update(1000, 10.5, "k") == 1.0
    assert g.update(2000, 11.0, "k") == pytest.approx(0.5)                # the old total, as a part of the new
    mid = g.update(2000, 11.0 + GROW_SECONDS / 2, "k")
    assert mid == pytest.approx(0.5 + 0.5 * (1 - 0.5 ** 3))               # ease-out cubic: most of the way at half time
    assert g.update(2000, 11.0 + GROW_SECONDS, "k") == 1.0
    assert g.update(2000, 99.0, "k") == 1.0
    assert GROW_SECONDS == pytest.approx(0.18)


def test_today_grow_a_change_mid_way_starts_from_where_it_was():
    g = TodayGrow()
    g.update(1000, 0.0)
    g.update(2000, 1.0)
    shown = 2000 * g.update(2000, 1.0 + GROW_SECONDS / 2)
    assert g.update(4000, 1.0 + GROW_SECONDS / 2) == pytest.approx(shown / 4000)
    assert g.update(4000, 2.0) == 1.0


def test_today_grow_other_filters_or_nothing_today_do_not_animate():
    g = TodayGrow()
    g.update(1000, 0.0, ("all", "30d"))
    assert g.update(5000, 1.0, ("claude", "30d")) == 1.0                   # a filter change simply redraws
    assert g.update(0, 2.0, ("claude", "30d")) == 1.0
    assert g.update(0, 2.1, ("claude", "30d")) == 1.0
    assert g.update(800, 3.0, ("claude", "30d")) == 0.0                    # the day's first tokens grow from nothing
    assert g.update(800, 3.0 + GROW_SECONDS, ("claude", "30d")) == 1.0


# ── the mockup's own drawing ──

def golden_case(g: dict):
    hourly = g["view"] == "hourly" or g["range"] == "24h"
    nb = (24 if g["range"] == "24h" else 96) if hourly else (90 if g["range"] == "90d" else 30)
    if hourly:
        bins = hour_bins(nb, datetime.fromisoformat(g["last"]))
    else:
        bins = day_bins(nb, date.fromisoformat(g["last"]))
    lit_from = nb - 7 if g["range"] == "7d" and not hourly else 0
    models = MODELS[:g["models"]]
    series = demo_series(nb, g["seed"], g["sparse"])[:len(models)]
    for k in g["zero"]:
        series[k] = [0] * nb
    if g["harness"]:
        keep = [i for i, (_, h) in enumerate(models) if h == g["harness"]]
        models, series = [models[i] for i in keep], [series[i] for i in keep]
    rows = make_rows(series, models, lit_from)
    if g["harness"]:                    # one harness: its models are steps of its hue, in the harness's model order
        for r in rows:
            step = STEPS[[m for m, _ in models].index(r["model"]) % len(STEPS)]
            r["color"] = mix(C[g["harness"]], C[step[0]], step[1]) if step else C[g["harness"]]
    return rows, bins, lit_from, "tokens per hour" if hourly else "tokens per day"


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_matches_the_mockup(name):
    g = GOLDEN[name]
    rows, bins, lit_from, unit = golden_case(g)
    cols, height = g["x"] + g["w"] + 2, g["rows"]
    b = Buffer(cols, g["y"] + height + 3)
    used = draw_model_charts(b, g["x"], g["y"], g["w"], rows, bins, g["n"], True, g["grow"], unit=unit, lit_from=lit_from)
    assert used == height
    got = [text(b, g["y"] + j).rstrip() for j in range(height)]
    assert [got[0], got[2], got[3], got[-1]] == g["head"]
    assert hashlib.sha256("\n".join(got).encode()).hexdigest() == g["text"]
    fg = "\n".join(",".join(b.get(x, g["y"] + j).fg.upper() for x in range(cols)) for j in range(height))
    assert sorted({b.get(x, g["y"] + j).fg.upper() for j in range(height) for x in range(cols)
                   if b.get(x, g["y"] + j).ch != " "}) == g["palette"]
    assert hashlib.sha256(fg.encode()).hexdigest() == g["fg"]
    assert [[x, j] for j in range(height) for x in range(cols) if b.get(x, g["y"] + j).bold] == g["bold"]
    claim = []
    for j in range(height):
        xs = [x for x in range(cols) if b.claimed(x, g["y"] + j)]
        assert xs == list(range(xs[0], xs[-1] + 1)) if xs else True
        claim.append([xs[0], xs[-1]] if xs else [-1, -1])
    assert claim == g["claim"]
    want = {(x, j): a for hx, hy, hw, hh, a in g["hits"] for x in range(hx, hx + hw) for j in range(hy, hy + hh)}
    assert {(x, j): b.hit_at(x, g["y"] + j) for j in range(height) for x in range(cols)
            if b.hit_at(x, g["y"] + j)} == want
    # nothing after the block, nothing on the background
    assert all(b.get(x, y).ch == " " for y in range(b.rows) for x in range(cols) if not g["y"] <= y < g["y"] + height)
    assert {b.get(x, y).bg for y in range(b.rows) for x in range(cols)} == {C["bg0"]}


def test_golden_covers_the_cases_it_should():
    assert len(GOLDEN) >= 10
    assert {g["range"] for g in GOLDEN.values()} == {"24h", "7d", "30d", "90d"}
    assert any(g["view"] == "hourly" for g in GOLDEN.values()) and any(g["harness"] for g in GOLDEN.values())
    assert any(g["grow"] < 1 for g in GOLDEN.values()) and any(g["w"] < 128 for g in GOLDEN.values())
