"""The chrome and the side column: top bar, filter bar, key bar, live, quotas, devices.

The goldens come from the mockup itself: ``topBar``, ``filterBar``, ``keyHints`` (lines 768-816),
``drawLive``, ``drawQuotas`` and ``drawSync`` (lines 1124-1195) of mockups/v4/r6-fish/index.html,
with its grid, ``rule``, ``swatch`` and ``fmtTokens`` of mockups/v4/shared/data.js, run under Node.
``side_golden.json`` keeps, per case, every row the mockup drew: its text, the colour of every
cell as runs of token names, the bold cells, the span claimed, and the click targets with what
each one does.

The six tabs are in r7's order, devices before accounts (mockups/v4/r7-motion): the top bar's
goldens were laid out again for it, each label keeping the colours the mockup gave its place.

Where the app differs from the mockup on purpose, the test says so and checks the rest:
the key bar lists more keys, the range's click target also covers its label, a section claims
only the rows it uses, and the live rule says ``3 of 4 running`` when it cannot list them all.

r7 made the side column device first. The goldens are r6's and still hold for what one device
alone shows: the flat live list and the one-tone quotas. The device-first drawings (the
devices in the filter bar, live by device, the two-tone quotas, the devices' panel, which
replaced r6's sync section and its goldens) are checked against mockups/v4/r7-motion by hand
written expectations here and in test_devicefirst.py.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from agentmon.tui.cells import Buffer
from agentmon.tui.inputline import InputLine
from agentmon.tui.palette import C, HARNESS
from agentmon.tui.side import (METRICS, RANGES, TABS, device_tones, draw_device_panel, draw_filter_bar, draw_key_bar,
                               draw_live, draw_quotas, draw_top_bar, key_items, reset_words, window_words)

_CHIP_LEAST = 6     # the shortest a chip's label is cut to

GOLDEN = json.loads((Path(__file__).parent / "side_golden.json").read_text())
NOW = datetime(2026, 12, 9, 14, 55).timestamp()     # a Wednesday afternoon
FIVE = ["claude", "opencode", "codex", "muse", "gemini"]
NAME = {v: k for k, v in C.items() if isinstance(v, str)}


# ── helpers ──

def text(buf: Buffer, y: int, x0: int = 0, x1: int | None = None) -> str:
    return "".join(buf.get(x, y).ch for x in range(x0, buf.cols if x1 is None else x1))


def dump(buf: Buffer) -> str:
    return "\n".join(text(buf, y) for y in range(buf.rows))


def find(buf: Buffer, y: int, s: str) -> int:
    x = text(buf, y).find(s)
    assert x >= 0, f"{s!r} is not in row {y}: {text(buf, y)!r}"
    return x


def cells(buf: Buffer, y: int, s: str):
    """The cells of ``s`` in row ``y``."""
    x = find(buf, y, s)
    return [buf.get(i, y) for i in range(x, x + len(s))]


def inks(buf: Buffer, y: int, s: str) -> set[str]:
    return {NAME[c.fg] for c in cells(buf, y, s) if c.ch != " "}


def expand(runs) -> list[str]:
    return [C[name] for name, n in runs for _ in range(n)]


def claimed_span(buf: Buffer, y: int) -> list[int]:
    xs = [x for x in range(buf.cols) if buf.claimed(x, y)]
    return [xs[0], xs[-1]] if xs else [-1, -1]


def hits(buf: Buffer) -> list[list]:
    return [list(h) for h in buf._hits]


def assert_rows(buf: Buffer, rows, *, skip_text=(), columns=None):
    """Every row as the mockup drew it: text, ink of the cells that hold a character, background, bold."""
    for y, row in enumerate(rows):
        xs = range(buf.cols) if columns is None else columns
        want_fg, want_bg = expand(row["fg"]), expand(row["bg"])
        want_text = row["text"].ljust(buf.cols)
        for x in xs:
            cell = buf.get(x, y)
            if y not in skip_text:
                assert cell.ch == want_text[x], f"row {y}: {text(buf, y)!r} is not {row['text']!r}"
                if cell.ch != " ":
                    fg = want_fg[x]
                    assert cell.fg == fg, f"ink at ({x}, {y}) {cell.ch!r}: {NAME.get(cell.fg)} is not {NAME[fg]}"
                    assert cell.bold == (x in row["bold"]), f"weight at ({x}, {y}) {cell.ch!r}"
            assert cell.bg == want_bg[x], f"background at ({x}, {y})"


def case(name: str):
    g = GOLDEN[name]
    c = g["case"]
    return c, g, Buffer(c["cols"], c["rows"])


def names(kind: str) -> list[str]:
    return [k for k, g in GOLDEN.items() if g["case"]["kind"] == kind]


# ── the brief's three ──

def test_quota_colours():
    b = Buffer(46, 12)
    draw_quotas(b, 0, 0, 46, [{"account": "a", "window": "5h", "used_pct": 74, "resets_at": 0},
                             {"account": "b", "window": "weekly", "used_pct": 80, "resets_at": 0},
                             {"account": "c", "window": "weekly", "used_pct": 95, "resets_at": 0}])
    fgs = {b.get(x, y).fg for x in range(46) for y in range(12)}
    assert C["warn"] in fgs and C["over"] in fgs


def test_devices_not_linked_and_linked():
    b = Buffer(46, 6); draw_device_panel(b, 0, 0, 46, [{"name": "box", "state": "this device", "ago": "now"}], demo=False)
    text_ = "\n".join("".join(b.get(x, y).ch for x in range(46)) for y in range(6))
    assert "run mntr link" in text_
    b = Buffer(46, 6); draw_device_panel(b, 0, 0, 46, [{"name": "box", "state": "this device", "ago": "now"},
                                                       {"name": "desk", "state": "unreachable", "ago": "9m ago"}], demo=False)
    assert any(b.get(x, y).fg == C["warn"] for x in range(46) for y in range(6))


def test_top_bar_hits():
    b = Buffer(180, 2); draw_top_bar(b, 180, 0, 3, "14:55")
    assert b.hit_at(15, 0) and b.hit_at(15, 0).startswith("tab:")


# ── top bar ──

@pytest.mark.parametrize("name", names("top"))
def test_top_bar_is_the_mockups(name):
    c, g, b = case(name)
    draw_top_bar(b, c["cols"], c["tab"], len(c["lives"]), f"{c['hh']:02d}:{c['mm']:02d}")
    assert_rows(b, g["rows"])
    assert hits(b) == g["hits"]
    assert all(b.claimed(x, 0) for x in range(c["cols"]))


def test_top_bar_names_the_six_tabs_and_marks_the_selected_one():
    assert TABS == ("dashboard", "sessions", "devices", "accounts", "models", "projects")
    b = Buffer(180, 1)
    draw_top_bar(b, 180, 4, 0, "09:05")
    assert text(b, 0).startswith("  mntr    1 dashboard   2 sessions   3 devices   4 accounts   5 models   6 projects")
    assert inks(b, 0, "5 models") == {"accent"} and all(c.bold for c in cells(b, 0, "5 models") if c.ch != " ")
    assert inks(b, 0, "dashboard") == {"fg1"} and inks(b, 0, "1 ") == {"fg2"}
    assert inks(b, 0, "mntr") == {"fg0"} and all(c.bold for c in cells(b, 0, "mntr"))
    assert text(b, 0).rstrip().endswith("0 live     09:05")
    assert {b.get(x, 0).bg for x in range(180)} == {C["bg1"]}
    for i, name in enumerate(TABS):
        assert b.hit_at(find(b, 0, name), 0) == f"tab:{i}"


@pytest.mark.parametrize("tab", range(6))
def test_top_bar_fits_every_width(tab):
    before = (False, 0)
    for w in range(40, 181):
        b = Buffer(w, 1)
        draw_top_bar(b, w, tab, 12, "23:59")
        row = text(b, 0)
        assert row.startswith("  mntr    1") and row.endswith("  "), row
        assert f"{tab + 1} {TABS[tab]}" in row                # the selected tab always keeps its name
        for i, name in enumerate(TABS):                       # a name is whole or left out, never cut
            assert f"{i + 1} {name} " in row or name[:3] not in row, row
            assert [x for x in range(8, w) if b.get(x, 0).ch == str(i + 1) and b.hit_at(x, 0) == f"tab:{i}"], row
        tabs = [x for x in range(w) if (b.hit_at(x, 0) or "").startswith("tab:") and b.get(x, 0).ch != " "]
        right = row[tabs[-1] + 1:]
        assert right.strip() in ("12 live     23:59", "12 live  23:59", "23:59", ""), row
        assert not right.strip() or len(right) - len(right.lstrip()) >= 3      # the two groups stay three cells apart
        level = (all(name in row for name in TABS), len(right.strip()))
        assert level >= before and level[1] >= before[1], row                  # wider never shows less
        before = level
        assert (level == (True, 17)) == (w >= 105) and (w < 60 or "12 live" in row), row


def test_top_bar_drops_the_names_before_the_count_and_the_count_before_the_clock():
    b = Buffer(120, 1); draw_top_bar(b, 120, 0, 3, "14:55")
    assert all(name in text(b, 0) for name in TABS)
    b = Buffer(80, 1); draw_top_bar(b, 80, 1, 3, "14:55")
    assert "2 sessions" in text(b, 0) and "dashboard" not in text(b, 0) and "3 live" in text(b, 0)
    b = Buffer(46, 1); draw_top_bar(b, 46, 1, 3, "14:55")
    assert "2 sessions" in text(b, 0) and "live" not in text(b, 0) and text(b, 0).rstrip().endswith("14:55")


# ── filter bar ──

@pytest.mark.parametrize("name", names("filter"))
def test_filter_bar_is_the_mockups(name):
    c, g, b = case(name)
    draw_filter_bar(b, c["cols"], FIVE, c["harness"], c["range"], c["view"] if c["tab"] == 0 else None, [], None)
    assert_rows(b, g["rows"])
    mine = hits(b)
    for x, y, w, h, action in g["hits"]:
        if action == "range:next":                            # here the label is part of the target too
            nxt = RANGES[(RANGES.index(c["range"]) + 1) % len(RANGES)]
            assert b.hit_at(x, y) == b.hit_at(x + w - 1, y) == f"range:{nxt}"
            assert b.hit_at(x - 2, y) == f"range:{nxt}" and b.get(x - 2, y).ch == "e"
        else:
            assert [x, y, w, h, action] in mine
    assert len(mine) == len(g["hits"])
    assert claimed_span(b, 1) == [0, c["cols"] - 1] and claimed_span(b, 0) == [-1, -1]


def filter_bar(w=180, harnesses=FIVE, selected="all", range_="30d", view="daily", chips=(), metric="tokens"):
    b = Buffer(w, 2)
    draw_filter_bar(b, w, list(harnesses), selected, range_, view, list(chips), metric)
    return b


def test_filter_bar_metric_sits_left_of_the_range_so_the_mockups_columns_stay():
    plain = Buffer(180, 2)
    draw_filter_bar(plain, 180, FIVE, "all", "30d", "daily", [], None)
    for metric in METRICS:
        b = filter_bar(metric=metric)
        assert text(b, 1).rstrip().endswith(f"metric {metric}    range 30d    daily hourly")
        assert text(b, 1)[find(plain, 1, "range"):] == text(plain, 1)[find(plain, 1, "range"):]
        assert inks(b, 1, "metric ") == {"fg2"} and inks(b, 1, metric) == {"fg0"}
        assert all(c.bold for c in cells(b, 1, metric))
        nxt = METRICS[(METRICS.index(metric) + 1) % len(METRICS)]
        assert b.hit_at(find(b, 1, "metric"), 1) == b.hit_at(find(b, 1, metric) + len(metric) - 1, 1) == f"metric:{nxt}"
    assert METRICS == ("tokens", "cost", "output", "sessions") and RANGES == ("24h", "7d", "30d", "90d", "all")


def test_filter_bar_marks_the_selection_in_accent_and_keeps_harness_colour_to_the_swatch():
    b = filter_bar(selected="codex", view="hourly")
    assert inks(b, 1, "codex") == {"accent"} and all(c.bold for c in cells(b, 1, "codex"))
    assert inks(b, 1, "all") == {"fg2"} and inks(b, 1, "claude") == {"fg2"}
    assert inks(b, 1, "hourly") == {"accent"} and inks(b, 1, "daily") == {"fg2"}
    for h in FIVE:
        x = find(b, 1, h)
        assert b.get(x - 2, 1) == (("█", HARNESS[h], C["bg0"], False))
        assert b.hit_at(x - 2, 1) == b.hit_at(x + len(h) - 1, 1) == f"harness:{h}"
    assert b.hit_at(2, 1) == "harness:all"
    assert b.hit_at(find(b, 1, "daily"), 1) == "view:daily" and b.hit_at(find(b, 1, "hourly"), 1) == "view:hourly"
    assert b.hit_at(find(b, 1, "30d"), 1) == "range:90d"
    assert filter_bar(range_="all").hit_at(find(b, 1, "30d"), 1) == "range:24h"
    used = {b.get(x, 1).fg for x in range(180) if b.get(x, 1).ch != " "}
    assert used == {C["accent"], C["fg0"], C["fg2"], *HARNESS.values()}


def test_filter_bar_without_a_view_hides_daily_hourly():
    b = filter_bar(view=None)
    assert "daily" not in text(b, 1) and text(b, 1).rstrip().endswith("metric tokens    range 30d")


def test_filter_bar_lists_only_the_harnesses_given_and_one_outside_the_five_in_plain_ink():
    b = filter_bar(harnesses=["claude", "qwen"], selected="qwen")
    assert text(b, 1).startswith("  all   █ claude   █ qwen   ") and "codex" not in text(b, 1)
    assert b.get(find(b, 1, "qwen") - 2, 1).fg == C["fg1"]
    b = filter_bar(harnesses=["claude"], selected="muse")     # the selected one is listed even with no usage
    assert inks(b, 1, "muse") == {"accent"}


def test_filter_chips():
    chips = [("model", "opus-5-5"), ("device", "win-desk")]
    b = filter_bar(chips=chips)
    row = text(b, 1)
    assert "gemini     model: opus-5-5 ×   device: win-desk ×  " in row
    for kind, label in chips:
        s = f" {kind}: {label} × "
        assert {c.bg for c in cells(b, 1, s)} == {C["bg1"]}                     # the chip is one piece
        assert inks(b, 1, f"{kind}:") == {"fg2"} and inks(b, 1, label) == {"fg0"}
        x = find(b, 1, s)
        assert b.get(x + len(s) - 2, 1).ch == "×" and b.get(x + len(s) - 2, 1).fg == C["fg2"]
        assert {b.hit_at(i, 1) for i in range(x, x + len(s))} == {f"chip:{kind}"}
        assert b.get(x - 1, 1).bg == C["bg0"] and b.get(x + len(s), 1).bg == C["bg0"]
    assert not any(c.bold for c in cells(b, 1, " model: opus-5-5 × "))
    assert row.rstrip().endswith("metric tokens    range 30d    daily hourly")   # the right side does not move


def test_filter_chips_shorten_their_labels_before_any_is_dropped():
    long = [("project", "a-project-with-a-very-long-name-indeed"), ("model", "deepseek-v4.1-reasoner-preview"),
            ("account", "someone-with-a-long-address@example.com")]
    row = text(filter_bar(w=180, chips=long[:2]), 1)
    assert all(label in row for _, label in long[:2]) and "…" not in row and "gemini" in row
    assert row.rstrip().endswith("tokens  30d  daily hourly")              # the words metric and range went first
    row = text(filter_bar(w=180, chips=long), 1)
    assert "project: a-project-with-… ×   model: deepseek-v4.1-r… ×   account: someone-with-a-… ×" in row
    row = text(filter_bar(w=140, chips=long), 1)
    assert all(f"{kind}: " in row for kind, _ in long) and row.count("…") == 3 and row.count("×") == 3
    assert "█ gemini" not in row and row.rstrip().endswith("tokens  30d  daily hourly")   # names go before labels
    b = filter_bar(w=100, chips=long + [("device", "win-desk"), ("day", "3 Dec")])
    row = text(b, 1)
    shown = row.count("×")
    assert 0 < shown < 5 and f"×  +{5 - shown}  " in row and row.rstrip().endswith("daily")
    assert {b.hit_at(x, 1) for x in range(100)} >= {"chip:project"}
    row = text(filter_bar(w=60, chips=long), 1)
    assert "×" not in row and "3 filters" in row


@pytest.mark.parametrize("chips", [[], [("model", "opus-5-5"), ("device", "win-desk")],
                                   [("project", "a-project-with-a-very-long-name-indeed"), ("day", "3 Dec"), ("account", "work")]])
@pytest.mark.parametrize("metric", ["cost", "sessions"])
def test_filter_bar_fits_every_width(chips, metric):
    for w in range(60, 181):
        b = Buffer(w, 2)
        draw_filter_bar(b, w, FIVE, "opencode", "90d", "hourly", chips, metric)
        row = text(b, 1)
        assert row.startswith("  all ") and row.endswith(" "), row
        assert "█ opencode " in row and inks(b, 1, "opencode") == {"accent"}    # the selection keeps its name
        assert f" {metric} " in row and " 90d " in row and inks(b, 1, " hourly ") == {"accent"}
        for h in FIVE:
            assert f"█ {h} " in row or f"█ {h[:2]}" not in row                  # a name is whole or left out
            assert f"harness:{h}" in {b.hit_at(x, 1) for x in range(w)}         # but its swatch is always there
        assert sum(b.get(x, 1).ch == "█" for x in range(w)) == 5
        # the three groups keep apart: the harnesses, the chips (with their +N), metric and range and bins
        kinds = [(b.hit_at(x, 1) or " ")[0] for x in range(w)]
        last_harness = max(x for x in range(w) if kinds[x] == "h" and b.get(x, 1).ch != " ")
        first_setting = min(x for x in range(w) if kinds[x] in "mrv" and b.get(x, 1).ch != " ")
        middle = row[last_harness + 1:first_setting]
        assert len(middle) >= 3 and middle.endswith("  "), row
        assert not middle.strip() or middle.startswith("    "), row
        assert all(k in " c" for k in kinds[last_harness + 1:first_setting])
        assert middle.count("×") == (len(chips) if w >= 133 else middle.count("×")) and ("+" in middle) == (
            0 < middle.count("×") < len(chips)), row
        for kind, label in chips[:middle.count("×")]:                           # a chip is whole: kind, label, ×
            x = find(b, 1, f" {kind}: ")
            pill = "".join(b.get(i, 1).ch for i in range(x, w) if b.get(i, 1).bg == C["bg1"] and b.hit_at(i, 1) == f"chip:{kind}")
            assert pill.startswith(f" {kind}: {label[:5]}") and pill.endswith(" × ") and b.get(x - 1, 1).bg == C["bg0"]
            assert pill == f" {kind}: {label} × " or (pill.endswith("… × ") and len(label) > _CHIP_LEAST)


def test_filter_bar_drops_labels_then_a_bin_then_names_as_it_narrows():
    assert "metric tokens    range 30d    daily hourly" in text(filter_bar(w=120), 1)
    row = text(filter_bar(w=88), 1)
    assert "range" not in row and row.rstrip().endswith("tokens  30d  daily hourly") and "█ gemini" in row
    assert "█ claude   █ opencode" in row
    row = text(filter_bar(w=84), 1)
    assert row.rstrip().endswith("tokens  30d  daily hourly") and "█ claude  █ opencode" in row
    b = filter_bar(w=78)
    row = text(b, 1)
    assert row.rstrip().endswith("tokens  30d  daily") and "hourly" not in row and "█ gemini" in row
    assert b.hit_at(find(b, 1, "daily"), 1) == "view:hourly"                # the one word left switches the view
    row = text(filter_bar(w=64, selected="muse"), 1)                        # names go, and the other bin is back
    assert row.startswith("  all  █  █  █  █ muse  █   ") and row.rstrip().endswith("tokens  30d  daily hourly")
    row = text(filter_bar(w=50, selected="muse"), 1)
    assert row.startswith("  all  █  █  █  █ muse  █   ") and row.rstrip().endswith("tokens  30d  daily")


# ── key bar ──

def key_bar(w=180, tab=0, rate=318_000.0, line=None, hint="", **kw):
    b = Buffer(w, 3)
    draw_key_bar(b, w, 2, tab, rate, line, hint, **kw)
    return b


@pytest.mark.parametrize("name", names("keys"))
def test_key_bar_starts_and_ends_as_the_mockups(name):
    c, g, b = case(name)
    draw_key_bar(b, c["cols"], 0, c["tab"], c["rpm"] or None)        # the mockup's rate of 0 is no live session
    row = g["rows"][0]["text"]
    head = len("  1-6 tabs    h harness    t range    ")
    tail = len(row) - (len(row.split("    ")[-1]) if c["rpm"] else len("nothing running"))
    assert_rows(b, g["rows"], columns=[*range(head), *range(tail, c["cols"])])
    assert {b.get(x, 0).bg for x in range(c["cols"])} == {C["bg1"]} and all(b.claimed(x, 0) for x in range(c["cols"]))


def test_key_bar_lists_the_keys_of_the_tab():
    want = {
        0: "1-6 tabs    h harness    t range    m metric    d daily/hourly    ← → ↑ ↓ inspect a day    enter details    ? help    q quit",
        1: "1-6 tabs    h harness    t range    m metric    ↑ ↓ select    enter details    y copy resume    / search    ? help    q quit",
        2: "1-6 tabs    h harness    t range    m metric    ↑ ↓ select    enter filter    v device    p pull now    ? help    q quit",
        3: "1-6 tabs    h harness    t range    m metric    ↑ ↓ select    enter filter    e rename    ? help    q quit",
        4: "1-6 tabs    h harness    t range    m metric    ↑ ↓ select    enter filter    ? help    q quit",
        5: "1-6 tabs    h harness    t range    m metric    ↑ ↓ select    enter filter    ? help    q quit",
    }
    for tab, keys in want.items():
        b = key_bar(tab=tab)
        assert text(b, 2).startswith("  " + keys + "    "), text(b, 2)
        assert text(b, 2).rstrip().endswith("318K tokens/min")
        assert "    ".join(f"{k} {label}" for k, label in key_items(tab)) == keys
    b = key_bar(tab=1)
    for key, label in key_items(1):
        for i, c in enumerate(cells(b, 2, f"  {key} {label}  ")[2:-2]):
            if c.ch != " ":                                       # the key in fg0 bold, what it does in fg2
                assert (NAME[c.fg], c.bold) == (("fg0", True) if i < len(key) else ("fg2", False))
    assert text(b, 0).strip() == "" and text(b, 1).strip() == ""


def test_key_bar_offers_to_clear_filters_only_when_there_are_some():
    assert "clear" not in text(key_bar(), 2)
    assert "enter details    c clear filters    ? help" in text(key_bar(filtered=True), 2)
    assert ("c", "clear filters") in key_items(3, filtered=True)


def test_key_bar_rate():
    b = key_bar(rate=12_400_000)
    assert text(b, 2).rstrip().endswith("12.4M tokens/min") and text(b, 2).endswith("min  ")
    assert inks(b, 2, "12.4M") == {"fg1"} and inks(b, 2, " tokens/min") == {"fg2"}
    for idle in (0, 0.4, -3):                                       # live sessions that do nothing: still a rate
        b = key_bar(rate=idle)
        assert text(b, 2).rstrip().endswith("   0 tokens/min") and "nothing running" not in text(b, 2)
        assert b.get(find(b, 2, "0 tokens/min"), 2).fg == C["fg1"] and inks(b, 2, " tokens/min") == {"fg2"}
    assert text(key_bar(rate=1), 2).rstrip().endswith("   1 tokens/min")
    assert text(key_bar(rate=999.6), 2).rstrip().endswith("   999 tokens/min")
    b = key_bar(rate=None)                                          # no live session at all
    assert find(b, 2, "nothing running") == 180 - 2 - len("nothing running") and "tokens/min" not in text(b, 2)
    assert inks(b, 2, "nothing running") == {"fg2"}


def test_key_bar_lists_inspect_a_day_only_with_a_calendar():
    assert "← → ↑ ↓ inspect a day" in text(key_bar(), 2)
    row = text(key_bar(calendar=False), 2)
    assert "inspect a day" not in row and "←" not in row
    assert row.startswith("  1-6 tabs    h harness    t range    m metric    d daily/hourly    enter details    ? help    q quit ")
    assert ("← → ↑ ↓", "inspect a day") not in key_items(0, calendar=False)
    assert ("← → ↑ ↓", "inspect a day") in key_items(0) and key_items(0, calendar=True) == key_items(0)
    for tab in range(1, 6):                                         # the other tabs' arrows select rows, calendar or not
        assert key_items(tab, calendar=False) == key_items(tab)
        assert text(key_bar(tab=tab, calendar=False), 2) == text(key_bar(tab=tab), 2)
    for w in range(120, 27, -1):                                    # and it still fits every width
        row = text(key_bar(w=w, calendar=False), 2)
        assert "inspect a day" not in row and "? help" in row and row.endswith("  ")


@pytest.mark.parametrize("tab", range(6))
@pytest.mark.parametrize("filtered", [False, True])
def test_key_bar_fits_every_width(tab, filtered):
    full = [f"{k} {label}" for k, label in key_items(tab, filtered)]
    before = len(full)
    for w in range(180, 27, -1):
        b = key_bar(w=w, tab=tab, filtered=filtered)
        row = text(b, 2)
        assert row.startswith("  ") and row.endswith("  ") and "? help" in row, row         # help is always on offer
        assert row.rstrip().endswith("318K tokens/min"), row
        left = row[:row.index("318K")]
        assert left.endswith("   "), row                                                 # the list stops short of the rate
        shown = [s.strip() for s in left.strip().split("  ") if s.strip()]
        assert shown == [s for s in full if f" {s} " in left], row                       # whole items, in order, none cut
        assert len(shown) <= before, row                                                 # narrower never lists more
        before = len(shown)
        gaps = {len(g) for g in re.findall(r"(?<=\S)  +(?=\S)", left.rstrip())}
        assert len(gaps) <= 1 and gaps <= {2, 3, 4} and (len(shown) == len(full) or gaps <= {2}), row
        if w >= 150:
            assert len(shown) == len(full)
        if w >= 80:
            assert "q quit" in row and ("c clear filters" in row) == filtered


def test_key_bar_gives_up_the_general_keys_first():
    row = text(key_bar(w=100, tab=1), 2)
    assert "metric" not in row and all(s in row for s in ("↑ ↓ select", "enter details", "y copy resume", "/ search"))
    row = text(key_bar(w=24, tab=1), 2)
    assert "? help" in row and "tokens/min" not in row


def test_key_bar_shows_an_open_search():
    line = InputLine("/", "webhook retry", 13)
    b = key_bar(tab=1, line=line, hint="3 of 48 sessions · enter keep · esc clear")
    row = text(b, 2)
    assert row.startswith("  / webhook retry ") and row.rstrip().endswith("3 of 48 sessions · enter keep · esc clear")
    assert row.endswith("clear  ") and "tabs" not in row and "tokens/min" not in row
    assert inks(b, 2, "/ ") == {"fg2"} and inks(b, 2, "webhook retry") == {"fg0"}
    x = find(b, 2, "webhook retry") + 13
    assert b.get(x, 2) == (" ", C["bg1"], C["fg0"], False)                       # the cursor: one reversed cell
    assert {b.get(i, 2).bg for i in range(180) if i != x} == {C["bg1"]}
    assert inks(b, 2, "3 of 48 sessions · ") == {"fg2"}
    for key, label in (("enter", " keep"), ("esc", " clear")):                   # keys as in the key list
        assert inks(b, 2, key) == {"fg0"} and all(c.bold for c in cells(b, 2, key))
        assert inks(b, 2, label) == {"fg2"} and not any(c.bold for c in cells(b, 2, label))
    assert all(b.claimed(i, 2) for i in range(180))


def test_key_bar_cursor_sits_on_the_character_it_is_before():
    b = key_bar(line=InputLine("rename work@acme ▸", "Work (ACME)", 5), hint="enter save · esc cancel")
    assert text(b, 2).startswith("  rename work@acme ▸ Work (ACME)  ")
    x = find(b, 2, "Work (ACME)") + 5
    assert b.get(x, 2) == ("(", C["bg1"], C["fg0"], False)
    assert [i for i in range(180) if b.get(i, 2).bg != C["bg1"]] == [x]
    assert inks(b, 2, "rename work@acme ▸") == {"fg2"}


def test_key_bar_input_with_no_hint_and_an_empty_text():
    b = key_bar(line=InputLine("/"))
    assert text(b, 2).rstrip() == "  /" and b.get(4, 2).bg == C["fg0"]
    b = key_bar(line=InputLine("/ "))                                            # a space after the prompt is not doubled
    assert b.get(4, 2).bg == C["fg0"]


def test_key_bar_long_input_scrolls_to_keep_the_cursor_in_view():
    words = "the quick brown fox jumps over the lazy dog and keeps on running far past the bar"
    hint = "enter keep · esc clear"
    for cursor in (len(words), 40, 3, 0):
        b = key_bar(w=60, line=InputLine("/", words, cursor), hint=hint)
        row = text(b, 2)
        assert row.rstrip().endswith(hint) and row.startswith("  / ")
        lit = [i for i in range(60) if b.get(i, 2).bg == C["fg0"]]
        assert len(lit) == 1 and 4 <= lit[0] < row.index("enter") - 2
        want = words[cursor] if cursor < len(words) else " "
        assert b.get(lit[0], 2).ch == want
        if cursor:
            assert b.get(lit[0] - 1, 2).ch == words[cursor - 1]
        shown = row[4:row.index("enter") - 2]
        assert len(shown) == 30 and shown.startswith("…") == (cursor > 20)   # more to the left
        assert shown.endswith("…") == (cursor < len(words))                  # more to the right
        if cursor <= 20:
            assert shown == words[:29] + "…"
    b = key_bar(w=60, line=InputLine("/", words[:29], 29), hint=hint)          # just fits: nothing is cut
    assert text(b, 2)[4:34] == words[:29] + " " and b.get(33, 2).bg == C["fg0"]


def test_key_bar_input_holds_wide_characters():
    b = key_bar(w=40, line=InputLine("/", "日本語のテスト", 2), hint="esc clear")
    x = find(b, 2, "日")
    assert b.get(x + 4, 2).ch == "語" and b.get(x + 4, 2).bg == C["fg0"] and b.get(x + 5, 2).bg == C["fg0"]
    assert text(b, 2).rstrip().endswith("esc clear")


def test_key_bar_narrow_input_cuts_the_hint_not_the_text():
    b = key_bar(w=36, line=InputLine("/", "webhook", 7), hint="3 of 48 sessions · enter keep · esc clear")
    row = text(b, 2)
    assert row.startswith("  / webhook ") and row.rstrip().endswith("…") and row.endswith("  ")


# ── live ──

def live_rows(c) -> list[dict]:
    return [{"uid": f"u{i}", "harness": s["harness"], "project": "/home/someone/src/" + s["project"],
             "title": s["title"], "tokens": 1_000_000, "updated": NOW - 30, "models": [{"model": "claude-opus-5-5"}],
             "live": {"harness": s["harness"], "pid": 1, "tool": s["tool"], "arg": s["arg"]}}
            for i, s in enumerate(c["lives"])]


@pytest.mark.parametrize("name", names("live"))
def test_live_is_the_mockups(name):
    c, g, b = case(name)
    last = c.get("last")
    used = draw_live(b, c["x"], c["y"], c["w"], live_rows(c), harness=c.get("harness"), last=last[1] if last else None,
                     now=NOW)
    partial = len(c["lives"]) > 3
    assert_rows(b, g["rows"], skip_text={c["y"]} if partial else ())
    if partial:
        assert text(b, c["y"], c["x"]).rstrip() == "── live " + "─" * 20 + " 3 of 4 running ──"
    assert hits(b) == []
    n = min(3, len(c["lives"]))
    assert used == ((2 + n * 4 - 1) if n else 3 + bool(last))
    for y in range(c["rows"]):
        own = c["y"] <= y < c["y"] + used
        assert claimed_span(b, y) == ([c["x"], c["x"] + c["w"] - 1] if own else [-1, -1])
        if own:
            assert g["rows"][y]["claim"] == [c["x"], c["x"] + c["w"] - 1]       # never more than the mockup claims


def session(**kw) -> dict:
    return {"uid": "claude:1", "harness": "claude", "project": "/Users/someone/src/payments",
            "title": "Fix flaky retry in webhook queue", "tokens": 12_400_000, "updated": NOW - 40,
            "models": [{"model": "claude-opus-5-5", "tokens": 12_400_000}], "live": {"harness": "claude", "pid": 7},
            "recent": 900_000, **kw}


def test_live_without_a_step_shows_the_model_and_the_size():
    b = Buffer(46, 6)
    assert draw_live(b, 0, 0, 46, [session()], now=NOW) == 5
    assert text(b, 0).rstrip() == "── live " + "─" * 25 + " 1 running ──"
    assert text(b, 2).rstrip() == "█ payments" + " " * 30 + "claude"
    assert text(b, 3).rstrip() == "  Fix flaky retry in webhook queue"
    assert text(b, 4).rstrip() == "  └ opus-5-5 12.4M tokens · 40s ago"
    assert b.get(0, 2).fg == HARNESS["claude"]
    assert inks(b, 2, "payments") == {"fg0"} and all(c.bold for c in cells(b, 2, "payments"))
    assert inks(b, 2, "claude") == {"fg2"} and inks(b, 3, "Fix flaky") == {"fg1"}
    assert inks(b, 4, "└") == {"rule"} and inks(b, 4, "opus-5-5") == {"fg1"} and all(c.bold for c in cells(b, 4, "opus-5-5"))
    assert inks(b, 4, "12.4M tokens · 40s ago") == {"fg2"}
    used = {b.get(x, y).fg for x in range(46) for y in range(1, 6) if b.get(x, y).ch != " "}
    assert used == {HARNESS["claude"], C["fg0"], C["fg1"], C["fg2"], C["rule"]}  # harness colour: the swatch only


def test_live_copes_with_a_session_the_store_has_not_seen():
    new = {"uid": "codex:9", "harness": "codex", "title": None, "project": None, "updated": None, "tokens": 0,
           "timeline": [], "models": [], "live": {"harness": "codex", "name": "scratch", "cwd": None}, "recent": 0}
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [new], now=NOW)
    assert text(b, 2).rstrip() == "█ –" + " " * 38 + "codex"
    assert text(b, 3).rstrip() == "  scratch" and text(b, 4).rstrip() == "  └ no usage yet"
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [{**new, "live": {}, "first_prompt": "Why is the build red?\nSee CI."}], now=NOW)
    assert text(b, 3).rstrip() == "  Why is the build red? See CI."
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [{"uid": "x", "harness": "qwen"}], now=NOW)
    assert text(b, 3).rstrip() == "  untitled" and b.get(0, 2).fg == C["fg1"] and text(b, 2).rstrip().endswith("qwen")


def test_live_step_from_the_collector():
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [session(live={"tool": "Bash", "arg": "npm test"})], now=NOW)
    assert text(b, 4).rstrip() == "  └ Bash npm test" and inks(b, 4, "Bash") == {"fg1"} and inks(b, 4, "npm test") == {"fg2"}
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [session(live={"tool": "Read"})], now=NOW)
    assert text(b, 4).rstrip() == "  └ Read"


def test_live_lists_what_fits_and_says_how_many_run():
    five = [session(uid=f"claude:{i}", title=f"session {i}") for i in range(5)]
    b = Buffer(46, 30)
    assert draw_live(b, 0, 0, 46, five, now=NOW) == 13                          # three, as in the mockup
    assert "3 of 5 running" in text(b, 0) and "session 2" in dump(b) and "session 3" not in dump(b)
    for rows, n in ((30, 5), (21, 5), (20, 4), (14, 3), (13, 3), (12, 2), (5, 1), (4, 0), (1, 0)):
        b = Buffer(46, 30)
        used = draw_live(b, 0, 0, 46, five, now=NOW, max_rows=rows)
        assert used <= rows and used == (2 + n * 4 - 1 if n else 1)
        assert (f" {n} of 5 running" if 0 < n < 5 else "─ 5 running") in text(b, 0)
        assert [y for y in range(30) if text(b, y).strip()] == sorted({0, *(2 + i * 4 + k for i in range(n) for k in range(3))})
        assert [y for y in range(30) if b.claimed(0, y)] == list(range(used))


def test_live_quiet_fits_its_rows():
    b = Buffer(46, 6)
    assert draw_live(b, 0, 0, 46, [], last="Draft RFC", max_rows=3) == 3 and "last:" not in dump(b)
    assert "nothing running" in text(b, 2) and inks(b, 2, "nothing running") == {"fg1"}
    b = Buffer(46, 6)
    assert draw_live(b, 0, 0, 46, [], harness="all", last="Draft RFC") == 4
    assert text(b, 2).rstrip() == "nothing running" and text(b, 3).rstrip() == "last: Draft RFC"


# ── quotas ──

def resets_at(words: str) -> float:
    """The moment a mockup's ``resetsIn`` names, counted from NOW (Wednesday 9 December 2026, 14:55)."""
    if words.startswith("Mon"):
        return datetime(2026, 12, 14, 9, 0).timestamp()
    h, m = words.split()
    return NOW + int(h[:-1]) * 3600 + int(m[:-1]) * 60


