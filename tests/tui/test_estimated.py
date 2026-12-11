"""``≈``: a total that includes imported days says so, wherever it is shown.

Claude Code's stats file gives a day's tokens for days whose transcripts are gone. They are kept as
estimated rows (``usage.est = 1``): one a day and model, at local noon, with no hour, no split and
no cost of their own. The demo has five such days for one Claude account on this machine
(``demo.ESTIMATED_DAYS``), so every screen here shows the mark on demo data.

What is tested, a part each: the number (``hero.draw_approx``), the totals of accounts and of
devices, the calendar's days, its key and its day line, the hourly charts, and the demo's days.
"""

from __future__ import annotations

import copy
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from conftest import demo_store, pinned_now, vm_with
from test_devicefirst import DEVICES as PANEL_DEVICES
from test_devicefirst import alone, details, row_of, text

from agentmon.demo import ESTIMATED_ACCOUNT, ESTIMATED_DAYS, ESTIMATED_MODEL, ESTIMATED_UID
from agentmon.query import Filters, Query, fmt_approx, fmt_tokens
from agentmon.store import Store, hour_of
from agentmon.tui.calendar import ESTIMATED_SHARE, IMPORTED, draw_calendar, mostly_estimated
from agentmon.tui.cells import Buffer
from agentmon.tui.hero import APPROX, draw_approx, draw_odometer, hero_size, hero_text
from agentmon.tui.layout import dashboard_layout
from agentmon.tui.modelchart import ESTIMATED_DIM, GUTTER, RIGHT, draw_model_charts, estimated_columns, peak_estimated
from agentmon.tui.motion import Motion, Roller
from agentmon.tui.palette import HARNESS, C, mix
from agentmon.tui.side import draw_device_panel
from agentmon.tui.state import ACCOUNTS, DEVICES, MODELS, UiState, opened
from agentmon.tui.views import draw_screen

TODAY = date(2026, 12, 9)                      # the pinned day, a Wednesday
NOW = datetime(2026, 12, 9, 15).timestamp()
SETS = ["octant", "sextant", "quadrant", "half"]
MARKED = re.compile(r"≈[\d.]+[KMB]?")           # a marked total: not the ``≈38 from macbook`` of a quota's split
IMPORTED_DAYS = sum(tokens for _, tokens in ESTIMATED_DAYS)


def screen(vm, st: UiState = UiState(range="30d"), cols: int = 180, rows: int = 52, gs: str = "octant", **kw) -> Buffer:
    b = Buffer(cols, rows)
    draw_screen(b, vm, st, gs, "blocks", **kw)
    return b


def marks(b: Buffer, x0: int = 0, x1: int | None = None, y0: int = 0, y1: int | None = None) -> list[str]:
    """Every marked total in a part of the screen, row by row."""
    return [m for y in range(y0, b.rows if y1 is None else y1) for m in MARKED.findall(text(b, y, x0, x1))
            if not re.search(re.escape(m) + " from ", text(b, y, x0, x1))]


@pytest.fixture(scope="module")
def vm():
    return vm_with(UiState(range="30d"))


def test_a_total_is_marked_when_any_of_it_is_estimated():
    assert fmt_approx(12_500_000_000, 1) == "≈12.5B" and fmt_approx(12_500_000_000, 0) == "12.5B" == fmt_approx(12_500_000_000)
    assert fmt_approx(940, 940) == "≈940" and fmt_approx(0, 0) == "0" and fmt_approx(None, None) == "0"
    assert fmt_approx(1_234_567, -5) == "1.2M"              # a negative count is none
    assert fmt_approx(1_234_567, 0.5) == "≈1.2M" == "≈" + fmt_tokens(1_234_567)


# ── the number ──

