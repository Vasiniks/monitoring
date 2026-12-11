"""The sessions, devices, accounts, models and projects tabs, a session's details, help, the toast,
search, rename and paste. The tabs at three sizes, in still mode and with one device are in
test_tabs_r7.py."""

from __future__ import annotations

import re
import time
from dataclasses import replace
from datetime import date

import pytest
from conftest import demo_app, demo_query, pinned_now, vm_with
from textual import events

from agentmon import config
from agentmon.demo import LABELS, DemoLive
from agentmon.query import Filters, Query, fmt_approx, fmt_cost, fmt_tokens
from agentmon.store import Store
from agentmon.tui import app as app_module
from agentmon.tui.canvas import Canvas
from agentmon.tui.cells import Buffer
from agentmon.tui.inputline import PASTE_MOST, InputLine
from agentmon.tui.model import PRIVATE_FIELDS, SESSIONS_LISTED, peer_safe
from agentmon.tui.palette import HARNESS, C, mix
from agentmon.tui.model import quota_names
from agentmon.tui.side import reset_words
from agentmon.tui.state import UiState, apply_action, apply_key, apply_paste
from agentmon.tui.views import draw_screen, input_hint, tab_rows
from agentmon.tui.views.tabs import (
    _quota_tones,
    account_book,
    account_windows,
    accounts_plan,
    body_rows,
    braille_blit,
    draw_accounts,
    draw_devices,
    draw_help,
    draw_models,
    draw_projects,
    draw_session_detail,
    draw_sessions,
    draw_toast,
    session_columns,
    session_rows,
    sessions_note,
    squarify,
)


@pytest.fixture(autouse=True)
def demo_holds_still(monkeypatch):
    """No batch of demo tokens lands in the middle of a test."""
    monkeypatch.setattr(DemoLive, "GAP", (1e9, 2e9))


def text_of(b: Buffer) -> str:
    return "\n".join(b.row_text(y) for y in range(b.rows))


def screen(vm, st, cols=180, rows=52, **kw) -> Buffer:
    b = Buffer(cols, rows)
    draw_screen(b, vm, st, "octant", "blocks", **kw)
    return b


# ── the brief's tests ──

def test_sessions_long_title(vm_fixture):
    vm_fixture.sessions[0]["title"] = "x" * 200
    b = Buffer(180, 52); draw_sessions(b, (0, 2, 180, 49), vm_fixture, UiState(tab=1))
    row = "".join(b.get(i, 7).ch for i in range(180)).rstrip()   # first data row, under its device's line
    assert "…" in row and row.endswith(fmt_tokens(vm_fixture.sessions[0]["tokens"]))


def test_sessions_selection_scrolls(vm_fixture):
    st = UiState(tab=1, sel=len(vm_fixture.sessions) - 1)
    b = Buffer(180, 30); draw_sessions(b, (0, 2, 180, 27), vm_fixture, st)
    # The brief looks at column 1; the mockup's row starts at column 2 (fillBg(2, ry, W, 1, C.bg1)).
    assert any(b.get(2, y).bg == C["bg1"] for y in range(2, 29))


def test_help_dims_and_lists_keys(vm_fixture):
    b = Buffer(180, 52); draw_help(b, vm_fixture)
    text = "\n".join("".join(b.get(x, y).ch for x in range(180)) for y in range(52))
    assert "harness" in text and "daily / hourly" in text


def test_sessions_search(vm_fixture):
    st = UiState(tab=1, search="zzz-no-match")
    b = Buffer(180, 52); draw_sessions(b, (0, 2, 180, 49), vm_with(st), st)
    assert "0 of" in "".join(b.get(x, 2).ch for x in range(180))