def quota_rows(c) -> list[dict]:
    return [{"account": q["account"], "window": q["window"], "used_pct": q["usedPct"], "resets_at": resets_at(q["resetsIn"])}
            for q in c["quotas"]]


@pytest.mark.parametrize("name", names("quotas"))
def test_quotas_are_the_mockups(name):
    c, g, b = case(name)
    qs = quota_rows(c)
    used = draw_quotas(b, c["x"], c["y"], c["w"], qs, now=NOW)
    assert_rows(b, g["rows"])
    assert hits(b) == []
    accounts = len({q["account"] for q in qs})
    assert used == 4 + len(qs) + accounts - 1
    for y in range(c["rows"]):
        own = c["y"] <= y < c["y"] + used
        assert claimed_span(b, y) == ([c["x"], c["x"] + c["w"] - 1] if own else [-1, -1])


def quota(account="a", window="5h", used=50, at=0) -> dict:
    return {"account": account, "window": window, "used_pct": used, "resets_at": at}


@pytest.mark.parametrize("used,ink", [(0, "fg2"), (74, "fg2"), (74.9, "fg2"), (75, "warn"), (89, "warn"), (89.9, "warn"),
                                      (90, "over"), (100, "over"), (140, "over")])
def test_quota_bar_turns_warn_at_75_and_over_at_90(used, ink):
    b = Buffer(46, 6)
    draw_quotas(b, 0, 0, 46, [quota(used=used)])
    bar = [b.get(x, 4) for x in range(16, 41)]
    assert {c.ch for c in bar} <= {"▄", "▖"}
    filled = [c for c in bar if c.fg != C["bg2"]]
    assert len(filled) == min(25, round(used / 100 * 50 + 0.01) + 1 >> 1) and ({NAME[c.fg] for c in filled} <= {ink})
    assert {c.fg for c in bar} <= {C[ink], C["bg2"]}
    assert text(b, 4).rstrip().endswith(f"{round(used)}%") and inks(b, 4, f"{round(used)}%") == {"fg1"}
    assert inks(b, 2, f"{round(used)}%") == {"fg0"}                             # the headline stays plain