@pytest.mark.parametrize("font", ["blocks", "lines"])
def test_the_number_has_a_small_mark_over_its_top_left_and_does_not_move_for_it(font):
    tokens = 2_829_055_874
    plain, marked = Buffer(90, 16), Buffer(90, 16)
    used = draw_odometer(plain, 4, 3, tokens, font)
    assert draw_odometer(marked, 4, 3, tokens, font, approx=True) == used == (hero_size(hero_text(tokens), font)[0], 1.0)
    c = marked.get(4, 2)
    assert (c.ch, c.fg, c.bold) == (APPROX, C["accent"], True) == ("≈", C["accent"], True)
    assert text(marked, 2).strip() == "≈" and not text(plain, 2).strip()         # one cell, on the row over the number
    rest = [[marked.get(x, y) for x in range(90)] for y in range(16) if y != 2]
    assert rest == [[plain.get(x, y) for x in range(90)] for y in range(16) if y != 2]   # the number: cell for cell the same
    assert [marked.claimed(x, 2) for x in range(2, 8)] == [False, True, True, True, False, False]   # the water keeps off it

    st = opened(UiState(), 50.0)                # the count: the mark is there from the first frame, in the same cell
    a_roll, b_roll, widths = Roller(), Roller(), set()
    for ms in range(0, 1700, 50):
        a, b = Buffer(90, 16), Buffer(90, 16)
        wa = draw_odometer(a, 4, 3, tokens, font, None, Motion(st, 50.0 + ms / 1000, a_roll))
        wb = draw_odometer(b, 4, 3, tokens, font, None, Motion(st, 50.0 + ms / 1000, b_roll), approx=True)
        assert wa == wb and text(b, 2).strip() == "≈" and b.get(4, 2).ch == "≈", ms
        assert [[b.get(x, y) for x in range(90)] for y in range(3, 16)] == [[a.get(x, y) for x in range(90)] for y in range(3, 16)]
        widths.add(wb[0])
    assert widths == {used[0]} and wb[1] == 1.0                                  # as wide in every frame, and counted

    still = Buffer(90, 16)                      # motion = still: the end state on the first frame
    assert draw_odometer(still, 4, 3, tokens, font, None, Motion(st, None), approx=True) == used
    assert [[still.get(x, y) for x in range(90)] for y in range(16)] == [[marked.get(x, y) for x in range(90)] for y in range(16)]

    none = Buffer(90, 16)                       # nothing to count: nothing to mark; no row over it: no mark
    draw_odometer(none, 4, 3, 0, font, approx=True)
    draw_approx(none, 40, 0)
    assert "≈" not in "".join(text(none, y) for y in range(16))


def test_the_dashboards_number_is_marked_while_its_total_has_estimated_tokens(vm):
    x, y, _, _ = dashboard_layout(180, 52)["hero"]
    assert vm.alltime["estimated"] == IMPORTED_DAYS > 0
    b = screen(vm)
    assert text(b, y + 1, 0, 82).rstrip() == " " * x + "≈" and b.get(x, y + 1).fg == C["accent"]
    assert f"incl. ≈{fmt_tokens(IMPORTED_DAYS)} estimated" in text(b, y)         # the rule says how much (Task 24)
    assert any(b.get(i, y + 2).ch != " " for i in range(x, x + 12))              # the first digit, right under it
    none = copy.copy(vm)
    none.alltime = {**vm.alltime, "estimated": 0}
    plain = screen(none)
    assert not text(plain, y + 1, 0, 82).strip() and "estimated" not in text(plain, y)
    assert [text(plain, j, 0, 82) for j in range(y + 2, y + 13)] == [text(b, j, 0, 82) for j in range(y + 2, y + 13)]
    for st, has in ((UiState(device="win-desk"), False), (UiState(device=""), True),
                    (UiState(harness="codex"), False), (UiState(harness="claude"), True)):
        scoped = vm_with(st)                    # the scope's total: marked when the imported days are in it
        assert bool(scoped.alltime["estimated"]) == has, st
        assert (text(screen(scoped, st), y + 1, 0, 82).strip() == "≈") == has, st
    for cols, rows in ((140, 40), (120, 36), (100, 30)):                         # at every size the number is drawn in
        L = dashboard_layout(cols, rows)
        if L["hero"]:
            hx, hy, _, _ = L["hero"]
            assert screen(vm, cols=cols, rows=rows).get(hx, hy + 1).ch == "≈", (cols, rows)


# ── accounts ──

def test_an_accounts_total_is_marked_on_the_accounts_tab_and_in_the_details(vm):
    st = UiState(range="30d", tab=ACCOUNTS)
    tab_vm = vm_with(st)
    b = screen(tab_vm, st)
    me = tab_vm.devices[0]
    own = next(a for a in me["accounts"] if a["key"] == ESTIMATED_ACCOUNT)
    assert me["is_self"] and own["estimated"] == ESTIMATED_DAYS[0][1] and me["accounts"][0] is own
    assert [a["key"] for d in tab_vm.devices for a in d["accounts"] if a["estimated"]] == [ESTIMATED_ACCOUNT]
    everywhere = sum(m.tokens for m in tab_vm.matrix if m.account == ESTIMATED_ACCOUNT)
    table = row_of(b, "── every account, across its devices ─")
    # this machine's card: its totals and the one account; no other card, no other account
    assert marks(b, 0, 60, 0, table) == ["≈" + fmt_tokens(me["totals"]["all"]), "≈" + fmt_tokens(me["totals"]["range"]),
                                         "≈" + fmt_tokens(own["tokens"])]
    assert marks(b, 60, 180, 0, table) == []
    # the table: the account's cell for this machine, and its total over all linked devices
    assert marks(b, y0=table) == ["≈" + fmt_tokens(own["tokens"]), "≈" + fmt_tokens(everywhere)]
    row = text(b, row_of(b, "≈" + fmt_tokens(everywhere)))
    assert row[81:93].strip() == "≈" + fmt_tokens(own["tokens"]) and "≈" not in row[93:117]      # the other devices' cells: counted

    week = UiState(tab=ACCOUNTS, range="7d")                             # a range the imported days are not in
    b = screen(vm_with(week), week)
    assert marks(b) == ["≈" + fmt_tokens(me["totals"]["all"])]            # only the all-time total still has them

    box = details(vm)                                                    # the dashboard's details: by device, then account
    top = row_of(box, "╭─ last 30 days · details ")
    right = [text(box, y, 102, 150).rstrip() for y in range(top + 2, top + 28)]
    lead = max((m for m in vm.matrix if m.is_self), key=lambda m: m.tokens)
    assert lead.account == ESTIMATED_ACCOUNT and lead.estimated == ESTIMATED_DAYS[0][1]
    assert right[2].startswith("█ macbook") and right[2].split()[-2] == "≈" + fmt_tokens(sum(m.tokens for m in vm.matrix if m.is_self))
    assert right[3].split()[-2] == "≈" + fmt_tokens(lead.tokens)
    assert ["≈" in r for r in right] == [False, False, True, True] + [False] * 22       # no other device, no other account