async def test_rename_account_writes_label(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.press("4", "e", "ctrl+u", *"Work", "enter"); await pilot.pause()
        assert "Work" in app.query_one(Canvas).text_dump()


# ── carried from the review of Task 10 ──

async def test_rename_that_cannot_be_saved_gives_a_toast(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()

    def refuse(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied")

    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        key, before = app.vm.accounts[0]["key"], app.vm.accounts[0]["label"]
        monkeypatch.setattr("pathlib.Path.write_text", refuse)
        await pilot.press("4", "e", "ctrl+u", *"Work", "enter")
        await pilot.pause()
        text = app.query_one(Canvas).text_dump()
        assert app.is_running and app.st.input is None
        assert "couldn't save the label" in text and "Work" not in text
        assert app.vm.accounts[0]["label"] == before and key not in app.cfg.labels
    assert key not in config.load().labels


async def test_paste_goes_into_the_open_input(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        before = app.st
        app.post_message(events.Paste("web\nhook"))                      # nothing is open: ignored
        await pilot.pause()
        assert app.st == before

        await pilot.press("slash", "a", "b", "left")
        app.post_message(events.Paste("Fix\r\n \x1b[31mflaky\x07\t"))    # at the cursor, between a and b
        await pilot.pause()
        assert app.st.search == "aFix [31mflakyb" and app.st.input.cursor == len("aFix [31mflaky")
        assert app.st.tab == 1 and "/ aFix [31mflakyb" in app.query_one(Canvas).text_dump().split("\n")[51]
        await pilot.press("escape", "4", "e", "ctrl+u")
        app.post_message(events.Paste("Team\nA\x00"))
        await pilot.pause()
        assert app.st.input.text == "TeamA" and app.st.search == ""
        await pilot.press("enter")
        assert app.vm.accounts[0]["label"] == "TeamA"


async def test_y_copies_the_resume_command_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "TOAST_SECONDS", 0.3)
    monkeypatch.setenv("AGENTMON_MOTION", "still")                       # a toast is not motion: it still shows
    app = demo_app()
    copied = []
    app.copy_to_clipboard = copied.append
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        canvas = app.query_one(Canvas)
        local = next(i for i, s in enumerate(app.vm.sessions) if not s["device"])
        command = app.vm.sessions[local]["resume"]
        await pilot.press(*["down"] * local, "y")
        assert copied == [command] and re.match(r"(claude --resume|codex resume|opencode --session|\w+ --resume) demo-\d{5}$", command)
        rows = canvas.text_dump().split("\n")
        note = f"copied: {command}"
        assert rows[48].rstrip().endswith(f"│ {note} │") and rows[47].rstrip().endswith("╮")
        x = rows[48].index(note)
        assert x + len(note) == 180 - 4                                  # bottom right, as the mockup's
        cell = canvas.frame.get(x, 48)
        assert (cell.fg, cell.bg, cell.bold) == (C["fg1"], C["bg1"], False)
        await pilot.pause(0.6)                                           # the only overlay that times out
        assert "copied:" not in canvas.text_dump()

        await pilot.press("enter", "y")                                  # in the details too
        assert copied == [command, command] and "copied:" in canvas.text_dump()


async def test_y_on_a_peer_session_copies_nothing(tmp_path):
    app = demo_app()
    copied = []
    app.copy_to_clipboard = copied.append
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        peer = next(i for i, s in enumerate(app.vm.sessions) if s["device"])
        device = app.vm.sessions[peer]["device"]
        await pilot.press(*["down"] * peer, "y")
        text = app.query_one(Canvas).text_dump()
        assert copied == [] and f"resume is on {device}" in text and "copied" not in text


def test_peer_session_detail_has_no_resume_and_no_path(vm_fixture):
    peer = next(s for s in vm_fixture.sessions if s["device"])
    st = UiState(tab=1, sel=vm_fixture.sessions.index(peer), detail=peer["uid"])
    vm = vm_with(st)
    s = vm.detail
    assert s["uid"] == peer["uid"] and s["device"] in ("win-desk", "win-laptop")
    assert all(s.get(k) in (None, {}, "") for k in ("first_prompt", "path", "resume", "extra"))
    for b in (screen(vm, st), screen(vm, st, 120, 40)):
        text = text_of(b)
        y = next(i for i, row in enumerate(text.split("\n")) if f"resume on {s['device']}" in row)
        x = text.split("\n")[y].index("resume on")
        assert b.get(x, y).fg == C["fg2"] and b.get(x, y).bg == C["bg0"]
        assert "--resume" not in text and "--session" not in text and "$ " not in text
        assert "y copy" not in text.replace("y copy resume", "")         # the key bar's, for the tab
        assert "~/" not in text and "Please look at" not in text         # no path, no first prompt
    b = Buffer(60, 48)
    draw_session_detail(b, (2, 0, 44, 47), s, now=vm.now)
    assert f"resume on {s['device']}" in text_of(b) and "~/" not in text_of(b)


# ── the view model: counts, details, what a peer's session may show ──

def test_view_model_counts_sessions_with_and_without_the_search(vm_fixture):
    q, _ = demo_query()
    assert vm_fixture.sessions_matched == vm_fixture.sessions_total == q.session_count(UiState(range="30d").filters(pinned_now()))
    assert vm_fixture.sessions_matched >= len(vm_fixture.sessions) > 100 and vm_fixture.detail is None
    project = vm_fixture.sessions[0]["project"]
    for st in (UiState(range="30d", search="websocket"), UiState(range="30d", chips=(("project", project),)),
               UiState(range="30d", chips=(("day", date.fromtimestamp(vm_fixture.now).isoformat()),))):
        vm = vm_with(st)
        assert 0 < vm.sessions_matched == len(vm.sessions) < vm.sessions_total == vm_fixture.sessions_total
    harness = vm_with(UiState(range="30d", harness="codex"))                         # the harness is no chip: it is the whole list
    assert harness.sessions_matched == harness.sessions_total < vm_fixture.sessions_total
    everything = vm_with(UiState(range="all"))
    assert everything.sessions_matched > len(everything.sessions) == SESSIONS_LISTED


def test_search_is_on_the_listed_title_project_model_branch_and_id(tmp_path):
    store = Store(tmp_path / "s.sqlite", device_id="me")
    now = time.time()
    for sid, fields in (("a1", {"title": "Tidy the queue", "first_prompt": "please look at zebra"}),
                        ("b2", {"title": "", "first_prompt": "untitled okapi work"}),
                        ("c3", {"title": "Third", "project": "~/code/heron", "branch": "feat/ibis"}),
                        ("d4", {"title": "Fourth", "model": "gpt-walrus"})):
        store.upsert_session(f"codex:{sid}", harness="codex", sid=sid, started=now - 60, updated=now, **fields)
    store.commit()
    q = Query(store.reader())

    def found(text):
        return sorted(s["sid"] for s in q.sessions(Filters.for_range("all", search=text)))

    assert found("queue") == ["a1"] and found("heron") == ["c3"] and found("ibis") == ["c3"]
    assert found("walrus") == ["d4"] and found("b2") == ["b2"]
    assert found("okapi") == ["b2"]                                      # a first prompt that is the listed title
    assert found("zebra") == []                                          # and one that is not on screen
    assert q.session_count(Filters.for_range("all", search="i")) == len(found("i")) == 3
    assert q.session_count(Filters.for_range("all")) == 4


def test_account_totals_ignore_the_range(vm_fixture):
    q, _ = demo_query()
    totals = q.account_totals(Filters.for_range("24h", pinned_now()))
    assert totals == q.account_totals(Filters.for_range("all")) and sum(totals.values()) == vm_fixture.alltime["tokens"]
    for a in vm_fixture.accounts:
        assert a["alltime"] == totals.get(a["key"], 0) >= a["tokens"]
    one = q.account_totals(Filters.for_range("30d", pinned_now(), devices=frozenset({"win-desk"}), accounts=frozenset({"x"})))
    assert 0 < sum(one.values()) < sum(totals.values())                  # the device counts, the account chip does not


def test_peer_sessions_lose_what_is_never_shared(vm_fixture):
    row = {"uid": "p/claude:1", "sid": "1", "device": "p", "title": "do it", "first_prompt": "do it", "path": "/x/y.jsonl",
           "resume": "claude --resume 1", "extra": "{}", "project": "/srv/work/atlas"}
    safe = peer_safe(row)
    assert safe == {"uid": "p/claude:1", "sid": "1", "device": "p", "title": "1", "first_prompt": None, "path": None,
                    "resume": None, "extra": None, "project": "atlas"}
    assert row["resume"] and peer_safe({**row, "title": "Named"})["title"] == "Named"
    mine = {**row, "device": ""}
    assert peer_safe(mine) is mine
    peers = [s for s in vm_fixture.sessions if s["device"]]
    assert len(peers) > 20 and all(s[k] is None for s in peers for k in PRIVATE_FIELDS)
    assert all("/" not in s["project"] for s in peers)
    assert any(s["resume"] and s["first_prompt"] for s in vm_fixture.sessions if not s["device"])


def test_details_come_with_the_view_model(vm_fixture):
    local = next(s for s in vm_fixture.sessions if not s["device"] and s["uid"] not in {x["uid"] for x in vm_fixture.live})
    d = vm_with(UiState(tab=1, detail=local["uid"])).detail
    assert d["uid"] == local["uid"] and d["models"] and d["timeline"] and d["resume"] == local["resume"]
    assert d["device_name"] == "macbook" and d["live"] is None
    assert d["account_label"] in {a["label"] for a in vm_fixture.accounts}
    live = vm_with(UiState(tab=1, detail=vm_fixture.live[0]["uid"])).detail
    assert live["uid"] == vm_fixture.live[0]["uid"] and live["live"]["harness"] == vm_fixture.live[0]["harness"]
    assert vm_with(UiState(tab=1, detail="claude:no-such-session")).detail is None


# ── the sessions table ──

def test_sessions_are_on_the_mockups_columns(vm_fixture):
    b = screen(vm_fixture, UiState(range="30d", tab=1))
    rows = text_of(b).split("\n")
    assert rows[3].startswith("  ── sessions ─") and rows[3].rstrip().endswith(", newest first ──") and len(rows[3].rstrip()) == 178
    assert rows[3].rstrip().endswith(f" {vm_fixture.sessions_matched:,} · by device, newest first ──")
    head = rows[5]
    assert [head.index(w) for w in ("harness", "title", "project", "account")] == [7, 18, 62, 78]   # R7: the account, not the device
    assert head.index("started") + 6 == 102 and head.index("tokens") + 5 == 175 and "device" not in head
    assert all(b.get(x, 5).fg == C["fg2"] for x in range(180) if b.get(x, 5).ch != " ")
    assert rows[4].strip() == rows[6].strip() == ""
    own = [s for s in vm_fixture.sessions if not s["device"]]
    assert vm_fixture.sessions[:len(own)] == own                         # this machine's sessions come first
    line = rows[7]                                                       # its line stands over them
    assert line.startswith("  ── █ macbook · this machine ─") and len(line.rstrip()) == 178
    assert line.rstrip().endswith(f"─ {len(own)} sessions · 3 live · {fmt_tokens(sum(s['tokens'] for s in own))} ──")
    assert (b.get(5, 7).fg, b.get(7, 7).fg, b.get(7, 7).bold) == (C["fg1"], C["fg0"], True)
    s = vm_fixture.sessions[0]
    first = rows[8]
    assert first[2] == "▌" and first[5] == "█" and first[7:].startswith(s["harness"]) and first[18:].startswith(s["title"])
    assert first[62:].startswith(s["project"].rsplit("/", 1)[-1][:11]) and first.rstrip().endswith(fmt_tokens(s["tokens"]))
    assert first[78:93].rstrip() == account_book(vm_fixture)[s["account"]]["name"] and len(first.rstrip()) == 176
    assert sum(1 for y in range(52) if rows[y][5] == "█") == 39 and rows[45][5] == "█"   # rows 7-45; 46-50 stay water
    assert all(not b.claimed(x, y) for y in range(46, 51) for x in range(180))
    assert all(b.claimed(x, y) for y in range(5, 46) for x in range(1, 179))
    assert b.hit_at(40, 8) == "row:0" and b.hit_at(170, 10) == "row:2" and b.hit_at(40, 47) is None
    assert b.hit_at(40, 7) == "device:"                                  # a click on a device's line filters to it


def test_selected_row_and_the_colours_of_a_row(vm_fixture):
    st = UiState(tab=1, sel=4)
    b = screen(vm_fixture, st)
    assert all(b.get(x, 12).bg == C["bg1"] for x in range(2, 178)) and b.get(1, 12).bg == b.get(178, 12).bg == C["bg0"]
    assert b.get(2, 12) == ("▌", C["accent"], C["bg1"], False)
    assert (b.get(18, 12).fg, b.get(18, 12).bold) == (C["fg0"], True) and (b.get(18, 11).fg, b.get(18, 11).bold) == (C["fg1"], False)
    assert (b.get(175, 12).fg, b.get(175, 12).bold) == (C["fg0"], True) and b.get(175, 11).fg == C["fg1"]
    assert b.get(7, 12).fg == C["fg1"] and b.get(62, 12).fg == b.get(78, 12).fg == C["fg2"]
    live = {s["uid"] for s in vm_fixture.live}
    hues = set(HARNESS.values())
    for y in range(3, 51):                               # harness colour: the swatch and the bar, and nothing else
        s = vm_fixture.sessions[y - 8] if 8 <= y <= 45 else None
        for x in range(180):
            cell = b.get(x, y)
            if s is None:
                assert cell.fg not in hues, (x, y)       # the device's line is in the device's grey
            elif x == 5:
                assert cell.fg == HARNESS[s["harness"]]
            elif 108 <= x < 164 and cell.ch != " ":      # R7: the bar is the harness's, full for the live and the selected one
                full = s["uid"] in live or y == 12
                assert cell.fg == (HARNESS[s["harness"]] if full else mix(HARNESS[s["harness"]], C["bg0"], 0.5)), (x, y)
            else:
                assert cell.fg not in hues, (x, y)
            assert (cell.fg == C["accent"]) == ((x, y) == (2, 12))


def test_live_sessions_say_live_and_the_rest_how_long_ago(vm_fixture):
    b = screen(vm_fixture, UiState(tab=1))
    live = {s["uid"] for s in vm_fixture.live}
    assert len(live) == 3
    for i, s in enumerate(vm_fixture.sessions[:38]):
        started = b.row_text(8 + i)[90:103].strip()
        if s["uid"] in live:
            assert started == "live" and (b.get(102, 8 + i).fg, b.get(102, 8 + i).bold) == (C["fg0"], True)
        else:
            assert started.endswith(" ago") or started == "now"
            assert b.get(102, 8 + i).fg == C["fg2"] and not b.get(102, 8 + i).bold


def test_the_bar_is_the_sessions_tokens_against_the_largest_listed(vm_fixture):
    vm_fixture.sessions[0]["tokens"] = 10 * max(s["tokens"] for s in vm_fixture.sessions)
    vm_fixture.sessions[1]["tokens"] = vm_fixture.sessions[0]["tokens"] // 2
    vm_fixture.sessions[2]["tokens"] = 0
    b = screen(vm_fixture, UiState(tab=1, sel=5))
    assert b.row_text(8)[108:164] == "━" * 56 and b.row_text(8)[107] == b.row_text(8)[164] == " "
    assert b.row_text(9)[108:164] == "━" * 28 + " " * 28 and b.row_text(10)[108:164] == " " * 56
    assert vm_fixture.sessions[0]["uid"] in {s["uid"] for s in vm_fixture.live}
    assert {b.get(x, 8).fg for x in range(108, 164)} == {HARNESS[vm_fixture.sessions[0]["harness"]]}


def test_selection_scrolls_and_stays_in_view(vm_fixture):
    n = len(vm_fixture.sessions)
    lines = session_rows(vm_fixture.sessions)                            # the devices' lines scroll with their sessions
    names = {d["id"]: d["name"] for d in vm_fixture.devices}
    assert len(lines) == n + 3 + 2 and [line[0] for line in lines].count("head") == 3
    for sel in (0, 18, 19, 100, 225, 226, 240, n - 1, n + 50):
        i = min(sel, n - 1)
        at = lines.index(("row", i))
        top = max(0, min(at - 19, len(lines) - 39))
        b = screen(vm_fixture, UiState(tab=1, sel=sel))
        marks = [y for y in range(52) if b.get(2, y).ch == "▌"]
        assert marks == [7 + at - top] and b.hit_at(10, marks[0]) == f"row:{i}", sel
        over = lines[top]                                                # the first line: the device of what is under it
        if over[0] == "gap":
            assert b.row_text(7).strip() == "" and b.hit_at(10, 7) is None
        else:
            device = over[1] if over[0] == "head" else vm_fixture.sessions[over[1]]["device"]
            assert b.row_text(7).startswith(f"  ── █ {names[device]} ") and b.hit_at(10, 7) == f"device:{device}", sel
        for k in range(1, 39):                                           # and under it the lines as they are
            line = lines[top + k]
            want = None if line[0] == "gap" else f"row:{line[1]}" if line[0] == "row" else f"device:{line[1]}"
            assert b.hit_at(10, 7 + k) == want, (sel, k)


def test_the_selection_is_never_on_a_devices_line(vm_fixture):
    n = len(vm_fixture.sessions)
    assert len(tab_rows(vm_fixture, 1)) == n                             # the arrows count sessions: heads are no rows
    ctx = {"rows": n}
    st = UiState(tab=1, sel=0)
    seen = []
    for _ in range(n + 2):                                               # down through every device, and past the end
        b = screen(vm_fixture, st)
        marks = [y for y in range(52) if b.get(2, y).ch == "▌"]
        assert len(marks) == 1 and b.hit_at(10, marks[0]) == f"row:{st.sel}"
        assert "█ " + vm_fixture.sessions[st.sel]["harness"] in b.row_text(marks[0])    # a session's row, not a rule
        assert all(b.get(x, marks[0]).ch != "─" for x in range(180))
        seen.append(st.sel)
        st, _ = apply_key(st, "down", ctx)
    assert seen[:n] == list(range(n)) and seen[n:] == [n - 1, n - 1]
    devices = [vm_fixture.sessions[i]["device"] for i in seen[:n]]       # through all three devices, in their order
    assert [d for i, d in enumerate(devices) if i == 0 or d != devices[i - 1]] == [d["id"] for d in vm_fixture.devices]


def test_search_and_chips_narrow_the_list_and_the_rule_says_so(vm_fixture):
    total = vm_fixture.sessions_total
    st = UiState(range="30d", tab=1, search="websocket")
    vm = vm_with(st)
    rows = text_of(screen(vm, st)).split("\n")
    assert rows[3].rstrip().endswith(f" {len(vm.sessions)} of {total:,} · by device, newest first ──")
    b = screen(vm, st)
    listed = [y for y in range(7, 46) if (b.hit_at(10, y) or "").startswith("row:")]
    assert "search: websocket ×" in rows[1] and len(listed) == len(vm.sessions) and all("websocket" in rows[y] for y in listed)
    for text, field in (("feat/fix", "branch"), ("sqlite-utils", "project"), ("gpt-5.5", "model")):
        found = vm_with(UiState(range="30d", tab=1, search=text)).sessions
        assert found and all(text in s[field] for s in found)
    sid = vm_fixture.sessions[4]["sid"]
    assert [s["sid"] for s in vm_with(UiState(range="30d", tab=1, search=sid)).sessions] == [sid]
    key = next(s["project"] for s in vm_fixture.sessions if not s["device"])
    st = UiState(range="30d", tab=1, chips=(("project", key),))
    vm = vm_with(st)
    assert 0 < len(vm.sessions) < total and all(s["project"].rsplit("/", 1)[-1] == key.rsplit("/", 1)[-1] for s in vm.sessions)
    assert f" {len(vm.sessions)} of {total:,} · by device, newest first ──" in screen(vm, st).row_text(3)

    st = UiState(range="30d", tab=1, search="zzz-no-match")
    b = screen(vm_with(st), st)
    text = text_of(b)
    assert f"0 of {total:,} · by device, newest first" in text and "no sessions match the filters" in text
    y = next(i for i, row in enumerate(text.split("\n")) if "no sessions match" in row)
    x = text.split("\n")[y].index("no sessions")
    assert y == 20 and x == 90 - 14 and b.get(x, y).fg == C["fg1"]


def test_more_sessions_than_are_listed(vm_fixture):
    vm_fixture.sessions_matched = vm_fixture.sessions_total = 12345
    assert sessions_note(vm_fixture, UiState(range="30d", tab=1)) == f"12,345 · by device, newest {len(vm_fixture.sessions)}"
    vm_fixture.sessions_matched = None
    assert sessions_note(vm_fixture, UiState(range="30d", tab=1)) == f"{len(vm_fixture.sessions)} · by device, newest first"   # a view model with no counts
    vm_fixture.devices = vm_fixture.devices[:1]                          # one device: nothing to group by
    assert sessions_note(vm_fixture, UiState(range="30d", tab=1)) == f"{len(vm_fixture.sessions)} · newest first"


LONG = "Wwwwwwwwww 汉字汉字 " * 30


def test_long_names_end_at_their_column(vm_fixture):
    live = {s["uid"] for s in vm_fixture.live}
    for s in vm_fixture.sessions[:60]:
        s.update(title=LONG, project="~/code/" + "p" * 300, harness="harness-" + "h" * 90, branch="b" * 300,
                 model="m" * 300, sid="s" * 300)
    vm_fixture.devices[0]["name"] = "d" * 300
    for a in vm_fixture.accounts:
        a["label"] = "a" * 300
    for cols, rows in ((180, 52), (140, 45), (120, 40), (100, 30), (80, 24), (64, 18), (40, 12)):
        b = screen(vm_fixture, UiState(tab=1, sel=1), cols, rows)
        c = session_columns(2, cols - 4)
        head = b.row_text(7)                                             # the device's line: its name is cut, the line is whole
        assert head.startswith("  ── █ ddd") and "…" in head and head.rstrip().endswith("──") and len(head) == cols
        for i, s in enumerate(vm_fixture.sessions[:body_rows(rows - 4) - 5]):
            row = b.row_text(8 + i)
            assert len(row) == cols - sum(1 for ch in row if ch in "汉字")          # a wide character is two cells
            assert "…" in row and row.rstrip().endswith(fmt_tokens(s["tokens"]))
            for name, width in (("title", "tw"), ("project", "pw"), ("account", "aw")):
                if c[width]:                                             # the cell before a column and after it are empty
                    assert b.get(c[name] - 1, 8 + i).ch == " " and b.get(c[name] + c[width], 8 + i).ch in (" ", ""), (cols, name)
            if c["started"] and s["uid"] not in live:
                assert b.get(c["started"], 8 + i).ch == "o"              # ... ago
        assert b.row_text(rows - 1).lstrip()[0] in "1↑?"                 # the key bar is whole


def test_columns_fit_and_keep_their_order_at_every_width():
    assert session_columns(2, 176) == {"swatch": 5, "harness": 7, "title": 18, "tw": 40, "project": 62, "pw": 12,
                                       "account": 78, "aw": 15, "started": 102, "bar": 108, "bw": 56, "tokens": 175}
    assert session_columns(2, 128, beside=True) == {"swatch": 5, "harness": 7, "title": 18, "tw": 30, "project": 51,
                                                    "pw": 12, "account": 65, "aw": 13, "started": 87, "bar": 91, "bw": 22,
                                                    "tokens": 124}
    shown = []
    for w in range(20, 260):
        for beside in (False, True):
            c = session_columns(3, w, beside)
            at = c["title"] + c["tw"]
            assert c["swatch"] == 6 and c["tw"] >= 0 and c["tokens"] <= 3 + w - 3
            for name, width in (("project", "pw"), ("account", "aw")):
                if c[width]:
                    assert c[name] > at
                    at = c[name] + c[width]
            if c["started"]:
                assert c["started"] - 8 >= at
                at = c["started"]
            if c["bw"]:
                assert c["bar"] > at and c["bw"] >= 8
                at = c["bar"] + c["bw"]
            assert at <= c["tokens"] - 7 or c["tw"] == 0, (w, beside, c)
        shown.append(tuple(bool(session_columns(3, w)[k]) for k in ("harness", "started", "pw", "aw", "bw")))
    assert shown == sorted(shown)                                        # a wider table never loses a column
    assert shown[0] == (False,) * 5 and shown[-1] == (True,) * 5


# ── a session's details ──

def detail_state(vm, pick):
    s = next(s for s in vm.sessions if pick(s))
    st = UiState(range="30d", tab=1, sel=vm.sessions.index(s), detail=s["uid"])
    return vm_with(st), st


def test_details_stand_beside_a_narrower_table(vm_fixture):
    live = {s["uid"] for s in vm_fixture.live}
    vm, st = detail_state(vm_fixture, lambda s: not s["device"] and s["uid"] not in live and s["branch"] and s["cost"])
    s = vm.detail
    b = screen(vm, st)
    rows = text_of(b).split("\n")
    assert rows[3].startswith("  ── sessions ─") and len(rows[3][:131].rstrip()) == 130 and ", newest first ──" in rows[3]
    head = rows[5]
    assert [head.index(w) for w in ("harness", "title", "project", "account")] == [7, 18, 51, 65]
    assert head.index("started") + 6 == 87 and head.index("tokens") + 5 == 124
    assert all(rows[y][132] == "│" and b.get(132, y).fg == C["rule"] for y in range(3, 50)) and rows[50][132] == " "
    assert all(b.get(x, 8 + st.sel).bg == C["bg1"] for x in range(2, 130)) and b.get(130, 8 + st.sel).bg == C["bg0"]
    side = [row[134:178] for row in rows]
    assert side[3].rstrip() == s["title"] and b.get(134, 3) == (s["title"][0], C["fg0"], C["bg0"], True)
    assert side[6].rstrip() == "macbook · this machine"                  # R7: the device first, then the account
    assert (b.get(134, 6).fg, b.get(134, 6).bold, b.get(144, 6).fg) == (C["fg0"], True, C["fg2"])
    words = f"█ {s['account_label']} · {s['harness']} · {s['project'].rsplit('/', 1)[-1]} · {s['branch']}"
    assert side[7].rstrip() == (words if len(words) <= 44 else words[:43] + "…")
    assert b.get(134, 7).fg == HARNESS[s["harness"]] and b.get(136, 7).fg == C["fg1"]
    assert side[8].startswith("started ") and " ago · ran " in side[8] and side[8].rstrip().endswith(" · done")
    est = "est. " if s["cost_source"] == "estimated" else ""
    assert side[10].startswith("── tokens ─") and side[10].rstrip().endswith(f" {est}{fmt_cost(s['cost'])} ──")
    assert side[12].rstrip() == f"{fmt_tokens(s['tokens'])} tokens" and (b.get(134, 12).fg, b.get(134, 12).bold) == (C["fg0"], True)
    assert side[14].startswith("── activity ─") and any(0x2800 < ord(ch) <= 0x28FF for y in range(16, 20) for ch in side[y])
    assert {b.get(x, y).fg for y in range(16, 20) for x in range(134, 178) if b.get(x, y).ch != " "} == {HARNESS[s["harness"]]}
    assert side[20].startswith("start") and side[20].rstrip().endswith("end")
    assert side[22].startswith("── models ─")
    top = s["models"][0]
    assert side[24].split() == [top["model"].removeprefix("claude-"), fmt_tokens(top["tokens"]), fmt_cost(top["cost"])]
    assert side[24].rstrip().endswith(fmt_cost(top["cost"])) and len(side[24].rstrip()) == 44
    assert side[31].startswith("── resume ─") and side[33] == f" $ {s['resume']}".ljust(44)
    assert all(b.get(x, 33) == (side[33][x - 134], C["fg1"], C["bg1"], False) for x in range(134, 178))
    assert side[35].rstrip() == "y copy    esc close"
    assert (b.get(134, 35).fg, b.get(134, 35).bold, b.get(136, 35).fg) == (C["fg0"], True, C["fg2"])
    assert all(b.claimed(x, y) for y in range(3, 50) for x in range(132, 179)) and not b.claimed(150, 50)
    assert "~/" not in "\n".join(side) and "Please look at" not in text_of(b)     # no path and no first prompt for any session


def test_details_of_a_live_session(vm_fixture):
    vm, st = detail_state(vm_fixture, lambda s: s["uid"] == vm_fixture.live[0]["uid"])
    b = screen(vm, st)
    side = [row[134:178] for row in text_of(b).split("\n")]
    assert side[8].rstrip().endswith(" · live") and side[20].rstrip().endswith("now")
    x = 134 + side[8].index("live")
    assert (b.get(x, 8).fg, b.get(x, 8).bold) == (C["fg0"], True)


def test_details_wrap_a_long_title_and_cut_what_is_too_long(vm_fixture):
    vm, st = detail_state(vm_fixture, lambda s: not s["device"])
    d = vm.detail
    d.update(title="Investigate why the websocket reconnect loop never backs off after the gateway restarts at night",
             project="~/code/" + "p" * 80, branch="b" * 80, account_label="a" * 80, resume="claude --resume " + "r" * 80,
             device_name="d" * 80)
    d["models"] = [{"model": f"claude-model-{i}-" + "m" * 60, "tokens": 10 ** (9 - i), "cost": 12345.678} for i in range(9)]
    b = screen(vm, st)
    side = [row[134:178] for row in text_of(b).split("\n")]
    assert side[3] == "Investigate why the websocket reconnect loop" and side[4] == "never backs off after the gateway restarts …"
    assert side[5].strip() == ""
    assert all(row[178:] == "  " and row[133] == " " for row in text_of(b).split("\n")[3:50])
    assert side[6].endswith("…") and side[7].endswith("…") and side[33].endswith("… ") and len(side[33]) == 44
    assert [side[y].split()[0][:8] for y in range(24, 29)] == [f"model-{i}-" for i in range(5)] and side[29].rstrip() == "and 4 more"
    assert all("…" in side[y] and side[y].rstrip().endswith("$12,346") for y in range(24, 29))
    for word in ("x" * 200, "x" * 200 + " and more", ""):               # a word longer than the column is cut too
        d["title"] = word
        b = Buffer(60, 40)
        draw_session_detail(b, (2, 0, 44, 40), d, now=vm.now)
        assert b.row_text(0)[2:46].rstrip() in ("x" * 43 + "…", d["sid"]) and b.row_text(0)[46:].strip() == ""
        assert b.row_text(1)[2:].strip() == ("and more" if word.endswith("more") else "") and b.row_text(2)[2:].strip() == ""


def test_details_alone_where_the_table_has_no_room(vm_fixture):
    live = {s["uid"] for s in vm_fixture.live}
    vm, st = detail_state(vm_fixture, lambda s: not s["device"] and s["uid"] not in live)
    s = vm.detail
    wide = text_of(screen(vm, st, 100, 30)).split("\n")                  # 100 columns: a table of 48 beside the details
    assert wide[3].startswith("  ── sessions ─") and wide[3][52] == "│" and wide[3][54:].startswith(s["title"][:20])
    assert "harness" in wide[5] and "tokens" in wide[5] and "project" not in wide[5]
    for cols, rows in ((99, 30), (80, 24), (64, 40)):
        b = screen(vm, st, cols, rows)
        text = text_of(b)
        body = "\n".join(text.split("\n")[2:])                           # under the bars: the filter bar has a divider of its own
        assert "── sessions" not in text and "│" not in body and text.split("\n")[3][2:].startswith(s["title"][:30])
        assert f"$ {s['resume']}" in text and "esc close" in text
        assert max(len(row.rstrip()) for row in text.split("\n")[3:rows - 1]) <= 2 + 60


def test_details_give_up_the_chart_first_and_the_resume_command_last(vm_fixture):
    vm, _ = detail_state(vm_fixture, lambda s: not s["device"] and s["harness"] == "claude" and s["uid"] not in {x["uid"] for x in vm_fixture.live})
    s = vm.detail
    for h in range(1, 50):
        b = Buffer(50, 50)
        draw_session_detail(b, (3, 0, 44, h), s, now=vm.now)
        text = text_of(b)
        assert all(b.row_text(y).strip() == "" for y in range(h, 50)), h              # nothing under its rows
        assert ("── resume" in text and "$ claude --resume" in text) == (h >= 10), h
        assert ("y copy    esc close" in text) == (h >= 12), h
        assert ("── tokens" in text) == (h >= 16), h
        assert ("── models" in text) == (h >= 20), h
        assert ("── activity" in text) == (h >= 33 - (6 - min(6, len(s["models"])) if h < 33 else 0)), h
    b = Buffer(20, 10)
    draw_session_detail(b, (2, 0, 8, 10), s)                              # too narrow: nothing
    assert text_of(b).strip() == ""


def test_details_with_no_usage_and_no_resume_command(vm_fixture):
    s = {"uid": "codex:x", "sid": "x", "harness": "codex", "title": "Empty", "device": "", "device_name": "box",
         "models": [], "timeline": [], "tokens": 0, "cost": 0, "started": None, "updated": None, "resume": None}
    b = Buffer(48, 40)
    draw_session_detail(b, (2, 0, 44, 40), s, now=1000.0, divider=False)
    text = text_of(b)
    assert "│" not in text and "no resume command" in text and "y copy" not in text and "esc close" in text
    assert text.count("no usage yet") == 2 and "0 tokens" in text and "started – · ran 0m · done" in text
    assert "── tokens ────" in text and "$" not in text


# ── accounts ──

# The mockup's six accounts as the demo has them: label -> (harness, plan, its quota rows).
MOCKUP_ACCOUNTS = {
    "alex@ (personal)": ("claude", "Max", [("5-hour", 18), ("weekly", 59)]),
    "work@acme": ("claude", "Team", [("5-hour", 82), ("weekly", 88)]),
    "opencode zen": ("opencode", "API", "none · billed per token"),
    "muse dev": ("muse", "Pro", "none reported"),
    "codex plus": ("codex", "Plus", [("5-hour", 75)]),
    "gemini free": ("gemini", "Free", [("daily", 22)]),
}


CARDS = (3, 62, 121)        # where the three devices' cards start at 180 columns, each 56 wide


def test_accounts_are_a_card_per_device_and_a_table(vm_fixture):
    """mockups/v4/r7-motion, drawAccountsTab: three cards from row 3, the table of every account from row 35."""
    b = screen(vm_fixture, UiState(range="30d", tab=3))
    rows = text_of(b).split("\n")
    assert {a["label"]: (a["harness"], a["plan"]) for a in vm_fixture.accounts} == {k: v[:2] for k, v in MOCKUP_ACCOUNTS.items()}
    assert accounts_plan(180, 48, 3, 6) == {"margin": 3, "gap": 3, "cols": 3, "cw": 56, "card": 31, "k": 4, "pitch": 3,
                                            "chart": True, "side": None, "table": (32, 6), "note": None, "avail": 43}
    book = account_book(vm_fixture)
    whole = sum(d["totals"]["all"] for d in vm_fixture.devices)
    since = date.fromtimestamp(vm_fixture.now - 30 * 86400)
    assert [d["is_self"] for d in vm_fixture.devices] == [True, False, False]         # this machine first
    for x, d in zip(CARDS, vm_fixture.devices):
        cell = [row[x:x + 56] for row in rows]
        machine = "this machine · " if d["is_self"] else ""
        assert cell[3].startswith(f"── {d['name']} ─") and cell[3].endswith(f"─ {machine}{d['os']} ──")
        assert rows[3][x - 1] == " " and rows[3][x + 56] == " "
        assert (b.get(x + 3, 3).fg, b.get(x + 3, 3).bold) == (C["fg0"], True) and b.hit_at(x + 20, 3) == f"device:{d['id']}"
        own = d["accounts"]
        in_range = sum(a["tokens"] for a in own)
        assert own == sorted(own, key=lambda a: -a["tokens"]) and in_range == d["totals"]["range"]
        # the ring of its accounts, and the device's figures beside it
        ring = {b.get(i, j).fg for j in range(5, 12) for i in range(x + 1, x + 15) if b.get(i, j).ch != " "}
        assert {book[a["key"]]["color"] for a in own[:3]} <= ring and f" {round(own[0]['tokens'] / in_range * 100)}% " in cell[8][2:14]
        est = d["estimates"]                                             # a ≈ stands before the figures' five cells, or in them
        assert (est["all"] > 0, est["range"] > 0, est["today"] > 0) == (d["is_self"], d["is_self"], False)
        assert cell[5][18:] .rstrip() == f"{fmt_approx(d['totals']['all'], est['all']):>6} tokens, all time"
        assert cell[6][19:].rstrip() == f"{round(d['totals']['all'] / whole * 100):>4}% of all linked devices"
        assert cell[8][18:].rstrip() == f"{fmt_approx(in_range, est['range']):>6} in the last 30 days"
        assert cell[9][19:].rstrip() == f"{fmt_tokens(d['totals']['today']):>5} today"
        assert (b.get(x + 23, 5).fg, b.get(x + 23, 5).bold, b.get(x + 25, 5).fg) == (C["fg0"], True, C["fg2"])
        assert cell[11][19:].rstrip() == ("3 running · this machine" if d["is_self"] else f"nothing running · {d['state_text']}")
        # its accounts in the range, the biggest first, each with its quota windows under it
        assert len(own) > 4                                              # how many it used in the range follows the clock
        assert cell[13].startswith(f"accounts on {d['name']} · 4 of {len(own)} ") and cell[13].endswith("last 30 days")
        for j, a in enumerate(own[:4]):
            y, entry = 15 + 3 * j, book[a["key"]]
            assert b.get(x, y).fg == b.get(x + 1, y).fg == entry["color"] and cell[y][:2] == "██"
            assert cell[y][3:13].rstrip() in (entry["name"], entry["name"][:8] + "…") and cell[y][13:28].rstrip() == entry["sub"]
            assert cell[y][43:50].strip() == fmt_approx(a["tokens"], a["estimated"]) and cell[y][50:].strip() == f"{round(a['tokens'] / in_range * 100)}%"
            bar = [b.get(i, y) for i in range(x + 29, x + 43)]
            lit = sum(c.fg == entry["color"] for c in bar)               # its bar against the device's biggest: full for that one
            assert {c.fg for c in bar} <= {entry["color"], C["bg2"]} and (j or lit == 14)
            assert abs(lit - a["tokens"] / own[0]["tokens"] * 14) <= 1
            quotas = MOCKUP_ACCOUNTS[entry["label"]][2]
            if isinstance(quotas, str):
                assert cell[y + 1].strip() == {"none · billed per token": "no quota · billed per token",
                                               "none reported": "no quota window reported"}[quotas]
            else:
                short = {"5-hour": "5h", "weekly": "wk", "daily": "day"}
                assert cell[y + 1].split()[::3] == [short[w] for w, _ in quotas]
                assert [int(w.rstrip("%")) for w in cell[y + 1].split()[2::3]] == [used for _, used in quotas]
            assert cell[y + 2].strip() == "" and b.hit_at(x + 30, y) == b.hit_at(x + 30, y + 1) == f"row:{vm_fixture.accounts.index(next(v for v in vm_fixture.accounts if v['key'] == a['key']))}"
        # its days, stacked by account
        assert cell[28].split() == ["tokens", "per", "day", "by", "account"] and cell[28].endswith("by account")
        chart = [b.get(i, j) for j in range(29, 33) for i in range(x, x + 56)]
        assert {c.fg for c in chart if c.ch != " "} <= {book[a["key"]]["color"] for a in own} and sum(c.ch != " " for c in chart) >= 56
        assert sum(b.get(i, 32).ch != " " for i in range(x, x + 56)) >= 28          # most days have tokens
        assert cell[33] == f"{since:%b} {since.day:02d}".ljust(51) + "today"
        assert {b.get(i, 33).fg for i in range(x + 51, x + 56)} == {C["accent"]} and b.get(x, 33).fg == C["fg2"]
        assert all(b.claimed(i, j) for j in range(3, 34) for i in range(x, x + 56))
    assert all(not b.claimed(i, j) for j in range(3, 35) for i in (1, 60, 119, 178))  # water between the cards
    assert all(row.strip() == "" for row in rows[46:51])                              # three fit: no line about the others

    # every account, across its devices
    assert rows[35].startswith("  ── every account, across its devices ─")
    assert rows[35].rstrip().endswith("a quota counts every device on the account, linked or not ──") and len(rows[35].rstrip()) == 178
    assert "▄ from macbook   ▄ from elsewhere" in rows[35]
    head = rows[37]
    assert [head.index(w) for w in ("account", "by device", "all linked", "5-hour", "weekly")] == [3, 33, 122, 137, 158]
    assert [head.index(f"█ {n}") + len(n) + 1 for n in ("macbook", "win-desk", "win-lapt…")] == [92, 104, 116]
    by, est = {}, {}
    for m in vm_fixture.matrix:
        by[(m.account, m.device_id)] = m.tokens
        est[(m.account, m.device_id)] = m.estimated
    assert [k for k, v in est.items() if v] == [("claude:alex", "")]                 # the demo's imported day in the range
    for i, a in enumerate(vm_fixture.accounts):
        y, entry, row = 38 + i, book[a["key"]], rows[38 + i]
        assert row[3:5] == "██" and b.get(3, y).fg == entry["color"] and row[6:16].rstrip() in (entry["name"], entry["name"][:8] + "…")
        assert row[16:33].rstrip() == entry["sub"] and b.get(16, y).fg == C["fg2"]
        cells = [by.get((a["key"], d["id"]), 0) for d in vm_fixture.devices]
        marks = [est.get((a["key"], d["id"]), 0) for d in vm_fixture.devices]
        assert [row[81:93].strip(), row[93:105].strip(), row[105:117].strip()] == [
            fmt_approx(v, e) if v else "–" for v, e in zip(cells, marks)]
        assert row[117:132].strip() == fmt_approx(sum(cells), sum(marks)) and (b.get(131, y).fg, b.get(131, y).bold) == (C["fg0"], True)
        stack = [b.get(x, y).fg for x in range(33, 77) if b.get(x, y).ch != " "]     # one bar, a part per device
        assert stack and set(stack) <= {C["fg1"], mix(C["fg1"], C["bg0"], 0.42), mix(C["fg1"], C["bg0"], 0.68)}
        assert stack == sorted(stack, key=[C["fg1"], mix(C["fg1"], C["bg0"], 0.42), mix(C["fg1"], C["bg0"], 0.68)].index)
        quotas = MOCKUP_ACCOUNTS[a["label"]][2]
        if isinstance(quotas, str):
            assert row[137:].strip() == {"none · billed per token": "billed per token", "none reported": "none reported"}[quotas]
        else:
            for window, used in quotas:
                x = 158 if window == "weekly" else 137
                assert row[x:x + 4].strip() == f"{used}%" and {b.get(j, y).ch for j in range(x + 5, x + 16)} <= set("▄▖▗")
                assert row[x + 17:x + 20].strip() == ("day" if window == "daily" else "")     # a window its column is not named for
        assert b.hit_at(90, y) == f"row:{i}"
    assert rows[38][2] == "▌" and all(b.get(x, 38).bg == C["bg1"] for x in range(2, 178))      # the first account is selected
    assert all(b.claimed(x, y) for y in range(36, 44) for x in range(2, 178)) and rows[44].strip() == ""


def test_selected_account_is_marked_in_the_table_and_on_the_cards(vm_fixture):
    st = UiState(tab=3, sel=1)
    b = screen(vm_fixture, st)
    name = account_book(vm_fixture)[vm_fixture.accounts[1]["key"]]["name"]
    name = name if len(name) <= 9 else name[:8] + "…"                                # as a card and the table show it
    assert [y for y in range(52) if b.get(2, y).ch == "▌"] == [39] and b.get(2, 39) == ("▌", C["accent"], C["bg1"], False)
    assert all(b.get(x, 39).bg == C["bg1"] for x in range(2, 178)) and b.get(1, 39).bg == b.get(178, 39).bg == C["bg0"]
    accent = {(x, y) for y in range(3, 46) for x in range(180) if b.get(x, y).fg == C["accent"] and b.get(x, y).ch not in " ▌"}
    named = {(x + i, y) for y in range(3, 46) for x in (m.start() for m in re.finditer(re.escape(name), b.row_text(y)))
             for i in range(len(name)) if y not in (35, 37)}
    days = {(x + 51 + i, 33) for x in CARDS for i in range(5)}                       # ``today`` under each card's days
    assert named and accent == named | days                                           # its name on every card it is on, and its row
    key = vm_fixture.accounts[1]["key"]                                               # which cards list it follows the clock
    cards = sum(key in [a["key"] for a in d["accounts"][:4]] for d in vm_fixture.devices)
    assert len(named) == len(name) * (cards + 1) and {y for _, y in named} >= {39}
    hues = set(HARNESS.values())
    book = account_book(vm_fixture)
    inks = {c["color"] for c in book.values()}
    for y in range(3, 46):                               # a harness colour is only ever an account's: swatch, bar, ring, days
        for x in range(180):
            cell = b.get(x, y)
            if cell.fg in hues:
                assert cell.fg in inks and cell.ch != " "
    assert tab_rows(vm_fixture, 3) == [("account", a["key"], a["label"]) for a in vm_fixture.accounts]
    many = replace(st, sel=10 ** 6)                                                   # past the end: the last one
    assert [y for y in range(52) if screen(vm_fixture, many).get(2, y).ch == "▌"] == [43]


def test_quota_bars_light_this_machines_part(vm_fixture):
    """A quota is the account's. On this machine's card and in the table its lit part is what this machine
    used; another device's card lights that device's (test_tabs_r7)."""
    names = quota_names(vm_fixture.accounts)
    alex = next(a for a in vm_fixture.accounts if a["label"].startswith("alex@"))
    for q in vm_fixture.quotas:
        if q["account"] == names[alex["key"]]:
            q["here_frac"] = 0.5 if q["window"] == "weekly" else 1.0
    windows = account_windows(vm_fixture, alex, names)
    assert [(q["short"], q["long"], round(q["used"]), q["here"]) for q in windows] == [("5h", "5-hour", 18, 1.0),
                                                                                       ("wk", "weekly", 59, 0.5)]
    lit, track = C["fg1"], C["bg2"]                                                  # under 75% a quota is neutral
    dim = mix(lit, track, 0.62)
    assert _quota_tones(59) == (lit, dim) and _quota_tones(75)[0] == C["warn"] and _quota_tones(90)[0] == C["over"]
    b = screen(vm_fixture, UiState(tab=3))
    seen = 0
    for x, d in zip(CARDS[:1], vm_fixture.devices):                                  # on this machine's card
        at = [a["key"] for a in d["accounts"][:4]]
        if alex["key"] not in at:
            continue
        seen += 1
        y = 15 + 3 * at.index(alex["key"])
        assert b.row_text(y)[x:].startswith("██ alex@") and b.row_text(y + 1)[x + 3:].startswith("5h ") and b.row_text(y + 1)[x + 26:].startswith("wk ")
        five = [b.get(x + 7 + i, y + 1).fg for i in range(11)]
        week = [b.get(x + 30 + i, y + 1).fg for i in range(11)]
        assert set(five) == {lit, track} and abs(five.count(lit) - 11 * 0.18) <= 1  # all of it from this machine
        n_lit, n_dim = week.count(lit), week.count(dim)
        assert abs(n_lit + n_dim - 11 * 0.59) <= 1 and abs(n_lit - 11 * 0.59 * 0.5) <= 1 and n_lit >= 2 and n_dim >= 2
        assert week == sorted(week, key=[lit, dim, track].index)                     # lit, then what was used elsewhere, then the track
    assert seen >= 1
    row = 38 + vm_fixture.accounts.index(alex)
    week = [b.get(158 + 5 + i, row).fg for i in range(11)]                           # and in the table, the same bar
    assert week.count(lit) >= 2 and week.count(dim) >= 2 and week == sorted(week, key=[lit, dim, track].index)

    def week_tones(vm):
        return {screen(vm, UiState(tab=3)).get(158 + 5 + i, row).fg for i in range(11)}

    for q in vm_fixture.quotas:                                                      # the share is not known: one tone,
        q["here_frac"] = None                                                        # and not the lit one
    assert week_tones(vm_fixture) == {mix(lit, track, 0.35), track}
    assert "from elsewhere" not in text_of(screen(vm_fixture, UiState(tab=3)))
    assert all(q["here"] is None for q in account_windows(vm_fixture, alex, names))
    vm = vm_with(UiState(tab=3))
    alex = next(a for a in vm.accounts if a["label"].startswith("alex@"))
    assert account_windows(vm, alex, names)[1]["here"] is not None
    assert account_windows(vm, dict(alex, tokens=0, alltime=0), names)[1]["here"] is not None  # the window's split, not the range's
    vm.devices = vm.devices[:1]                                                      # one device: nothing to split with
    assert all(q["here"] is None and q["alone"] for q in account_windows(vm, alex, names))
    assert account_windows(vm, dict(alex, quota=None), names) == []
    assert account_windows(vm, dict(alex, quota={"buckets": [{"name": "5h", "remaining": float("nan")}, "x"]}), names) == []


def test_a_renamed_account_keeps_its_address_in_sight(vm_fixture):
    vm_fixture.accounts[0].update(label="Work", email="dev@acme.example")
    vm_fixture.accounts[1].update(label="L" * 200, email="someone@example.com")
    b = screen(vm_fixture, UiState(tab=3, sel=1))
    assert b.row_text(38)[3:33] == "██ Work      dev@acme.example " and b.get(16, 38).fg == C["fg2"]      # where its plan would be
    assert b.row_text(39)[3:33] == "██ " + "L" * 8 + "… someone@example… " and b.get(6, 39).fg == C["accent"]
    assert account_book(vm_fixture)[vm_fixture.accounts[2]["key"]]["address"] == ""            # not renamed: its harness and plan
    vm_fixture.accounts[0].update(label="dev@acme.example (work)")
    assert account_book(vm_fixture)[vm_fixture.accounts[0]["key"]]["address"] == ""            # the label says it already


def test_accounts_at_other_sizes_and_with_none(vm_fixture):
    assert accounts_plan(140, 36, 3, 6)["cols"] == 3 and accounts_plan(140, 36, 3, 6)["cw"] == 42
    assert accounts_plan(120, 32, 3, 6) | {"side": None} == accounts_plan(120, 32, 3, 6)       # no days beside a card of several
    for cols, rows, cards, chart, table in ((180, 52, 3, True, 6), (140, 40, 3, False, 6), (120, 36, 2, False, 2),
                                            (100, 30, 2, False, 4), (200, 60, 3, True, 6), (80, 24, 1, False, 0),
                                            (64, 18, 1, False, 0)):
        b = screen(vm_fixture, UiState(tab=3), cols, rows)
        text = text_of(b).split("\n")
        g = accounts_plan(cols, rows - 4, 3, 6)
        assert (g["cols"], g["chart"], g["table"][1] if g["table"] else 0) == (cards, chart, table), (cols, rows)
        assert sum(row.count("tokens, all time") for row in text) == cards and ("tokens per day" in "\n".join(text)) == chart
        assert ("── every account" in "\n".join(text)) == bool(table)
        note = ("device 1" if cards == 1 else f"devices 1–{cards}") + " of 3 · v for the others"
        assert [row.strip() for row in text[3:rows - 1] if " of 3 · " in row] == ([note] if cards < 3 else [])
        assert all(len(row) == cols for row in text) and text[rows - 1].lstrip()[0] in "1↑?"
    b = screen(vm_fixture, UiState(tab=3, device="win-laptop"), 120, 36)             # the cards follow the device in scope
    assert b.row_text(3)[3:].startswith("── win-desk ─") and b.row_text(3)[61:].startswith("── win-laptop ─")
    assert (b.get(6, 3).fg, b.get(64, 3).fg) == (C["fg0"], C["accent"]) and "devices 2–3 of 3 · v for the others" in text_of(b)
    for cols, rows in ((30, 9), (24, 6), (10, 4), (180, 5)):
        screen(vm_fixture, UiState(tab=3, sel=3), cols, rows)
    vm_fixture.accounts, vm_fixture.matrix = [], []
    b = screen(vm_fixture, UiState(tab=3, harness="codex"))
    assert b.row_text(20).strip() == "no accounts for this harness" and b.row_text(20).index("no accounts") == 90 - 14
    assert screen(vm_fixture, UiState(tab=3)).row_text(20).strip() == "no accounts yet"


def test_the_dashboards_quotas_read_as_the_mockups(vm_fixture):
    rows = [row[136:178].rstrip() for row in text_of(screen(vm_fixture, UiState())).split("\n")]
    at = next(y for y, row in enumerate(rows) if row.startswith("── quotas ─"))
    monday = reset_words(next(q["resets_at"] for q in vm_fixture.quotas if q["window"] == "weekly"), vm_fixture.now)
    assert rows[at].endswith(" account-wide ──")                                      # r7: a quota is its account's
    assert rows[at + 2] == f"88%  work@acme · weekly{monday:>19}" and monday.startswith("resets ")
    hot = next(q for q in vm_fixture.quotas if q["account"] == "work@acme" and q["window"] == "weekly")
    mine = min(88, int(88 * hot["here_frac"] + 0.5))                                  # the demo's split follows the clock
    rest = f"{88 - mine} elsewhere" if mine < 88 else "none seen elsewhere"
    assert rows[at + 3] == f"▄ ≈{mine} from macbook   ▄ {rest}"                       # an estimate, and no claim to all of it
    assert rows[at + 5] == "on macbook · this machine"
    listed = [(row[:13].rstrip(), row[14:17].rstrip(), row[-4:].strip()) for row in rows[at + 6:at + 12]]
    assert listed == [("█ work@acme", "5h", "82%"), ("", "wk", "88%"), ("█ codex plus", "5h", "75%"),
                      ("█ alex@", "5h", "18%"), ("", "wk", "59%"), ("█ gemini free", "day", "22%")]
    assert rows[at + 12] == "" and "only on other devices" not in "\n".join(rows)    # every account is on this machine


# ── help ──

# As the mockup's helpOverlay groups them (mockups/v4/r7-motion): motion is no filter, it stands with the devices.
HELP_NAVIGATE = {"1 - 6": "switch tab", "tab": "next tab", "↑ ↓": "select a row", "enter": "details, or filter to the row",
                 "y  e": "copy resume / rename account", "click": "tabs, filters, days, devices", "?": "toggle this help",
                 "esc  q": "back a step / quit"}
HELP_FILTER = {"v": "all devices, then each", "h  H": "next / previous harness", "a": "all harnesses",
               "t  T": "next / previous range", "d": "charts: daily / hourly", "m": "next metric", "/": "search sessions",
               "c": "clear filters"}
HELP_DASHBOARD = {"← →": "a week back or forward", "↑ ↓": "a day back or forward", "enter": "that day's sessions"}
HELP_DEVICES_MOTION = {"p": "pull linked devices now", "r": "replay the opening", "R": "scan again",
                       "M": "motion: full / still"}
HELP_KEYS = {**HELP_NAVIGATE, **HELP_FILTER, "← →": "a week back or forward", **HELP_DEVICES_MOTION}


def test_help_is_the_mockups_box_with_every_key(vm_fixture):
    under = screen(vm_fixture, UiState())
    b = screen(vm_fixture, UiState(help=True))
    rows = text_of(b).split("\n")
    assert rows[4][48:132] == "╭─ keys " + "─" * 59 + " q / esc close ─╮" and rows[47][48:132] == "╰" + "─" * 82 + "╯"
    assert all(rows[y][48] == rows[y][131] == "│" for y in range(5, 47))
    inside = [row[49:131] for row in rows]
    assert inside[7].split() == ["mntr", "monitoring"] and (b.get(52, 7).fg, b.get(52, 7).bold) == (C["fg0"], True)
    assert inside[9].strip() == "Tokens, quotas and live sessions for every AI coding agent, on every"
    assert inside[10].strip() == "device, and under each device its accounts."
    assert inside[12].split() == ["navigate", "filter"] and inside[11].strip() == ""
    assert inside[22][3:44].strip() == "dashboard" and inside[22][45:].strip() == "devices and motion"   # R7: its own group
    assert all({b.get(x, y).fg for x in range(49, 131) if b.get(x, y).ch != " "} == {C["fg2"]} for y in (12, 22))
    assert inside[13][3:].startswith("1 - 6      switch tab") and inside[13][45:].startswith("v          all devices, then each")
    assert (b.get(52, 13).fg, b.get(52, 13).bold, b.get(63, 13).fg, b.get(63, 13).bold) == (C["fg0"], True, C["fg1"], False)

    def listed(ys, at):
        return {inside[y][at:at + 11].strip(): inside[y][at + 11:at + 41 if at == 3 else None].strip()
                for y in ys if inside[y][at:at + 11].strip()}

    assert listed(range(13, 21), 3) == HELP_NAVIGATE and listed(range(13, 21), 45) == HELP_FILTER
    assert listed(range(23, 27), 3) == HELP_DASHBOARD and listed(range(23, 27), 45) == HELP_DEVICES_MOTION
    assert list(listed(range(23, 27), 45)) == ["p", "r", "R", "M"] and "M" not in HELP_FILTER   # motion is no filter
    assert inside[21].strip() == inside[26][3:44].strip() == inside[27].strip() == ""
    titles = [(y, inside[y].strip()) for y in range(28, 44) if b.get(52, y).fg == C["fg2"] and inside[y].strip()]
    assert titles == [(28, "devices first"), (33, "colour"), (37, "the water"), (41, "motion")]
    assert inside[29].strip() == "Every total is the sum of its devices, this machine first. A quota is"
    assert inside[30].strip() == "account-wide: all devices on the account count, linked or not. With devices"
    assert inside[31].strip() == "linked, a bar lights its own device's part. Yellow from 75%, red from 90%."   # true with one device too
    assert inside[35].strip() == "harness. Devices are steps of grey. The accent marks what is selected."
    assert inside[39].strip() == "the live tokens per minute."
    assert inside[43].strip() == "device lights up. With motion still, every change is simply there."
    assert {b.get(x, y).fg for y in (29, 34, 38, 42) for x in range(52, 110) if b.get(x, y).ch != " "} == {C["fg1"]}
    assert inside[45].strip() == "All data is made up. Costs are estimates at list prices." and inside[46].strip() == ""
    assert all(b.get(x, y).bg == C["bg1"] for y in range(4, 48) for x in range(48, 132))
    assert max(len(row.rstrip()) for row in inside[5:47]) <= 80         # nothing reaches the border

    for x, y in ((2, 0), (10, 0), (4, 3), (40, 8), (140, 10), (3, 51), (170, 51), (90, 49), (20, 30)):   # one even veil
        was, now = under.get(x, y), b.get(x, y)
        assert (now.ch, now.bold) == (was.ch, was.bold)
        assert (now.fg, now.bg) == (mix(was.fg, C["bg0"], 0.66), mix(was.bg, C["bg0"], 0.66)), (x, y)
    assert b.get(2, 0).fg != under.get(2, 0).fg and b.get(0, 51).bg == mix(C["bg1"], C["bg0"], 0.66)
    # R60: as the mockup's helpOverlay, only the box is help's own. The tab stays under it with its open cells open,
    # so the dimmed water shows through. (This asserted before that the whole screen was claimed.)
    assert all(b.claimed(x, y) for y in range(4, 48) for x in range(48, 132))
    assert all(b.claimed(x, y) == under.claimed(x, y) for y in range(52) for x in range(180)
               if not (4 <= y < 48 and 48 <= x < 132))
    assert b.open_mask() == under.open_mask() and sum(map(sum, b.open_mask())) > 1500
    assert not b.claimed(90, 49) and b.open_mask()[49][90] and b.open_mask()[48][90]    # the tank, right up to the box
    assert {b.hit_at(x, y) for x, y in ((0, 0), (15, 0), (90, 20), (179, 51))} == {"help:close"}
    vm_fixture.demo = False
    assert "Costs are estimates" in text_of(screen(vm_fixture, UiState(help=True))) and "made up" not in text_of(
        screen(vm_fixture, UiState(help=True)))


def test_help_lists_every_key_at_every_size(vm_fixture):
    for cols, rows, top, height in ((180, 52, 4, 44), (180, 45, 11, 22), (120, 40, 9, 22), (100, 30, 4, 22),
                                    (80, 24, 1, 22), (80, 23, 2, 19), (80, 20, 2, 16), (64, 18, 1, 16)):
        for tab in (0, 1, 2):
            b = screen(vm_fixture, UiState(tab=tab, help=True), cols, rows)
            text = text_of(b).split("\n")
            w = min(84, cols - 4)
            x = (cols - w) // 2
            assert text[top][x:x + 8] == "╭─ keys " and text[top + height - 1][x] == "╰", (cols, rows)
            assert text[top][x + w - 1] == "╮" and text[top + height - 1][x + w - 1] == "╯"
            assert all(row[x] == row[x + w - 1] == "│" for row in text[top + 1:top + height - 1])
            inside = "\n".join(row[x + 1:x + w - 1] for row in text[top + 1:top + height - 1])
            for key, does in HELP_KEYS.items():
                short = does if cols >= 80 else does[:12]
                assert any(row.strip().startswith(key) or f" {key} " in row for row in inside.split("\n")), (cols, key)
                assert short in inside, (cols, rows, does)
            assert ("the water" in inside) == (height == 44) and ("mntr" in inside) == (height >= 22)
    for cols, rows in ((40, 12), (27, 9), (20, 5), (3, 2), (1, 1)):     # too small for the box: the veil, and no error
        b = Buffer(cols, rows)
        draw_help(b, vm_fixture)
        assert b.hit_at(0, 0) == "help:close" and b.get(0, 0).bg == C["bg0"]


def test_help_over_the_other_tabs(vm_fixture):
    live = {s["uid"] for s in vm_fixture.live}
    vm, st = detail_state(vm_fixture, lambda s: not s["device"] and s["uid"] not in live)
    b = screen(vm, replace(st, help=True))
    assert b.row_text(3)[2:16] == "── sessions ──" and b.get(5, 3).fg == mix(C["fg1"], C["bg0"], 0.66)
    assert b.row_text(3)[134:].startswith(vm.detail["title"][:10]) and b.row_text(4)[48:56] == "╭─ keys "
    assert b.get(2, 8 + st.sel).bg == mix(C["bg1"], C["bg0"], 0.66)     # the selected row sinks with the rest


# ── the toast ──

def test_toast_is_a_box_at_the_bottom_right(vm_fixture):
    b = screen(vm_fixture, UiState(tab=1), toast="copied: claude --resume demo-00042")
    rows = text_of(b).split("\n")
    assert rows[47][140:178] == "╭" + "─" * 36 + "╮" and rows[49][140:178] == "╰" + "─" * 36 + "╯"
    assert rows[48][140:178] == "│ copied: claude --resume demo-00042 │" and rows[48][178:] == "  "
    assert {b.get(x, 48).fg for x in range(142, 176)} == {C["fg1"]} and b.get(140, 48).fg == C["rule"]
    assert all(b.get(x, y).bg == C["bg1"] and b.claimed(x, y) for y in (47, 48, 49) for x in range(140, 178))
    assert b.get(139, 48).bg == b.get(178, 48).bg == C["bg0"] and rows[46][140:178].strip() == "" and rows[50].strip() == ""
    assert "copied" not in text_of(screen(vm_fixture, UiState(tab=1)))
    over = screen(vm_fixture, UiState(tab=1, help=True), toast="copied: x")                # over help, and not dimmed
    assert over.row_text(48).rstrip().endswith("│ copied: x │") and over.get(170, 48).bg == C["bg1"]
    assert over.get(172, 48).fg == C["fg1"]
    for cols, rows in ((180, 52), (80, 24), (40, 10), (24, 6), (12, 4), (8, 3), (6, 2)):
        b = Buffer(cols, rows)
        draw_toast(b, "copied: " + "claude --resume " * 20)
        text = text_of(b)
        assert all(len(row) == cols for row in text.split("\n"))
        if cols >= 12 and rows >= 3:
            y = max(0, rows - 5)
            assert b.row_text(y + 1).rstrip().endswith("… │") and b.row_text(y + 1).index("│") == 2
    b = Buffer(60, 10)
    draw_toast(b, "")
    assert text_of(b).strip() == ""
    draw_toast(b, "一二三")                                               # wide characters keep the box closed
    assert b.row_text(6).rstrip().endswith("│ 一二三 │") and b.row_text(5).rstrip().endswith("╭────────╮")


def test_braille_cells():
    b = Buffer(4, 2)
    braille_blit(b, 1, 0, 2, 2, lambda dx, dy: "#111111" if (dx, dy) in ((0, 0), (1, 3), (2, 4), (3, 7)) else None)
    assert [b.get(x, y).ch for y in (0, 1) for x in (1, 2)] == ["⢁", " ", " ", "⢁"] and b.get(0, 0).ch == " "
    assert b.get(1, 0).fg == "#111111" and not b.claimed(2, 0) and b.claimed(1, 0)
    braille_blit(b, 0, 0, 1, 1, lambda dx, dy: "#222222" if dy else "#333333")
    assert b.get(0, 0) == ("⣿", "#222222", C["bg0"], False)             # the colour most of its dots have


# ── state: paste, a click on a row, details that follow the selection ──

def test_input_line_insert():
    line = InputLine("/", "ab", 1)
    assert line.insert("XY") == InputLine("/", "aXYb", 3) and line.insert("") is line
    assert line.insert("\n\r\t\x00\x1b\x7f") is line and line.insert("é 汉\n!").text == "aé 汉!b"
    assert len(line.insert("z" * 5000).text) == 2 + PASTE_MOST
    assert line.key("x") == line.insert("x") and line.key("f5") is line


def test_apply_paste():
    assert apply_paste(UiState(tab=1, sel=4), "text") == UiState(tab=1, sel=4)
    assert apply_paste(UiState(help=True), "text") == UiState(help=True)
    st, _ = apply_key(UiState(tab=1, sel=4), "slash", {})
    st = apply_paste(st, "web\nhook ")
    assert st.search == "webhook " == st.input.text and st.sel == 0 and st.input.cursor == 8
    assert apply_paste(st, "\n") is st
    st, _ = apply_key(UiState(tab=3, search="keep"), "e", {"row": ("account", "claude:work"), "label": "old"})
    st = apply_paste(st, " new\r\n")
    assert st.input.text == "old new" and st.search == "keep" and st.rename == "claude:work"
    assert apply_key(st, "enter", {})[1] == ("rename", "claude:work", "old new")


def test_arrows_take_open_details_along():
    ctx = {"rows": 3, "keys": ["a", "b", "c"]}
    st, _ = apply_key(UiState(tab=1, detail="a"), "down", ctx)
    assert (st.sel, st.detail) == (1, "b")
    st, _ = apply_key(st, "j", ctx); st, _ = apply_key(st, "down", ctx)
    assert (st.sel, st.detail) == (2, "c")
    assert apply_key(st, "up", ctx)[0].detail == "b"
    assert apply_key(UiState(tab=1), "down", ctx)[0] == UiState(tab=1, sel=1)          # closed details stay closed
    assert apply_key(UiState(tab=2, detail="a"), "down", ctx)[0].detail == "a"         # the sessions' only
    assert apply_key(UiState(tab=1, detail="a"), "down", {"rows": 3})[0] == UiState(tab=1, sel=1, detail="a")


def test_a_click_on_a_row_selects_it():
    ctx = {"rows": 3, "keys": ["a", "b", "c"]}
    assert apply_action(UiState(tab=1), "row:2", ctx) == (UiState(tab=1, sel=2), None)
    assert apply_action(UiState(tab=1, sel=2), "row:2", ctx) == (UiState(tab=1, sel=2, detail="c"), None)
    assert apply_action(UiState(tab=1, sel=2, detail="c"), "row:2", ctx) == (UiState(tab=1, sel=2), None)
    assert apply_action(UiState(tab=1, sel=2, detail="c"), "row:0", ctx) == (UiState(tab=1, sel=0, detail="a"), None)
    assert apply_action(UiState(tab=2), "row:1", ctx) == (UiState(tab=2, sel=1), None)
    assert apply_action(UiState(tab=2, sel=1), "row:1", ctx) == (UiState(tab=2, sel=1), None)     # no details there
    for bad in ("row:3", "row:-1", "row:x", "row:"):
        assert apply_action(UiState(tab=1), bad, ctx) == (UiState(tab=1), None)
    assert apply_action(UiState(), "row:1", ctx) == (UiState(), None)                  # the dashboard lists no rows
    assert apply_action(UiState(tab=1, help=True), "help:close", ctx) == (UiState(tab=1), None)
    assert apply_action(UiState(tab=1), "help:close", ctx) == (UiState(tab=1), None)


def test_search_hint_counts_the_sessions_left(vm_fixture):
    total = vm_fixture.sessions_total
    open_ = UiState(range="30d", tab=1, input=InputLine("/", "", 0))
    assert input_hint(vm_fixture, open_) == f"{total:,} sessions · enter keep · esc clear"
    st = replace(open_, input=InputLine("/", "websocket", 9), search="websocket")
    vm = vm_with(st)
    assert input_hint(vm, st) == f"{len(vm.sessions)} of {total:,} sessions · enter keep · esc clear"
    assert screen(vm, st).row_text(51).rstrip().endswith(f"{len(vm.sessions)} of {total:,} sessions · enter keep · esc clear")
    assert input_hint(vm, UiState(range="30d", tab=2, input=InputLine("rename a ▸", "a", 1), rename="k")) == "enter save · esc cancel"
    assert input_hint(vm, UiState(range="30d", tab=1)) == ""
    vm.sessions_matched = vm.sessions_total = None                        # a view model with no counts
    assert input_hint(vm, st).startswith(f"{len(vm.sessions)} of {len(vm.sessions)} sessions")


# ── every state at every size ──

def test_tabs_details_help_and_toast_draw_at_any_size(vm_fixture):
    peer = next(s for s in vm_fixture.sessions if s["device"])
    states = [UiState(tab=1), UiState(tab=1, sel=40), UiState(tab=1, sel=10 ** 6), UiState(tab=3), UiState(tab=3, sel=9),
              UiState(tab=1, search="zzz-no-match"), UiState(tab=1, input=InputLine("/", "web", 3), search="web"),
              UiState(tab=3, input=InputLine("rename x ▸", "x", 1), rename="claude:work"),
              UiState(tab=1, sel=vm_fixture.sessions.index(peer), detail=peer["uid"]),
              UiState(tab=1, sel=1, detail=vm_fixture.sessions[1]["uid"]), UiState(tab=1, detail="claude:gone")]
    states += [replace(st, help=True) for st in states[:4]]
    vms = [vm_with(st) for st in states]
    for cols in (180, 141, 120, 100, 99, 80, 64, 41, 30, 12, 3):
        for rows in (60, 52, 51, 40, 30, 24, 18, 12, 7, 4, 2):
            for st, vm in zip(states, vms):
                for toast in ("", "copied: claude --resume demo-00042"):
                    b = Buffer(cols, rows)
                    draw_screen(b, vm, st, "octant", "blocks", toast=toast)
                    text = text_of(b).split("\n")
                    assert len(text) == rows and all(len(row) == cols - sum(ch == "" for ch in row) for row in text)
                    if cols >= 30 and not st.help:
                        assert text[0].lstrip().startswith("mntr") or (toast and rows < 6)
                        if rows >= 12 and not toast:                       # the body ends above the key bar
                            assert b.get(0, rows - 1).bg == C["bg1"] and b.get(0, rows - 2).bg == C["bg0"]
    for rect in ((0, 0, 0, 0), (5, 5, 10, 3), (0, 2, 23, 40), (0, 2, 180, 0), (-4, -3, 60, 30), (170, 45, 60, 30)):
        for st, vm in zip(states[:11], vms):
            b = Buffer(180, 52)
            draw_sessions(b, rect, vm, st)
            draw_accounts(b, rect, vm, st)


def test_a_tab_draws_only_in_its_body(vm_fixture):
    peer = next(s for s in vm_fixture.sessions if s["device"])
    for st in (UiState(tab=1, sel=3), UiState(tab=1, sel=vm_fixture.sessions.index(peer), detail=peer["uid"]),
               UiState(tab=3, sel=7), UiState(tab=3)):
        vm = vm_with(st)
        for x0, y0, w, h in ((10, 4, 150, 40), (10, 4, 110, 30), (10, 4, 70, 20), (10, 4, 40, 12), (10, 4, 150, 49)):
            b = Buffer(180, 60)
            (draw_sessions if st.tab == 1 else draw_accounts)(b, (x0, y0, w, h), vm, st)
            for y in range(60):
                for x in range(180):
                    if not (x0 <= x < x0 + w and y0 <= y < y0 + h):
                        assert b.get(x, y) == (" ", C["fg1"], C["bg0"], False) and not b.claimed(x, y), (st.tab, w, h, x, y)
            assert b.row_text(y0)[x0:x0 + w].strip()                     # and it starts on the body's first row


# ── the app ──

async def test_enter_opens_details_arrows_move_them_and_esc_closes_one_layer_at_a_time(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        await pilot.press("2", "down", "enter")
        s = app.vm.sessions[1]
        assert app.st.detail == s["uid"] == app.vm.detail["uid"] and app.st.sel == 1
        rows = canvas.text_dump().split("\n")
        assert rows[3][132] == "│" and rows[3][134:].startswith(s["title"]) and "── resume ─" in rows[31]
        await pilot.press("down", "down")                                # the details go with the selection
        s = app.vm.sessions[3]
        assert (app.st.sel, app.st.detail, app.vm.detail["uid"]) == (3, s["uid"], s["uid"])
        assert canvas.text_dump().split("\n")[3][134:].startswith(s["title"]) and canvas.frame.get(2, 11).ch == "▌"
        await pilot.press("question_mark")                               # help is on top
        assert app.st.help and "╭─ keys " in canvas.text_dump()
        await pilot.press("escape")
        assert not app.st.help and app.st.detail == s["uid"] and "╭─ keys " not in canvas.text_dump()
        await pilot.press("h")                                           # a filter: the list changes under the details
        assert app.st.harness == "claude"
        if s["harness"] == "claude":
            assert app.st.detail == s["uid"] and app.vm.sessions[app.st.sel]["uid"] == s["uid"]
        else:
            assert app.st.detail is None and app.vm.detail is None
        await pilot.press("H", "enter") if app.st.detail is None else await pilot.press("H")
        assert app.st.detail is not None and app.vm.sessions[app.st.sel]["uid"] == app.st.detail
        await pilot.press("escape")                                      # then the details
        assert app.st.detail is None and app.vm.detail is None and "│" not in canvas.text_dump().split("\n")[3]
        await pilot.press("enter", "enter")                              # enter again closes them
        assert app.st.detail is None
        await pilot.press("slash", *"web", "enter")
        assert app.st.search == "web"
        await pilot.press("enter", "escape")                             # details, then the search
        assert app.st.detail is None and app.st.search == "web"
        await pilot.press("escape")
        assert app.st.search == "" and app.is_running
        await pilot.press("enter", "4")                                  # another tab closes them
        assert app.st.detail is None and app.vm.detail is None and app.st.tab == 3
        await pilot.press("escape")                                      # nothing left: quit
        await pilot.pause()
    assert not app.is_running


async def test_details_close_when_their_session_leaves_the_list(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        at = next(i for i, s in enumerate(app.vm.sessions) if s["harness"] == "opencode")
        uid = app.vm.sessions[at]["uid"]
        await pilot.press(*["down"] * at, "enter")
        assert app.st.detail == uid
        await pilot.press("h")                                           # claude only: it is gone
        assert app.st.harness == "claude" and app.st.detail is None and app.vm.detail is None
        await pilot.press("h")                                           # opencode: back in the list, but not reopened
        assert app.st.harness == "opencode" and app.st.detail is None
        await pilot.press("enter")
        shown = app.vm.sessions[app.st.sel]["uid"]
        assert app.st.detail == shown
        await pilot.press("a")                                           # all: its row moved, the selection went with it
        assert app.st.detail == shown and app.vm.sessions[app.st.sel]["uid"] == shown
        app._scan_done({}, app.live_map)                                 # a scan that finds nothing new changes nothing
        await pilot.pause()
        assert app.st.detail == shown and app.vm.detail["uid"] == shown


async def test_help_opens_from_any_tab_and_takes_the_keys(tmp_path):
    app = demo_app()
    app.st = UiState(range="30d")                      # the app opens on the last 30 days
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        for i, k in enumerate("123456"):
            await pilot.press(k, "question_mark")
            text = canvas.text_dump()
            assert app.st.help and app.st.tab == i and "╭─ keys " in text and "copy resume / rename account" in text
            await pilot.press("t", "2", "down", "y")                     # keys do nothing under help
            assert app.st.help and app.st.tab == i and app.st.range == "30d" and app.toast == ""
            await pilot.press(("question_mark", "escape", "q")[i % 3])
            assert not app.st.help and app.is_running and "╭─ keys " not in canvas.text_dump()
        await pilot.press("question_mark")
        await pilot.click(offset=(5, 30))                                # a click anywhere closes it
        assert not app.st.help
        await pilot.press("question_mark")
        await pilot.click(offset=(90, 20))
        assert not app.st.help and app.st.tab == 5


async def test_clicks_select_a_session_and_an_account(tmp_path):
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        await pilot.click(offset=(40, 13))                               # the sixth row, under its device's line
        assert app.st.sel == 5 and app.st.detail is None
        await pilot.click(offset=(40, 13))                               # again: its details
        assert app.st.detail == app.vm.sessions[5]["uid"]
        await pilot.click(offset=(40, 10))                               # another row, in the narrower table
        assert app.st.sel == 2 and app.st.detail == app.vm.sessions[2]["uid"] == app.vm.detail["uid"]
        await pilot.click(offset=(150, 12))                              # the details themselves: nothing
        await pilot.click(offset=(40, 10))
        assert app.st.detail is None and app.st.sel == 2
        await pilot.click(offset=(40, 7))                                # the device's line: the filter goes to the device
        bar = app.query_one(Canvas).text_dump().split("\n")[1]          # the filter bar's devices say the scope: no chip for it
        assert app.st.device == "" and "device: macbook ×" not in bar and bar.startswith("  all devices   █ macbook ")
        frame = app.query_one(Canvas).frame                              # how they say it: the device in scope is in the accent

        def ink(word: str) -> set[tuple[str, bool]]:
            return {(frame.get(x, 1).fg, frame.get(x, 1).bold) for x in range(bar.index(word), bar.index(word) + len(word))}

        assert ink("macbook") == {(C["accent"], True)}
        assert ink("all devices") == ink("win-desk") == ink("win-laptop") == {(C["fg2"], False)}     # and it alone
        assert ink("all harnesses") == {(C["accent"], True)}             # the harness filter is its own: still on all
        assert frame.hit_at(bar.index("macbook"), 1) == "device:" and frame.hit_at(bar.index("win-desk"), 1) == "device:win-desk"
        await pilot.click(offset=(bar.index("win-desk") + 2, 1))         # another device, in the bar: the accent moves to it
        frame, bar = app.query_one(Canvas).frame, app.query_one(Canvas).text_dump().split("\n")[1]
        assert app.st.device == "win-desk" and ink("win-desk") == {(C["accent"], True)} and ink("macbook") == {(C["fg2"], False)}
        await pilot.click(offset=(4, 1))                                 # all devices: it has the accent again
        frame, bar = app.query_one(Canvas).frame, app.query_one(Canvas).text_dump().split("\n")[1]
        assert app.st.device == "all" and ink("all devices") == {(C["accent"], True)} and ink("macbook") == {(C["fg2"], False)}
        await pilot.press("c", "4")
        await pilot.click(offset=(130, 43))                              # the sixth account, in the table
        frame = app.query_one(Canvas).frame
        assert app.st.sel == 5 and frame.get(6, 43).fg == C["accent"] and frame.get(2, 43).ch == "▌"
        await pilot.press("e")
        assert app.st.rename == app.vm.accounts[5]["key"]
        await pilot.press("escape")
        await pilot.click(offset=(10, 18))                               # an account on a device's card selects it too
        key = app.vm.devices[0]["accounts"][1]["key"]
        assert app.vm.accounts[app.st.sel]["key"] == key


async def test_search_filters_the_sessions_as_it_is_typed(tmp_path):
    app = demo_app()
    app.st = UiState(range="30d")                      # the app opens on the last 30 days
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        total = app.vm.sessions_total
        await pilot.press("slash")
        assert app.st.tab == 1 and canvas.text_dump().split("\n")[51].rstrip().endswith(
            f"{total:,} sessions · enter keep · esc clear")
        seen = [total]
        for ch in "websocket":
            await pilot.press(ch)
            rows = canvas.text_dump().split("\n")
            n = len(app.vm.sessions)
            assert f" {n} of {total:,} · by device, newest first ──" in rows[3] and f"{n} of {total:,} sessions · enter keep" in rows[51]
            assert rows[51].lstrip().startswith("/ " + app.st.search) and n <= seen[-1]
            seen.append(n)
        frame = canvas.frame
        listed = [y for y in range(7, 46) if (frame.hit_at(10, y) or "").startswith("row:")]
        assert 0 < seen[-1] < total and len(listed) == seen[-1] and all("websocket" in rows[y] for y in listed)
        await pilot.press("enter")                                       # kept: a chip, and the rule still says of how many
        rows = canvas.text_dump().split("\n")
        assert "search: websocket ×" in rows[1] and f" {seen[-1]} of {total:,} · by device, newest first ──" in rows[3]
        await pilot.press("slash", "escape")                             # cleared
        assert app.st.search == "" and f" {total:,} · by device, newest first ──" in canvas.text_dump().split("\n")[3]


async def test_rename_shows_at_once_and_an_empty_label_resets_it(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    app = demo_app()
    async with app.run_test(size=(180, 52)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        key, name = app.vm.accounts[0]["key"], app.vm.accounts[0]["label"]
        assert name == LABELS[key]                                       # the demo's own name for it
        await pilot.press("4", "e")
        bar = canvas.text_dump().split("\n")[51]
        assert bar.lstrip().startswith(f"rename {name} ▸ {name}") and bar.rstrip().endswith("enter save · esc cancel")
        await pilot.press("ctrl+u", *"Work", "space", "A", "enter")
        rows = canvas.text_dump().split("\n")
        assert rows[38][3:].startswith("██ Work A ") and app.vm.accounts[0]["label"] == "Work A"      # in the table
        assert any(rows[y][3:].startswith("██ Work A ") for y in (15, 18, 21, 24))                    # and on this machine's card
        assert config.load().labels == {key: "Work A"}
        await pilot.press("1")                                           # the dashboard's quotas and chips use it too
        await pilot.press("4", "enter")
        assert "account: Work A ×" in canvas.text_dump().split("\n")[1]
        await pilot.press("c", "e")
        assert app.st.input.text == "Work A"                             # prefilled with the label it has now
        await pilot.press("ctrl+u", "enter")
        rows = canvas.text_dump().split("\n")
        short = name.split(" (")[0][:8]
        assert rows[38][3:].startswith(f"██ {short}") and "Work A" not in "\n".join(rows) and config.load().labels == {}
        await pilot.press("e", *"x", "escape")                           # cancelled: nothing is written
        assert app.vm.accounts[0]["label"] == name and config.load().labels == {}


async def test_a_new_toast_takes_the_place_of_the_old_one(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "TOAST_SECONDS", 0.5)
    app = demo_app()
    app.copy_to_clipboard = lambda text: None
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        canvas = app.query_one(Canvas)
        await pilot.press("2")
        peer = next(i for i, s in enumerate(app.vm.sessions) if s["device"])
        local = next(i for i, s in enumerate(app.vm.sessions) if not s["device"])
        await pilot.press(*["down"] * peer, "y")
        assert "resume is on win-" in canvas.text_dump() and app.toast.startswith("resume is on win-")
        await pilot.pause(0.3)
        await pilot.press(*["up"] * peer, *["down"] * local, "y")
        text = canvas.text_dump()
        copied = f"copied: {app.vm.sessions[local]['resume']}"            # whose session is the newest follows the clock
        assert copied in text and " demo-" in copied and "resume is on" not in text
        await pilot.pause(0.35)                                          # the first one's time is up; the second stays
        assert copied in canvas.text_dump()
        await pilot.pause(0.4)
        assert app.toast == "" and "copied" not in canvas.text_dump()
        app.vm.sessions[local]["resume"] = None                          # a harness with no resume command
        await pilot.press("y")
        assert "this session has no resume command" in canvas.text_dump()


# ── devices, models, projects ──

def _key(vm, st, key):
    """``key`` pressed on ``st`` as the app does it: with the tab's selected row in the context."""
    rows = tab_rows(vm, st.tab)
    row = rows[min(st.sel, len(rows) - 1)] if rows else None
    return apply_key(st, key, {"row": row[:2] if row else None, "rows": len(rows)})[0]


def test_squarify_fills_rect():
    rects = squarify([5, 3, 2], 0, 0, 100, 20)
    assert abs(sum(w * h for _, x, y, w, h in rects) - 2000) < 60


def test_devices_not_linked(vm_fixture):
    vm_fixture.demo = False
    vm_fixture.devices = [{"id": "", "name": "box", "os": "macOS", "state": "this device", "last_pull": None,
                           "tokens": 5, "daily": [0] * 30}]
    b = Buffer(180, 52)
    draw_devices(b, (0, 2, 180, 49), vm_fixture, UiState(tab=2))
    text = "\n".join("".join(b.get(x, y).ch for x in range(180)) for y in range(52))
    assert "box" in text and "win-desk" not in text and "run mntr link" in text


def test_devices_linked_lists_peers(vm_fixture):
    vm_fixture.demo = False
    vm_fixture.devices = [{"id": "", "name": "box", "os": "macOS", "state": "this device", "last_pull": None, "tokens": 5,
                           "daily": [1] * 30},
                          {"id": "d2", "name": "desk", "os": "Windows", "state": "asleep", "last_pull": 0, "tokens": 3,
                           "daily": [1] * 30}]
    b = Buffer(180, 52)
    draw_devices(b, (0, 2, 180, 49), vm_fixture, UiState(tab=2))
    text = "\n".join("".join(b.get(x, y).ch for x in range(180)) for y in range(52))
    assert "desk" in text and "asleep" in text and "pulled every 30 s" in text


def test_models_tab_one_scale(vm_fixture):
    b = Buffer(180, 52)
    draw_models(b, (0, 2, 180, 49), vm_fixture, UiState(tab=4))
    assert "one scale for all five" in "\n".join("".join(b.get(x, y).ch for x in range(180)) for y in range(52))


def test_enter_on_a_device_filters_by_it(vm_fixture):
    st = _key(vm_fixture, UiState(tab=2), "enter")
    assert st.device == "" and st.chips == ()                            # this device's id is ""
    st = _key(vm_fixture, replace(st, sel=1), "enter")
    assert st.device == vm_fixture.devices[1]["id"] == "win-desk" and st.chips == ()
    b = screen(vm_with(st), st)
    text = text_of(b)
    assert "device: win-desk ×" not in text and "3 linked over the tailnet · pulled every 30 s · 1 asleep ──" in text
    x = text.split("\n")[1].index("win-desk")                           # the filter bar's devices say the scope: no chip for it
    assert b.get(x, 1).fg == C["accent"] and b.get(x, 1).bold and b.hit_at(x, 1) == "device:win-desk"
    names = {name: (x, y) for y in range(7, 17) for name in ("macbook", "win-desk", "win-laptop")
             if (x := b.row_text(y).find(f"██ {name} ")) >= 0}
    assert [y for _, y in names.values()] == [7, 11, 15]                 # the device in scope: its name in the accent,
    assert {n: b.get(x + 3, y).fg for n, (x, y) in names.items()} == {   # and it alone keeps its tone
        "macbook": C["fg0"], "win-desk": C["accent"], "win-laptop": C["fg0"]}
    assert {n: b.get(x, y).fg for n, (x, y) in names.items()} == {"macbook": C["bg3"], "win-desk": C["fg1"], "win-laptop": C["bg3"]}
    assert _key(vm_fixture, st, "enter").device == "all"                 # again takes it off


def test_enter_on_a_model_adds_its_chip(vm_fixture):
    model = vm_fixture.models["rows"][1]["model"]
    st = _key(vm_fixture, UiState(tab=4, sel=1), "enter")
    assert st.chips == (("model", model),) and st.device == "all"
    assert st.filters().models == frozenset({model})


def test_enter_on_a_project_adds_its_chip(vm_fixture):
    project = vm_fixture.projects[2]["key"]
    st = _key(vm_fixture, UiState(tab=5, sel=2), "enter")
    assert st.chips == (("project", project),) and st.device == "all"
    assert st.filters().projects == frozenset({project})


def test_one_project_fills_the_treemap(vm_fixture):
    assert squarify([7], 2, 3, 40, 10) == [(0, 2, 3, 40, 10)]
    vm_fixture.projects = vm_fixture.projects[:1]
    b = Buffer(180, 52)
    draw_projects(b, (0, 3, 180, 48), vm_fixture, UiState(tab=5))
    text = text_of(b)
    assert vm_fixture.projects[0]["key"].rsplit("/", 1)[-1] in text and "100%" in text and "/Users" not in text
    assert all(b.get(x, y).bg == C["bg2"] for x in (4, 90, 176) for y in (6, 14, 21))      # one cell, the whole area


def test_a_cell_too_small_for_its_text_has_none(vm_fixture):
    vm_fixture.projects = [dict(vm_fixture.projects[0], key=f"~/code/project-{i:02d}", tokens=t)
                           for i, t in enumerate([10 ** 9, *[10 ** 3] * 9])]
    b = Buffer(180, 52)
    draw_projects(b, (0, 3, 180, 48), vm_fixture, UiState(tab=5))
    area = "\n".join(b.row_text(y) for y in range(5, 23))
    assert "project-00" in area and "project-09" not in area


def test_an_unreachable_device_is_in_warn(vm_fixture):
    vm_fixture.devices[1]["state"] = "unreachable"
    b = Buffer(180, 52)
    draw_devices(b, (0, 3, 180, 48), vm_fixture, UiState(tab=2))
    inks = {}
    for y in range(5, 18):                                               # the table; the pulls' notes are under it
        row = b.row_text(y)
        for word in ("unreachable", "this machine", "asleep"):
            if word in row:
                inks[word] = {b.get(x, y).fg for x in range(row.index(word), row.index(word) + len(word))}
    assert inks == {"unreachable": {C["warn"]}, "this machine": {C["fg1"]}, "asleep": {C["fg1"]}}
    assert not re.search(r"\d+\.\d+\.\d+\.\d+|/Users|/home", text_of(b))                 # no address, no path