def test_quota_headline_is_the_single_highest_bucket():
    qs = [quota("alex@", "5h window", 18, NOW + 3 * 3600), quota("alex@", "weekly", 59, NOW + 4 * 86400),
          quota("work@acme", "5h window", 82, NOW + 4000), quota("work@acme", "weekly", 88, datetime(2026, 12, 14, 9).timestamp())]
    b = Buffer(46, 12)
    assert draw_quotas(b, 0, 0, 46, qs, now=NOW) == 9
    assert text(b, 2).rstrip() == "88%  work@acme · weekly  resets monday"
    assert inks(b, 2, "88%") == {"fg0"} and all(c.bold for c in cells(b, 2, "88%"))
    assert inks(b, 2, "work@acme · weekly") == {"fg1"} and inks(b, 2, "resets monday") == {"fg2"}
    assert [text(b, y)[:15].rstrip() for y in (4, 5, 7, 8)] == ["work@acme   5h", "            wk", "alex@       5h", "            wk"]
    b = Buffer(46, 12)
    draw_quotas(b, 0, 0, 46, [quota("a", "5h window", 60, NOW + 4000), quota("b", "daily", 60)], now=NOW)
    assert text(b, 2).rstrip() == "60%  a · 5-hour  resets in 1h"               # of equals, the first