def test_the_side_column_has_no_account_total_to_mark(vm):
    """The quotas are shares of a limit, not token totals: an imported day is no part of them. Their
    ``≈38 from macbook`` is the split of a quota, and stays what it was."""
    b = screen(vm)
    side = [text(b, y, 136, 178) for y in range(52)]
    top = next(y for y, row in enumerate(side) if row.startswith("── quotas ─"))
    end = next(y for y, row in enumerate(side) if row.startswith("── devices ─"))
    assert [m for row in side[top:end] for m in re.findall(r"≈\S*", row)] == [re.search(r"≈\d+", side[top + 3]).group()]
    assert re.fullmatch(r"▄ ≈\d+ from macbook   ▄ \d+ elsewhere", side[top + 3].rstrip())


# ── devices ──

def test_a_devices_total_is_marked_on_the_panel_the_devices_tab_and_the_cards(vm):
    # the devices panel of the dashboard's side column
    b = screen(vm)
    side = [text(b, y, 136, 178).rstrip() for y in range(52)]
    d = next(y for y, row in enumerate(side) if row.startswith("── devices ─"))
    rows = side[d + 2:d + 5]
    assert [r.rsplit(" ", 1)[-1] for r in rows] == ["≈" + fmt_tokens(vm.devices[0]["totals"]["all"])] + [
        fmt_tokens(dev["totals"]["all"]) for dev in vm.devices[1:]]
    assert len({len(r) for r in rows}) == 1                               # one right edge: the mark is inside the column
    assert [dev["estimated_all"] for dev in vm.devices] == [IMPORTED_DAYS, 0, 0]
    assert [dev["estimates"] for dev in vm.devices] == [
        {"today": 0, "range": ESTIMATED_DAYS[0][1], "all": IMPORTED_DAYS}] + [{"today": 0, "range": 0, "all": 0}] * 2

    # the devices tab: this machine's 30 days and all time; today has none of it
    st = UiState(range="30d", tab=DEVICES)
    tab = screen(vm_with(st), st)
    me = vm.devices[0]
    assert marks(tab, y1=19) == ["≈" + fmt_tokens(me["totals"]["range"]), "≈" + fmt_tokens(me["totals"]["all"])]
    row = text(tab, 7)
    assert [row[101:113].strip(), row[113:125].strip(), row[125:137].strip()] == [
        fmt_tokens(me["totals"]["today"]), "≈" + fmt_tokens(me["totals"]["range"]), "≈" + fmt_tokens(me["totals"]["all"])]
    assert row[136] != " " and row[124] != " "                           # right-aligned where they were: the mark goes left

    # a card of the accounts tab, with its figures' column where it was
    st = UiState(range="30d", tab=ACCOUNTS)
    cards = screen(vm_with(st), st)
    mine, other = text(cards, 5, 3, 59), text(cards, 5, 62, 118)
    assert mine[18:].rstrip() == f"{'≈' + fmt_tokens(me['totals']['all']):>6} tokens, all time"     # before the five cells, or in them
    assert other[18] == " " and other[19:].rstrip() == f"{fmt_tokens(vm.devices[1]['totals']['all']):>5} tokens, all time"
    assert mine.index(" tokens, all time") == other.index(" tokens, all time")

    codex = UiState(range="30d", tab=DEVICES, harness="codex")                        # a scope the imported days are not in
    assert marks(screen(vm_with(codex), codex)) == []


