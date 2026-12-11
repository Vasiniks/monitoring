"""The whole screen as one drawing: the two bars on top, the tab's view, the key bar, and over them help and the toast.

``draw_screen`` draws only from a ``ViewModel`` and a ``UiState``; it reads no file, no clock
and no database. The app builds the view model, the canvas shows the buffer.

Motion comes in as a ``Motion``: the frame's time and the state's clocks. The screen's own
part of it is here: the bars arriving at the opening, the body's nudge after a tab switch
(``nudge``), and help and the dashboard's details unfolding. Without one the frame is at rest.
"""

from __future__ import annotations

from datetime import date, datetime

from ...query import short_project
from ..cells import Buffer
from ..layout import dashboard_layout
from ..model import ViewModel
from ..modelchart import short_model
from ..motion import FILL_MS, NUDGE_COLS, REST, SWITCH_MS, Motion, progress
from ..side import draw_filter_bar, draw_key_bar, draw_top_bar
from ..state import ACCOUNTS, DASHBOARD, DEVICES, MODELS, PROJECTS, SESSIONS, UiState
from .dashboard import draw_dashboard, draw_details, live_shown
from .tabs import (
    draw_accounts,
    draw_devices,
    draw_help,
    draw_models,
    draw_projects,
    draw_sessions,
    draw_toast,
)
from ..water import ground_colors

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
BODY_TOP = 3                # the row of a tab's rule: the two bars, then an empty row


def tab_rows(vm: ViewModel, tab: int) -> list[tuple[str, str, str]]:
    """The rows a tab lists, in its order, as ``(kind, key, label)``: what ``sel`` selects and ``enter`` acts on.

    Sessions give ``session`` and the uid; accounts, devices, models and projects give the kind
    and key of the filter that ``enter`` sets. The dashboard lists no rows.
    """
    if tab == SESSIONS:                                 # grouped by device, as the tab lists them (``model.by_device``)
        return [("session", s["uid"], str(s.get("title") or "")) for s in vm.sessions]
    if tab == DEVICES:
        return [("device", d["id"], str(d.get("name") or d["id"])) for d in vm.devices]
    if tab == ACCOUNTS:
        return [("account", a["key"], str(a.get("label") or a["key"])) for a in vm.accounts]
    if tab == MODELS:
        return [("model", r["model"], short_model(r["model"])) for r in vm.models.get("rows") or []]
    if tab == PROJECTS:
        return [("project", p["key"], short_project(p["key"])) for p in vm.projects]
    return []


def _day_label(value: str, now: float) -> str:
    try:
        d = date.fromisoformat(value)
    except ValueError:
        return value
    year = "" if d.year == datetime.fromtimestamp(now).year else f" {d.year}"
    return f"{d.day} {_MONTHS[d.month - 1]}{year}"


def chip_labels(vm: ViewModel, st: UiState) -> list[tuple[str, str]]:
    """The chips of the filter bar as ``(kind, label)``: the state's chips, then the device, then the search.

    The search is left out while its input is open, as the key bar shows it then.
    """
    out = []
    for kind, value in st.chips:
        if kind == "account":
            label = next((str(a["label"]) for a in vm.accounts if a["key"] == value), value.partition(":")[2] or value)
        elif kind == "model":
            label = short_model(value)
        elif kind == "project":
            label = short_project(value)
        elif kind == "day":
            label = _day_label(value, vm.now)
        else:
            label = value
        out.append((kind, label))
    if st.device != "all":
        name = next((str(d.get("name") or "") for d in vm.devices if d.get("id") == st.device), "")
        out.append(("device", name or st.device or "this device"))
    if st.search and not st.searching:
        out.append(("search", st.search))
    return out


def input_hint(vm: ViewModel, st: UiState) -> str:
    """What the key bar says beside the open input: for a search, how many sessions it leaves, of how many."""
    if st.input is None:
        return ""
    if not st.searching:
        return "enter save · esc cancel"
    n = len(vm.sessions) if vm.sessions_matched is None else vm.sessions_matched
    total = n if vm.sessions_total is None else vm.sessions_total
    count = f"{n:,} of {total:,}" if st.search else f"{n:,}"
    return f"{count} session{'' if total == 1 else 's'} · enter keep · esc clear"


def _clock(now: float) -> str:
    return datetime.fromtimestamp(now).strftime("%H:%M")