def test_window_words():
    assert window_words("5h window") == ("5h", "5-hour") and window_words("5h") == ("5h", "5-hour")
    assert window_words("weekly") == ("wk", "weekly") and window_words("week") == ("wk", "weekly")
    assert window_words("daily") == ("day", "daily") and window_words("day") == ("day", "daily")
    assert window_words("1h window") == ("1h", "1-hour") and window_words("30d window") == ("30d", "30-day")
    assert window_words("Gemini · weekly") == ("gemini wk", "gemini weekly")
    assert window_words("Claude+GPT · weekly") == ("claude+gpt wk", "claude+gpt weekly")
    assert window_words("Claude and GPT · weekly") == ("claude+gpt wk", "claude+gpt weekly")
    assert window_words("Gemini") == ("gemini", "gemini") and window_words("window") == ("window", "window")
    assert window_words("") == ("–", "–") and window_words(None) == ("–", "–")


def test_reset_words():
    assert reset_words(NOW + 30, NOW) == "resets in 1m" and reset_words(NOW + 59 * 60, NOW) == "resets in 59m"
    assert reset_words(NOW + 3600, NOW) == "resets in 1h" and reset_words(NOW + 23.9 * 3600, NOW) == "resets in 23h"
    assert reset_words(NOW + 86400, NOW) == "resets thursday" and reset_words(NOW + 5.9 * 86400, NOW) == "resets tuesday"
    assert reset_words(NOW + 6 * 86400, NOW) == "resets in 6d"                   # a weekday would read as today
    assert reset_words(NOW + 7 * 86400, NOW) == "resets in 7d" and reset_words(NOW + 30 * 86400, NOW) == "resets in 30d"
    assert reset_words(float("inf"), NOW) == ""
    assert reset_words(None, NOW) == "" and reset_words(0, NOW) == "" and reset_words(NOW - 5, NOW) == ""
    assert reset_words("soon", NOW) == "" and reset_words(float("nan"), NOW) == ""