def test_the_devices_panel_keeps_its_columns_while_a_marked_total_counts_up():
    devices = [dict(PANEL_DEVICES[0], estimated_all=5), dict(PANEL_DEVICES[1], estimated_all=0), dict(PANEL_DEVICES[2])]

    def panel(motion=None) -> Buffer:
        b = Buffer(46, 8)
        draw_device_panel(b, 2, 0, 42, devices, False, "octant", **({} if motion is None else {"motion": motion}))
        return b

    rest = panel()
    assert [text(rest, y, 12, 44).rstrip() for y in range(2, 5)] == [      # the mark is a cell of the totals' column: the
        "█ mac-mini this machine" + " " * 3 + "≈29.7B", "█ win-desk pulled 29s" + " " * 6 + "13.6B",     # states have one less,
        "█ laptop   asleep · 2h" + " " * 6 + "5.4B"]                                                     # and say it shorter
    st = replace(UiState(), entered_at=100.0)
    roller, totals = Roller(), []
    for ms in range(0, 1100, 40):
        b = panel(Motion(st, 100.0 + ms / 1000, roller))
        totals.append(text(b, 2, 12, 44).rstrip().rsplit(" ", 1)[-1])
        assert text(b, 2, 12, 37) == text(rest, 2, 12, 37) and text(b, 3, 12, 37) == text(rest, 3, 12, 37)    # nothing shifts
        assert "≈" not in text(b, 3) + text(b, 4)
    assert totals[0] == "≈0" and totals[-1] == "≈29.7B" and all(t.startswith("≈") for t in totals)
    still = panel(Motion(st, None))                                      # still: the end on the first frame
    assert [text(still, y) for y in range(8)] == [text(rest, y) for y in range(8)]


# ── the calendar ──

DAYS = [(TODAY - timedelta(days=i), 1_000_000 * (1 + i % 9)) for i in range(399, -1, -1)]
VALUE = dict(DAYS)


def ago(n: int) -> date:
    return TODAY - timedelta(days=n)


def cal(gs: str = "octant", estimated=None, selected: date | None = None, w: int = 128, **kw) -> Buffer:
    b = Buffer(w + 8, 12)
    draw_calendar(b, 4, 1, w, DAYS, None, gs, selected, estimated=estimated, **kw)
    return b


def square(b: Buffer, d: date) -> tuple[str, str]:
    """The two cells of a day's square, and their colour."""
    at = [(x, y) for y in range(b.rows) for x in range(b.cols) if b.hit_at(x, y) == "day:" + d.isoformat()]
    assert len(at) == 2 and at[0][1] == at[1][1] and at[1][0] == at[0][0] + 1
    return "".join(b.get(x, y).ch for x, y in at), b.get(*at[0]).fg


def test_a_day_is_an_estimated_one_when_more_than_half_of_it_is():
    assert ESTIMATED_SHARE == 0.5
    assert mostly_estimated(100, 51) and mostly_estimated(100, 100) and mostly_estimated(1, 1)
    assert not mostly_estimated(100, 50) and not mostly_estimated(100, 0) and not mostly_estimated(100, None)
    assert not mostly_estimated(0, 0) and not mostly_estimated(None, 5) and not mostly_estimated(0, 5)


@pytest.mark.parametrize("gs", SETS)
def test_a_mostly_estimated_day_is_drawn_as_bars_in_its_own_colour(gs):
    whole, most, half, some = ago(3), ago(40), ago(41), ago(200)
    estimated = {whole: VALUE[whole], most: VALUE[most] * 0.51, half: VALUE[half] * 0.5, some: VALUE[some] * 0.1}
    plain, b = cal(gs), cal(gs, estimated)
    full = square(plain, ago(1))[0]
    assert {square(plain, d)[0] for d, _ in DAYS[-380:]} == {full}       # one square for every day
    bars = square(b, whole)[0]
    assert bars != full and bars.strip() and square(b, most)[0] == bars   # another shape: lighter than the square
    assert square(b, half)[0] == square(b, some)[0] == full              # half or less: a day like any other
    for d in (whole, most, half, some, ago(1)):
        assert square(b, d)[1] == square(plain, d)[1]                    # its step's colour: the five steps stay readable
    if gs in ("octant", "sextant"):
        assert bars[0] == bars[1] == full[1]                             # the square's first and third pixel columns
    else:
        assert bars == "□ " and full == "■ "                             # no such pixels: the square's outline
    changed = {(x, y) for y in range(2, 12) for x in range(b.cols) if b.get(x, y) != plain.get(x, y)}
    assert len(changed) in (2, 4) and all(b.hit_at(x, y) in ("day:" + whole.isoformat(), "day:" + most.isoformat()) for x, y in changed)
    assert all(b.claimed(x, y) == plain.claimed(x, y) and b.hit_at(x, y) == plain.hit_at(x, y)
               for y in range(12) for x in range(b.cols))
    chosen = cal(gs, estimated, selected=whole)                          # the day the cursor is on: the accent, still as bars
    assert square(chosen, whole) == (bars, C["accent"])