def nudge(buf: Buffer, motion: Motion) -> None:
    """After a tab switch the body, just drawn, starts ``NUDGE_COLS`` columns toward the side the new
    tab is on and settles there in ``SWITCH_MS``, fading in a little faster than it moves.

    The body is the rows between the bars and the key bar. The water keeps the open cells of the
    settled body all the while (``Buffer.hold_open``): it shows wherever the moved body leaves room
    and does not have to find its way again for every frame.
    """
    p = motion.switch(0, SWITCH_MS)
    top, bottom = BODY_TOP, buf.rows - 1
    if p >= 1.0 or bottom <= top:
        return
    buf.hold_open()
    buf.shift(top, bottom, int((1.0 - p) * NUDGE_COLS + 0.5) * (1 if motion.st.switch_dir >= 0 else -1))
    buf.fade(0, top, buf.cols, bottom - top, min(1.0, p * 1.25))


def draw_screen(buf: Buffer, vm: ViewModel, st: UiState, gs: str, hero_font: str, *,
                flash: list[float] | None = None, grow: float = 1.0, status: str = "", toast: str = "",
                motion: Motion = REST) -> None:
    """Draw the screen for ``st`` into ``buf``: the top bar, the filter bar, the tab's view and the key bar.

    ``gs`` is the glyph set and ``hero_font`` the font of the big number (``glyphs.detect_*``).
    ``flash`` (a brightness per character of the number), ``grow`` (today's end of the model
    charts, 0..1) and ``status`` (a note for the dashboard's title rule) are the app's to pass;
    left out, the frame is at rest. Open help is drawn over everything, and ``toast``, a short
    note at the bottom right, over that.

    ``motion`` is the frame's time and the clocks of ``st`` (``Motion(st, now, roller)``); left
    out, everything is at its end. With it the bars arrive at the opening (the tabs wipe in, the
    clock, the filter bar and the key bar fade in), the dashboard's sections come in, the body is
    nudged in after a tab switch, and help and the dashboard's details unfold from their middle
    row. The key bar says how motion is set, ``full`` or ``still`` (a ``Motion`` with no time),
    and lists ``r replay``; with no ``Motion`` it says neither. ``motion.busy`` says afterwards
    whether another frame is due.
    """
    cols, rows = buf.cols, buf.rows
    if cols <= 0 or rows <= 0:
        return
    if buf.ground is None:                              # what a fade brings a cell up out of: the water, where it stands
        fill = 1.0 if motion.still else progress(motion.st.opened_at, motion.now, 0, FILL_MS, "inout")
        buf.ground = ground_colors(rows, 0.0, fill)
    draw_top_bar(buf, cols, st.tab, len(live_shown(vm, st, any_device=True)), _clock(vm.now), motion)
    if rows >= 2:
        draw_filter_bar(buf, cols, vm.harnesses, st.harness, st.range, st.view if st.tab == DASHBOARD else None,
                        chip_labels(vm, st), st.metric, device=st.device,
                        devices=[(str(d.get("id") or ""), str(d.get("name") or "")) for d in vm.devices])
        buf.fade(0, 1, cols, 1, motion.opening(130, 330))
    body = (0, BODY_TOP, cols, rows - 1 - BODY_TOP)     # between the bars and the key bar
    if st.tab == DASHBOARD:
        draw_dashboard(buf, vm, st, gs, hero_font, flash=flash, grow=grow, status=status, motion=motion)
    elif st.tab == SESSIONS:
        draw_sessions(buf, body, vm, st, motion=motion)
    elif st.tab == DEVICES:
        draw_devices(buf, body, vm, st, gs, motion)
    elif st.tab == ACCOUNTS:
        draw_accounts(buf, body, vm, st, gs, motion)
    elif st.tab == MODELS:
        draw_models(buf, body, vm, st, gs, motion)
    elif st.tab == PROJECTS:
        draw_projects(buf, body, vm, st, motion=motion)
    if rows >= 3:
        rate = vm.tokens_per_min if vm.live else None   # with nothing live there is no rate to show
        draw_key_bar(buf, cols, rows - 1, st.tab, rate, st.input, input_hint(vm, st), filtered=st.filtered,
                     calendar=dashboard_layout(cols, rows)["calendar"] is not None, devices=len(vm.devices) > 1,
                     motion=None if motion.st is None else "still" if motion.still else "full")
        buf.fade(0, rows - 1, cols, 1, motion.opening(650, 330), keep_bg=True)
    nudge(buf, motion)                                  # after the key bar: it holds the open cells of the whole screen
    if st.details and st.tab == DASHBOARD:              # under help, and open already when help opens over it
        draw_details(buf, vm, st, 1.0 if st.help else motion.overlay())
    if st.help:
        draw_help(buf, vm, motion.overlay())
    if toast:
        draw_toast(buf, toast)