def test_quota_windows_with_long_names_widen_their_column_not_the_row():
    qs = [quota("team-b@example.com", "Gemini · weekly", 85, NOW + 3 * 86400),
          quota("team-b@example.com", "Claude and GPT · weekly", 93, NOW + 3 * 86400),
          quota("codex plus", "5h window", 38, NOW + 2 * 3600), quota("codex plus", "weekly", 19, NOW + 4 * 86400)]
    b = Buffer(50, 12)
    assert draw_quotas(b, 2, 0, 42, qs, now=NOW) == 9
    assert text(b, 2, 2).rstrip() == "93%  team-b@example.c… · claude+gpt weekly"   # too long for the reset words
    assert text(b, 4, 2).rstrip() == "team-b@exa… gemini wk     ▄▄▄▄▄▄▄▄▄▖▄  85%"
    assert text(b, 5, 2).rstrip() == "            claude+gpt wk ▄▄▄▄▄▄▄▄▄▄▄  93%"
    assert text(b, 7, 2).rstrip() == "codex plus  5h            ▄▄▄▄▄▄▄▄▄▄▄  38%"
    assert text(b, 8, 2).rstrip() == "            wk            ▄▄▄▄▄▄▄▄▄▄▄  19%"
    assert all(b.get(x, y).ch == " " and not b.claimed(x, y) for y in range(12) for x in (0, 1, 44, 45, 46, 49))
    b = Buffer(46, 12)
    draw_quotas(b, 0, 0, 46, [quota("a", "An extremely long model group · weekly", 20)], now=NOW)
    assert text(b, 4).rstrip() == "a           an extremely … " + "▄" * 14 + "  20%"