@pytest.mark.parametrize("gs", SETS)
def test_the_key_names_the_imported_days_only_while_one_is_on_show(gs):
    plain = text(cal(gs), 1)
    assert plain.rstrip().endswith(" more ──") and "≈" not in plain and "imported" not in plain
    shown = cal(gs, {ago(3): VALUE[ago(3)]})
    rule = text(shown, 1)
    assert f" {IMPORTED}   less " in rule and IMPORTED == "≈ imported from Claude Code's stats"
    at = rule.index(" " + IMPORTED)
    sample = rule[at - 2:at].strip() if gs in ("octant", "sextant") else rule[at - 1]
    assert sample == square(shown, ago(3))[0].strip() and rule[at - 3 if gs in ("octant", "sextant") else at - 2] == " "
    assert shown.get(at - 1, 1).fg == mix(C["bg2"], C["fg1"], 0.57) and shown.get(at + 2, 1).fg == C["fg2"]   # a middle step, dim words
    assert rule[rule.index("less "):] == plain[plain.index("less "):]    # the five steps after it, as they were
    # nothing on show is mostly estimated: a part of a day, a day before the grid, or no days at all
    for estimated in ({ago(3): VALUE[ago(3)] * 0.5}, {ago(399): VALUE[ago(399)]}, {}, None):
        b = cal(gs, estimated)
        assert [[b.get(x, y) for x in range(b.cols)] for y in range(12)] == [
            [cal(gs).get(x, y) for x in range(b.cols)] for y in range(12)], estimated
    assert ago(399) < min(d for d, _ in DAYS[-378:])                     # 55 weeks: that day is off the grid


def test_the_key_says_it_in_fewer_words_where_the_rule_is_short():
    estimated = {ago(3): VALUE[ago(3)]}
    for w, says in ((128, IMPORTED), (79, IMPORTED), (78, "≈ imported"), (54, "≈ imported"), (53, None), (40, None)):
        b = cal("octant", estimated, w=w)
        rule = text(b, 1)
        assert rule.rstrip().endswith(" more ──") and len(rule.rstrip()) == 4 + w, w
        if says is None:
            assert "≈" not in rule, w
        else:
            assert f" {says}   less " in rule and (says == IMPORTED or "Claude" not in rule), w
        assert square(b, ago(3))[0] != square(b, ago(1))[0]              # the day itself is drawn as one at any width


def test_the_inspected_days_line_says_how_much_of_it_was_imported():
    estimated = {ago(3): VALUE[ago(3)], ago(40): VALUE[ago(40)] * 0.1}
    whole = text(cal("octant", estimated, selected=ago(3)), 1)
    assert whole.rstrip().endswith(f"Sun 6 Dec 2026   {fmt_tokens(VALUE[ago(3)])}   ≈ {fmt_tokens(VALUE[ago(3)])} imported ──")
    part = cal("octant", estimated, selected=ago(40))                    # a part of the day: still said, though the day is a square
    line = text(part, 1)
    assert line.rstrip().endswith(f"   {fmt_tokens(VALUE[ago(40)])}   ≈ {fmt_tokens(VALUE[ago(40)] * 0.1)} imported ──")
    at = line.index("≈")
    assert part.get(at, 1).fg == part.get(at + 4, 1).fg == C["fg2"] and square(part, ago(40))[0] == square(cal(), ago(1))[0]
    none = text(cal("octant", estimated, selected=ago(1)), 1)            # a day with none: as it was
    assert "≈" not in none and "imported" not in none and none == text(cal("octant", None, selected=ago(1)), 1)
    split = text(cal("octant", estimated, selected=ago(3), split=[("macbook", 3.0), ("win-desk", 1.0)]), 1)
    assert split.rstrip().endswith(f"≈ {fmt_tokens(VALUE[ago(3)])} imported   macbook 75% · win-desk 25% ──")   # then the devices


def test_the_dashboards_calendar_marks_the_demos_imported_days(vm):
    days = {TODAY - timedelta(days=n): tokens for n, tokens in ESTIMATED_DAYS}
    assert vm.estimated_daily == days
    mostly = {d for d, t in days.items() if mostly_estimated(dict(vm.daily)[d], t)}
    old = {d for d in days if (TODAY - d).days > 45}                     # an old day's own tokens are a few million at most
    assert len(old) == 4 and old <= mostly
    assert mostly == set(days) or pinned_now() != NOW                    # at the pinned 15:00 the recent one is too: all five
    b = screen(vm, gs="quadrant")
    y = row_of(b, "── activity ─")
    assert f"□ {IMPORTED}   less ■ ■ ■ ■ ■  more ──" in text(b, y, 4, 132)
    hollow = {b.hit_at(x, j) for j in range(y + 2, y + 9) for x in range(4, 132) if b.get(x, j).ch == "□"}
    assert hollow == {"day:" + d.isoformat() for d in mostly}             # those days, and no other
    day = TODAY - timedelta(days=ESTIMATED_DAYS[0][0])
    st = UiState(day=day)
    line = text(screen(vm, st), y, 4, 132)
    assert f"   {fmt_tokens(dict(vm.daily)[day])}   ≈ {fmt_tokens(ESTIMATED_DAYS[0][1])} imported   " in line   # however much of it
    assert "≈" not in text(screen(vm, UiState(day=TODAY - timedelta(days=8))), y, 4, 132)

    for scope in (UiState(metric="cost"), UiState(metric="sessions"), UiState(harness="codex"), UiState(device="win-desk")):
        other = vm_with(scope)                                           # not tokens, or not where the days were imported
        b = screen(other, scope, gs="quadrant")
        assert "≈" not in text(b, y, 4, 132) and "imported" not in text(b, y, 4, 132), scope
        assert not any(b.get(x, j).ch == "□" for j in range(y + 2, y + 9) for x in range(4, 132)), scope
        picked = replace(scope, day=day)
        assert "imported" not in text(screen(vm_with(picked), picked), y, 4, 132), scope
    assert "≈" not in text(screen(alone(vm), UiState(day=TODAY - timedelta(days=8))), y, 4, 132)


