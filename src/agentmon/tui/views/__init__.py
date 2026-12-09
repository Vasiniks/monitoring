"""The whole screen as one drawing: the two bars on top, the tab's view, the key bar, and over them help and the toast.

``draw_screen`` draws only from a ``ViewModel`` and a ``UiState``; it reads no file, no clock
and no database. The app builds the view model, the canvas shows the buffer.
"""

from __future__ import annotations

from datetime import date, datetime

from ...query import short_project
from ..cells import Buffer, rule
from ..layout import dashboard_layout
from ..model import ViewModel
from ..modelchart import short_model
from ..palette import C
from ..side import TABS, draw_filter_bar, draw_key_bar, draw_top_bar
from ..state import ACCOUNTS, DASHBOARD, SESSIONS, UiState
from .dashboard import draw_dashboard, live_shown
from .tabs import draw_accounts, draw_help, draw_sessions, draw_toast

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
BODY_TOP = 3                # the row of a tab's rule: the two bars, then an empty row


def tab_rows(vm: ViewModel, tab: int) -> list[tuple[str, str, str]]:
    """The rows a tab lists, in its order, as ``(kind, key, label)``: what ``sel`` selects and ``enter`` acts on.

    Sessions give ``session`` and the uid; accounts, devices, models and projects give the kind
    and key of the filter that ``enter`` sets. The dashboard lists no rows.
    """
    if tab == 1:
        return [("session", s["uid"], str(s.get("title") or "")) for s in vm.sessions]
    if tab == 2:
        return [("account", a["key"], str(a.get("label") or a["key"])) for a in vm.accounts]
    if tab == 3:
        return [("device", d["id"], str(d.get("name") or d["id"])) for d in vm.devices]
    if tab == 4:
        return [("model", r["model"], short_model(r["model"])) for r in vm.models.get("rows") or []]
    if tab == 5:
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


def _placeholder(buf: Buffer, st: UiState) -> None:
    x = 4 if buf.cols >= 100 else 2                     # the dashboard's margins, with no side column
    w = buf.cols - 2 * x
    if w < 8 or buf.rows < 7:
        return
    rule(buf, x, 3, w, TABS[st.tab])
    buf.put(x, 5, "coming in the next task", C["fg2"], maxw=w)


def draw_screen(buf: Buffer, vm: ViewModel, st: UiState, gs: str, hero_font: str, *,
                flash: list[float] | None = None, grow: float = 1.0, status: str = "", toast: str = "") -> None:
    """Draw the screen for ``st`` into ``buf``: the top bar, the filter bar, the tab's view and the key bar.

    ``gs`` is the glyph set and ``hero_font`` the font of the big number (``glyphs.detect_*``).
    ``flash`` (a brightness per character of the number), ``grow`` (today's end of the model
    charts, 0..1) and ``status`` (a note for the dashboard's title rule) are the app's to pass;
    left out, the frame is at rest. Open help is drawn over everything, and ``toast``, a short
    note at the bottom right, over that.
    """
    cols, rows = buf.cols, buf.rows
    if cols <= 0 or rows <= 0:
        return
    draw_top_bar(buf, cols, st.tab, len(live_shown(vm, st, any_device=True)), _clock(vm.now))
    if rows >= 2:
        draw_filter_bar(buf, cols, vm.harnesses, st.harness, st.range, st.view if st.tab == DASHBOARD else None,
                        chip_labels(vm, st), st.metric)
    body = (0, BODY_TOP, cols, rows - 1 - BODY_TOP)     # between the bars and the key bar
    if st.tab == DASHBOARD:
        draw_dashboard(buf, vm, st, gs, hero_font, flash=flash, grow=grow, status=status)
    elif st.tab == SESSIONS:
        draw_sessions(buf, body, vm, st)
    elif st.tab == ACCOUNTS:
        draw_accounts(buf, body, vm, st)
    else:
        _placeholder(buf, st)
    if rows >= 3:
        rate = vm.tokens_per_min if vm.live else None   # with nothing live there is no rate to show
        draw_key_bar(buf, cols, rows - 1, st.tab, rate, st.input, input_hint(vm, st), filtered=st.filtered,
                     calendar=dashboard_layout(cols, rows)["calendar"] is not None)
    if st.help:
        draw_help(buf, vm)
    if toast:
        draw_toast(buf, toast)