def test_quota_headline_never_leaves_the_column():
    for account in ("someone-with-a-long-address@example.com", "a"):
        for window in ("5h window", "Claude and GPT and Gemini and more · weekly"):
            b = Buffer(48, 8)
            draw_quotas(b, 1, 0, 46, [quota(account, window, 100, NOW + 3 * 86400)], now=NOW)
            assert text(b, 2, 0, 1) == " " and text(b, 2, 47) == " " and text(b, 2, 1).startswith("100%  ")
    b = Buffer(46, 8)
    draw_quotas(b, 0, 0, 46, [quota("someone-with-a-long-address@example.com", "weekly", 91, NOW + 2 * 3600)], now=NOW)
    assert text(b, 2).rstrip() == "91%  someone-with-a-lo… · weekly  resets in 2h"


def test_quotas_empty():
    b = Buffer(46, 6)
    assert draw_quotas(b, 0, 0, 46, []) == 4
    assert text(b, 0) == "── quotas " + "─" * 36
    assert text(b, 2).rstrip() == "no quota windows" and inks(b, 2, "no quota windows") == {"fg1"}
    assert text(b, 3).rstrip() == "no account here reports a limit" and inks(b, 3, "no account") == {"fg2"}
    b = Buffer(46, 6)
    draw_quotas(b, 0, 0, 46, [], harness="opencode")
    assert text(b, 3).rstrip() == "opencode is billed per token"
    b = Buffer(46, 6)
    draw_quotas(b, 0, 0, 46, [], harness="all")
    assert text(b, 3).rstrip() == "no account here reports a limit"