# ── hourly: a day with no hours ──

def noon(d: date) -> int:
    return hour_of(datetime(d.year, d.month, d.day, 12).timestamp())


def usage(store: Store, uid: str, model: str, tokens: int, hour: int) -> None:
    store.upsert_session(uid, harness="claude", sid=uid.split(":")[-1], account="claude:a", project="/p")
    store.add_usage(uid, "claude", "claude:a", model, hour, input=tokens)
    store.recompute_sessions([uid])


@pytest.fixture
def imported(tmp_path) -> Query:
    """An hour of real use today and yesterday, and two imported days: 2,405 tokens of ``m`` two days
    ago (not a multiple of 24), 240 of ``old`` four days ago, and 160 of ``m`` today."""
    s = Store(tmp_path / "s.sqlite", device_id="dev")
    usage(s, "claude:r1", "m", 500, hour_of(NOW - 3600))
    usage(s, "claude:r2", "m", 300, hour_of(NOW - 86400))
    s.replace_estimated("cc-stats:", "claude", {                         # as the collector keeps them: a row a day and model
        ("cc-stats:" + ago(2).isoformat(), "m", noon(ago(2)), "claude:a"): 2405,
        ("cc-stats:" + ago(4).isoformat(), "old", noon(ago(4)), "claude:a"): 240,
        ("cc-stats:" + TODAY.isoformat(), "m", noon(TODAY), "claude:a"): 160})
    s.commit()
    return Query(s.reader())


def test_an_imported_day_is_spread_over_its_hours_and_is_never_a_spike_at_noon(imported):
    f = Filters.for_range("7d", NOW)
    hourly = imported.model_series(f, "hourly", NOW)
    bins = hourly["bins"]
    m, old = hourly["rows"]
    assert (m["model"], old["model"]) == ("m", "old") and len(bins) >= 6 * 24 and bins[1] - bins[0] == 3600
    of = lambda d: [i for i, b in enumerate(bins) if datetime.fromtimestamp(b).date() == d]  # noqa: E731
    day = of(ago(2))
    assert len(day) == 24
    assert [m["series"][i] for i in day] == [101] * 5 + [100] * 19 == [m["est_series"][i] for i in day]   # whole tokens: 2,405
    at_noon = day[12]
    assert datetime.fromtimestamp(bins[at_noon]).hour == 12 and m["series"][at_noon] == 100     # noon is an hour like the rest
    today = of(TODAY)                                                    # today so far: the hours the bins have of it
    assert len(today) == 16 and [m["est_series"][i] for i in today] == [10] * 16
    assert m["series"][today[-2]] == 510 and m["est_series"][today[-2]] == 10        # with the real hour on top
    assert m["peak"] == 510 and max(m["series"]) == 510                  # the peak is the hour that was worked
    assert sum(m["series"]) == m["value"] == m["tokens"] == 500 + 300 + 2405 + 160 and m["estimated"] == 2405 + 160
    assert sum(m["est_series"]) == m["estimated"]
    assert [old["series"][i] for i in of(ago(4))] == [10] * 24 and old["estimated"] == old["tokens"] == 240 == sum(old["series"])
    assert sum(r["value"] for r in hourly["rows"]) == imported.kpis(f)["tokens"]     # the charts add up to the range's total

    daily = imported.model_series(f, "daily", NOW)                       # daily bins: the day is its own bin, whole
    m, old = daily["rows"]
    index = {datetime.fromtimestamp(b).date(): i for i, b in enumerate(daily["bins"])}
    assert m["series"][index[ago(2)]] == 2405 == m["est_series"][index[ago(2)]]
    assert (m["series"][index[TODAY]], m["est_series"][index[TODAY]]) == (660, 160) and m["series"][index[ago(1)]] == 300
    assert m["est_series"][index[ago(1)]] == 0 and (m["value"], m["estimated"]) == (3365, 2565)

    day24 = imported.model_series(Filters.for_range("24h", NOW), "daily", NOW)      # the last 24 hours are always by the hour
    (only,) = day24["rows"]
    assert sum(only["series"]) == only["value"] == 500 + 160 and max(only["est_series"]) == 10      # today's, not the older days'

    cost = imported.model_series(replace(f, metric="cost"), "hourly", NOW)          # only tokens are estimated
    assert all(r["est_series"] is None for r in cost["rows"]) and all(r["value"] == 0 or r["model"] == "m" for r in cost["rows"])
    sessions = imported.model_series(replace(f, metric="sessions"), "hourly", NOW)  # an imported day is no session
    assert [(r["model"], r["value"], r["est_series"]) for r in sessions["rows"]] == [("m", 2.0, None)]