def test_quotas_tolerate_odd_numbers():
    b = Buffer(46, 10)
    draw_quotas(b, 0, 0, 46, [quota("a", "5h", None), quota("b", "5h", -20), quota("c", "5h", 250)])
    assert text(b, 2).startswith("250%  c · 5-hour") and text(b, 4).rstrip().endswith("250%")
    assert text(b, 6).rstrip().endswith("  0%") and text(b, 8).rstrip().endswith("  0%")
    assert {b.get(x, 4).ch for x in range(16, 41)} == {"▄"} and {b.get(x, 4).fg for x in range(16, 41)} == {C["over"]}


def test_quotas_list_what_fits():
    qs = [quota(f"acct-{i}", w, 90 - i * 10) for i in range(5) for w in ("5h", "weekly")]
    b = Buffer(46, 30)
    assert draw_quotas(b, 0, 0, 46, qs) == 4 + 10 + 4
    for rows, shown in ((18, 5), (17, 4), (15, 3), (14, 3), (11, 2), (9, 1), (8, 1), (6, 0), (5, 0), (3, 0), (1, 0)):
        b = Buffer(46, 30)
        used = draw_quotas(b, 0, 0, 46, qs, max_rows=rows)
        assert used <= rows and [y for y in range(30) if b.claimed(0, y)] == list(range(used))
        assert sum("acct-" in text(b, y)[:12] for y in range(4, 30)) == shown
        assert (f"and {5 - shown} more" in dump(b)) == (0 < shown < 5)
        assert ("90%  acct-0" in text(b, 2)) == (rows >= 3)


# ── devices ──

DEMO = [{"id": "", "name": "macbook", "os": "macOS", "state": "this device", "ago": "now", "is_self": True,
         "state_text": "this machine", "totals": {"all": 1_800_000_000}},
        {"id": "d1", "name": "win-desk", "os": "Windows", "state": "synced", "ago": "1m ago", "is_self": False,
         "state_text": "pulled 29s ago", "totals": {"all": 502_000_000}},
        {"id": "d2", "name": "win-laptop", "os": "Windows", "state": "asleep", "ago": "2h ago", "is_self": False,
         "state_text": "asleep · 2h ago", "totals": {"all": 440_000_000}}]
TONES = device_tones(3)


def test_device_tones_are_three_steps_of_the_neutral_grey_and_one_alone_when_scoped():
    assert TONES[0] == C["fg1"] and len(set(TONES)) == 3
    assert device_tones(5)[2:] == [TONES[2]] * 3                                  # past the third, the third step
    assert device_tones(3, 1) == [C["bg3"], C["fg1"], C["bg3"]]
    assert not set(TONES) & {C[h] for h in HARNESS}                               # no hue: a harness colour means that harness


def test_devices_linked():
    b = Buffer(46, 8)
    assert draw_device_panel(b, 0, 0, 46, DEMO, demo=True) == 6
    assert text(b, 0) == "── devices " + "─" * 13 + " 3 linked · in sync ──"
    assert [text(b, y, 10).rstrip() for y in range(1, 6)] == [
        "",
        "█ macbook    this machine" + " " * 7 + "1.8B",
        "█ win-desk   pulled 29s ago" + " " * 5 + "502M",
        "█ win-laptop asleep · 2h ago" + " " * 4 + "440M",
        "tailnet · pulled every 30 s",
    ]
    assert [b.get(10, y).fg for y in (2, 3, 4)] == TONES                          # a tone each, this machine the brightest
    assert inks(b, 2, "macbook") == {"fg0"} and all(c.bold for c in cells(b, 2, "macbook"))
    assert inks(b, 3, "win-desk") == {"fg1"} and not any(c.bold for c in cells(b, 3, "win-desk"))
    assert inks(b, 4, "win-laptop") == {"fg1"}
    for y, state in ((2, "this machine"), (3, "pulled 29s ago"), (4, "asleep · 2h ago")):
        assert inks(b, y, state) == {"fg2"}
    assert inks(b, 3, "502M") == {"fg1"} and inks(b, 0, "3 linked · in sync") == {"fg2"}
    assert inks(b, 5, "tailnet · pulled every 30 s") == {"fg2"}
    assert [b.hit_at(20, y) for y in range(8)] == [None, None, "device:", "device:d1", "device:d2", None, None, None]
    assert [y for y in range(8) if b.claimed(0, y)] == list(range(6))
    assert draw_device_panel(Buffer(46, 8), 0, 0, 46, DEMO, demo=False) == 6      # the same outside the demo


def test_devices_ring_gives_each_device_its_share_in_its_tone_and_is_never_drawn_smaller():
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True)
    ring = [b.get(x, y) for y in range(2, 6) for x in range(8) if b.get(x, y).ch != " "]
    assert len(ring) >= 16 and {c.fg for c in ring} == set(TONES)
    assert all(b.get(x, y).ch == " " for y in range(2, 6) for x in (8, 9))        # a gap, then the lines
    for kw, w in (({"max_rows": 5}, 46), ({}, 30)):                               # too few rows, or too narrow: none
        b = Buffer(46, 8)
        draw_device_panel(b, 0, 0, w, DEMO, demo=True, **kw)
        assert text(b, 2).startswith("█ macbook"), text(b, 2)
    b = Buffer(46, 8)                                                             # nothing counted yet: nothing to share
    draw_device_panel(b, 0, 0, 46, [{**d, "totals": {"all": 0}} for d in DEMO], demo=True)
    assert text(b, 2).startswith("█ macbook")


def test_devices_unreachable_is_the_one_state_in_warn():
    devices = [DEMO[0], {**DEMO[1], "state": "unreachable", "ago": "9m ago"}, {**DEMO[2], "state": "unreachable", "ago": "–"}]
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, devices, demo=False)
    assert inks(b, 3, "unreachable") == {"warn"} and inks(b, 3, "win-desk") == {"fg1"} and inks(b, 3, "9m") == {"fg2"}
    assert "3 linked · 2 unreachable" in text(b, 0) and inks(b, 0, "2 unreachable") == {"fg2"}
    warn = [(x, y) for y in range(8) for x in range(46) if b.get(x, y).fg == C["warn"] and b.get(x, y).ch != " "]
    assert {y for _, y in warn} == {3, 4} and len(warn) == 2 * len("unreachable")


def test_devices_not_linked():
    b = Buffer(46, 8)
    one = [{"id": "", "name": "box", "state": "this device", "ago": "now", "totals": {"all": 12_300_000}}]
    assert draw_device_panel(b, 0, 0, 46, one, demo=False) == 5
    assert [text(b, y).rstrip() for y in range(6)] == [
        "── devices " + "─" * 35, "", "█ box this machine" + " " * 23 + "12.3M", "",
        "not linked · run mntr link to add devices", ""]
    assert inks(b, 4, "not linked · run ") == {"fg2"} and inks(b, 4, "mntr link") == {"fg1"}
    assert inks(b, 4, " to add devices") == {"fg2"}
    assert [y for y in range(8) if b.claimed(0, y)] == list(range(5))
    assert "linked ·" not in text(b, 0) and "tailnet" not in dump(b)              # one device: no count, no ring, no pulls
    b = Buffer(46, 8)
    assert draw_device_panel(b, 0, 0, 46, [{"name": "macbook", "state": "this device", "ago": "now"}], demo=True) == 3
    assert "link" not in dump(b)                                                  # the demo never asks to link
    b = Buffer(46, 8)
    assert draw_device_panel(b, 0, 0, 46, [], demo=False) == 3
    assert text(b, 2).rstrip() == "not linked · run mntr link to add devices"


def test_devices_mark_the_device_in_scope_and_dim_the_others():
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, selected="d2")
    assert inks(b, 4, "win-laptop") == {"accent"} and all(c.bold for c in cells(b, 4, "win-laptop"))
    assert inks(b, 3, "win-desk") == {"fg1"} and inks(b, 2, "macbook") == {"fg0"}
    assert [b.get(10, y).fg for y in (2, 3, 4)] == [C["bg3"], C["bg3"], C["fg1"]]
    assert {b.get(x, y).fg for y in range(2, 6) for x in range(8) if b.get(x, y).ch != " "} == {C["bg3"], C["fg1"]}
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, selected="")                  # this device's id is empty
    assert inks(b, 2, "macbook") == {"accent"} and inks(b, 3, "win-desk") == {"fg1"}
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, selected="all")
    assert C["accent"] not in {b.get(x, y).fg for x in range(46) for y in range(8)}


def test_devices_say_a_pull_is_under_way_and_what_one_brought():
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, pulling=True)
    assert "pulling win-desk" in text(b, 0) and "in sync" not in text(b, 0)       # the devices it can reach
    assert inks(b, 0, "pulling win-desk") == {"fg0"} and all(c.bold for c in cells(b, 0, "pulling win-desk"))
    assert "╺" not in text(b, 0)                                                  # at rest: the words, no dash
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, fresh={"d1"}, chips={"d1": "+340K"})
    assert text(b, 3, 10).rstrip() == "█ win-desk   pulled now" + " " * 8 + "+340K"
    assert inks(b, 3, "pulled now") == {"fg0"} and inks(b, 3, "+340K") == {"fg0"} and all(c.bold for c in cells(b, 3, "+340K"))
    assert text(b, 2, 10).rstrip().endswith("1.8B") and inks(b, 4, "asleep · 2h ago") == {"fg2"}
    b = Buffer(46, 8)                                                             # a pull that brought nothing new
    draw_device_panel(b, 0, 0, 46, DEMO, demo=True, fresh={"d1"})
    assert text(b, 3, 10).rstrip() == "█ win-desk   pulled now" + " " * 9 + "502M"


def test_devices_list_what_fits():
    many = [DEMO[0]] + [{"id": f"d{i}", "name": f"box-{i}", "state": "synced", "ago": f"{i}m ago",
                         "state_text": f"pulled {i}m ago", "totals": {"all": i * 1_000_000}} for i in range(1, 9)]
    b = Buffer(46, 20)
    assert draw_device_panel(b, 0, 0, 46, many, demo=False) == 12
    for rows, shown, more in ((12, 9, 0), (11, 7, 2), (8, 4, 5), (6, 2, 7), (5, 1, 8), (4, 1, 0), (3, 1, 0), (2, 0, 0), (1, 0, 0)):
        b = Buffer(46, 20)
        used = draw_device_panel(b, 0, 0, 46, many, demo=False, max_rows=rows)
        assert used <= rows and [y for y in range(20) if b.claimed(0, y)] == list(range(used))
        assert sum("m ago" in text(b, y) or "this machine" in text(b, y) for y in range(2, 20)) == shown, rows
        assert (f"and {more} more" in dump(b)) == (more > 0), rows
        assert ("tailnet" in dump(b)) == (rows >= 4), rows


# ── nothing leaves the column ──

LONG = "a-name-that-goes-on-and-on-well-past-the-width-of-any-column-it-could-be-given"


@pytest.mark.parametrize("w", [46, 42, 30, 20])
def test_long_names_stay_in_the_side_column(w):
    lives = [session(project="/x/" + LONG, title=LONG * 2, harness="a-harness-with-a-long-name", live={"tool": LONG, "arg": LONG}),
             session(project="/x/" + LONG, title="日本語" * 30, models=[{"model": LONG}], tokens=3e12)]
    qs = [quota(LONG, LONG + " · weekly", 99, NOW + 86400 * 3), quota(LONG, "5h window", 12), quota("日本語" * 9, "Gemini · weekly", 50)]
    devs = [{"id": "", "name": LONG, "state": "this device", "ago": "now"},
            {"id": "p", "name": "日本語" * 9, "state": LONG, "ago": "12d ago"},
            {"id": "q", "name": "q", "state": "unreachable", "ago": LONG}]
    for draw in (lambda b: draw_live(b, 5, 1, w, lives, now=NOW),
                 lambda b: draw_live(b, 5, 1, w, [], harness=LONG, last=LONG),
                 lambda b: draw_quotas(b, 5, 1, w, qs, now=NOW),
                 lambda b: draw_quotas(b, 5, 1, w, [], harness=LONG),
                 lambda b: draw_device_panel(b, 5, 1, w, devs, demo=False),
                 lambda b: draw_device_panel(b, 5, 1, w, devs[:1], demo=False)):
        b = Buffer(w + 10, 24)
        used = draw(b)
        assert 0 < used <= 22
        for y in range(24):
            for x in range(w + 10):
                inside = 5 <= x < 5 + w and 1 <= y < 1 + used
                assert inside or (b.get(x, y).ch == " " and not b.claimed(x, y)), (x, y, text(b, y))
        assert "…" in dump(b)


def test_columns_keep_apart_when_names_are_long():
    b = Buffer(46, 8)
    draw_device_panel(b, 0, 0, 46, [{"id": "p", "name": "a-device-with-a-long-name", "state": "asleep", "ago": "12d ago",
                                     "totals": {"all": 5_000_000}}], demo=True)
    assert text(b, 2) == "█ a-device-wi… asleep · 12d ago" + " " * 11 + "5.0M"
    b = Buffer(46, 8)
    draw_live(b, 0, 0, 46, [session(project="/x/a-project-with-a-very-long-name-indeed", harness="opencode")], now=NOW)
    assert text(b, 2) == "█ a-project-with-a-very-l…" + " " * 12 + "opencode"
    b = Buffer(30, 8)
    draw_live(b, 0, 0, 30, [session(project="/x/a-project-with-a-very-long-name-indeed", harness="opencode")], now=NOW)
    assert text(b, 2) == "█ a-project-with-a-v… opencode"


def test_only_palette_colours_are_used():
    tokens = {v for v in C.values() if isinstance(v, str)}
    b = Buffer(180, 60)
    draw_top_bar(b, 180, 2, 3, "14:55")
    draw_filter_bar(b, 180, FIVE + ["qwen"], "claude", "7d", "hourly", [("model", "opus-5-5"), ("day", "3 Dec")], "cost")
    draw_key_bar(b, 180, 59, 2, 5e5, filtered=True)
    draw_key_bar(b, 180, 58, 2, 5e5, InputLine("/", "abc", 1), "1 of 2 · enter keep")
    y = 3 + draw_live(b, 134, 3, 46, [session(), session(harness="qwen", live={"tool": "Edit", "arg": "a.py"})], now=NOW)
    y += draw_quotas(b, 134, y, 46, [quota("a", "5h", 76, NOW + 99), quota("b", "weekly", 91), quota("c", "daily", 3)], now=NOW)
    draw_device_panel(b, 134, y, 46, [DEMO[0], {**DEMO[1], "state": "unreachable"}], demo=False, selected="d1")
    assert {b.get(x, yy).fg for x in range(180) for yy in range(60)} <= tokens
    assert {b.get(x, yy).bg for x in range(180) for yy in range(60)} <= {C["bg0"], C["bg1"], C["fg0"]}