def test_which_columns_of_a_chart_are_mostly_estimated():
    series, est = [10, 10, 0, 10], [10, 4, 0, 6]
    assert estimated_columns(series, est, 4) == [True, False, False, True]
    assert estimated_columns(series, est, 8) == [True, True, False, False, False, False, True, True]     # a point: two columns
    assert estimated_columns(series, est, 2) == [True, True]              # two points a column: 14 of 20, 6 of 10
    assert estimated_columns(series, [0, 4, 0, 6], 2) == [False, True]
    assert estimated_columns(series, est, 10, ends=True) == [True] * 2 + [False] * 6 + [True] * 2        # ends on its end points
    assert estimated_columns(series, None, 4) == [False] * 4 == estimated_columns(series, [], 4)
    assert estimated_columns([], est, 3) == [False] * 3 and estimated_columns(series, est, 0) == []
    assert peak_estimated([1, 9, 3], [0, 2, 0]) and not peak_estimated([1, 9, 3], [1, 0, 3])
    assert not peak_estimated([1, 9, 3], None) and not peak_estimated([], [1])


def test_a_chart_dims_its_estimated_columns_and_marks_its_total_and_its_peak():
    bins = [NOW - (9 - i) * 86400 for i in range(10)]
    row = {"model": "claude-opus-5-5", "harness": "claude", "share": 0.6, "value": 151.0, "peak": 40.0,
           "series": [5, 5, 40, 5, 5, 30, 5, 5, 11, 40], "est_series": [0, 0, 40, 0, 0, 0, 0, 0, 6, 0]}
    plain_row = {**row, "est_series": None}
    other = {"model": "gpt-5.5", "harness": "codex", "share": 0.4, "value": 90.0, "peak": 30.0, "series": [9] * 10}
    w = GUTTER + 10 + RIGHT

    def chart(rows) -> Buffer:
        b = Buffer(w + 4, 12)
        assert draw_model_charts(b, 2, 0, w, rows, bins, 5, True, now=NOW) == 8
        return b

    b, plain = chart([row, other]), chart([plain_row, other])
    px = 2 + GUTTER
    sunk = mix(HARNESS["claude"], C["bg2"], ESTIMATED_DIM)
    inks = [b.get(px + c, 3).fg for c in range(10)]
    assert inks == [HARNESS["claude"]] * 2 + [sunk] + [HARNESS["claude"]] * 5 + [sunk] + [HARNESS["claude"]]
    assert b.get(px + 2, 2).fg == sunk and b.get(px + 9, 2).fg == HARNESS["claude"]      # both rows of a tall column
    assert [b.get(px + c, j).ch for j in (2, 3) for c in range(10)] == [plain.get(px + c, j).ch for j in (2, 3) for c in range(10)]
    assert sunk not in {plain.get(x, y).fg for y in range(12) for x in range(w + 4)}
    assert text(b, 2).rstrip().endswith(" ≈151") and text(plain, 2).rstrip().endswith("  151")   # right-aligned: the mark goes left
    assert "peak ≈40" in text(b, 3) and "peak 40" in text(plain, 3)      # the first of the largest bins is an imported day
    assert "≈" not in text(b, 5) + text(b, 6) and text(b, 5) == text(plain, 5)           # the row with no imported day
    later = chart([{**row, "series": [5, 5, 40, 5, 5, 30, 5, 5, 11, 41], "peak": 41.0}, other])      # a worked day is the peak: no mark on it
    assert "peak 41" in text(later, 3) and text(later, 2).rstrip().endswith("≈151")
    off = Buffer(w + 4, 12)                                               # a bin before the range stays in bg3
    draw_model_charts(off, 2, 0, w, [row, other], bins, 5, True, now=NOW, lit_from=3)
    assert [off.get(px + c, 3).fg for c in range(4)] == [C["bg3"]] * 3 + [HARNESS["claude"]]


def test_the_demos_hourly_charts_show_an_imported_day_as_a_low_dim_stretch():
    st = UiState(view="hourly")
    hourly = vm_with(st)
    rows = hourly.models["rows"]
    opus = rows[0]
    assert opus["model"] == ESTIMATED_MODEL and [bool(r["est_series"]) for r in rows[:5]] == [True] + [False] * 4
    day = TODAY - timedelta(days=ESTIMATED_DAYS[0][0])
    spread = [e for e in opus["est_series"] if e]
    assert len(spread) == 24 and sum(spread) == ESTIMATED_DAYS[0][1] == opus["estimated"]
    assert max(spread) - min(spread) <= 1 and max(spread) < opus["peak"] / 10            # a level, far under a busy hour
    assert {datetime.fromtimestamp(b).date() for b, e in zip(hourly.models["bins"], opus["est_series"]) if e} == {day}
    b = screen(hourly, st)
    top = row_of(b, "── models ─")
    assert "tokens per hour" in text(b, top) and text(b, top + 2, 4, 132).rstrip().endswith("≈" + fmt_tokens(opus["value"]))
    px, pw = 4 + GUTTER, 128 - GUTTER - RIGHT
    sunk = mix(HARNESS["claude"], C["bg2"], ESTIMATED_DIM)
    dim = [c for c in range(pw) if b.get(px + c, top + 3).fg == sunk]
    assert dim and dim == list(range(dim[0], dim[-1] + 1)) and len(dim) <= 6             # one stretch, a day wide
    assert all(b.get(px + c, top + 2).ch == " " and b.get(px + c, top + 3).ch in "▁▂▃" for c in dim)  # low: no spike (16 levels)
    assert any(b.get(px + c, top + 2).ch != " " for c in range(pw))                      # where a worked hour does reach the top row
    assert sunk not in {b.get(x, y).fg for y in range(top + 5, top + 17) for x in range(4, 132)}       # the other rows: none

    st = UiState(tab=MODELS)                                              # the models tab: the same in its filled charts
    tab_vm = vm_with(st)
    tab = screen(tab_vm, st)
    assert marks(tab) == ["≈" + fmt_tokens(tab_vm.models["rows"][0]["tokens"]), "≈" + fmt_tokens(tab_vm.models["rows"][0]["value"])]
    assert sum(tab.get(x, y).fg == sunk for y in range(20, 24) for x in range(26, 162)) >= 2


# ── the demo's days ──

def test_the_demo_imports_a_few_days_for_one_claude_account_on_this_machine():
    store, _ = demo_store()
    rows = store.conn.execute("SELECT uid, device, harness, account, model, hour, cache_read, input, output, cost, requests "
                              "FROM usage WHERE est=1 ORDER BY hour DESC").fetchall()
    assert len(rows) == len(ESTIMATED_DAYS) == 5
    for (n, tokens), r in zip(ESTIMATED_DAYS, rows):
        day = TODAY - timedelta(days=n)
        assert r["uid"] == ESTIMATED_UID + day.isoformat() and (r["device"], r["harness"]) == ("", "claude")
        assert (r["account"], r["model"]) == (ESTIMATED_ACCOUNT, ESTIMATED_MODEL) == ("claude:alex", "claude-opus-5-5")
        assert r["hour"] == noon(day) and r["cache_read"] == tokens       # as the importer keeps them: at noon, in one figure
        assert (r["input"], r["output"], r["cost"], r["requests"]) == (0, 0, 0, 0)
    assert [n for n, _ in ESTIMATED_DAYS] == sorted(n for n, _ in ESTIMATED_DAYS) and ESTIMATED_DAYS[0][0] < 30 < ESTIMATED_DAYS[1][0]
    assert not store.conn.execute("SELECT 1 FROM sessions WHERE uid LIKE ?", (ESTIMATED_UID + "%",)).fetchone()   # a day is no session
    short, _ = demo_store(days=40)                                       # a shorter demo keeps the days it has
    assert short.conn.execute("SELECT count(*) FROM usage WHERE est=1").fetchone()[0] == 1


def test_the_imported_days_change_no_ranking(vm):
    """Mid-range days: with them or without, the same account, device and model lead, in the same order."""
    assert pinned_now() == vm.now
    without = lambda rows, key="tokens": sorted(rows, key=lambda r: -(r[key] - (r.get("estimated") or 0)))  # noqa: E731
    assert [a["key"] for a in without(vm.accounts)] == [a["key"] for a in vm.accounts]
    assert [r["model"] for r in without(vm.models["rows"])] == [r["model"] for r in vm.models["rows"]]
    for d in vm.devices:
        assert [a["key"] for a in without(d["accounts"])] == [a["key"] for a in d["accounts"]]
    by_total = sorted(vm.devices, key=lambda d: -d["totals"]["all"])       # the devices, by what they used of all time
    assert [d["id"] for d in sorted(vm.devices, key=lambda d: -(d["totals"]["all"] - d["estimated_all"]))] == [d["id"] for d in by_total]
    assert by_total[0]["is_self"]
    assert IMPORTED_DAYS < 0.03 * vm.alltime["tokens"]                    # and they are a small part of the whole
