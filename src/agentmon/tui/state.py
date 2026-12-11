"""What the user has chosen, and what a key or a click changes about it.

``UiState`` is a value: the tab, the filters, the cursor, what is open. ``apply_key`` and
``apply_action`` give back the state after a key (by its Textual name) or after a click on a
target a draw function registered, and with it a side effect for the app to carry out:
``"quit"``, ``"copy"``, ``"rescan"``, ``"pull"``, ``"replay"``, ``"motion"`` or
``("rename", account key, label)``. ``apply_paste`` gives the state after a paste, which only
an open input takes.

What the state cannot know comes in ``ctx``:

- ``harnesses``: the harnesses the data has, in the filter bar's order
- ``devices``: the device ids, this device (``""``) first
- ``row``: the selected row of the tab as ``(kind, key)``, with ``label`` for its name
- ``rows``: how many rows the tab lists
- ``keys``: the key of every row the tab lists, in its order
- ``span``: the first and the last day the calendar shows, or ``None`` when it is not on screen
- ``now``: the time on the app's steady clock, in seconds; left out or ``None`` while motion is still

Filters are the harness, the device, the search and the chips. A chip is ``(kind, key)`` with a
kind of ``account``, ``model``, ``project`` or ``day`` (an ISO date); there is one chip of a
kind. The filter bar draws the device and the search as chips too.

The state also holds the clocks of the motion (``motion.py``): the moments the screen opened, the
tab on show came in, the tab was switched, an overlay opened (help, or the dashboard's details), a
pull started and a pull from a device landed. A key or a click that does one of these sets its
clock to ``ctx["now"]``; the app notes the pulls (``pull_began``, ``pull_ended``, ``pulled``). With
no ``now`` no clock is set, and a state without clocks is drawn complete. The clocks are not data:
``data_key`` leaves them out.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime

from ..query import Filters
from .calendar import move_day
from .inputline import InputLine
from .side import METRICS, RANGES, TABS

VIEWS = ("daily", "hourly")
DASHBOARD, SESSIONS, DEVICES, ACCOUNTS, MODELS, PROJECTS = range(6)     # the tabs, in the top bar's order
SEARCH_PROMPT = "/"

_CHIP_FILTER = {"account": "accounts", "model": "models", "project": "projects"}
_ARROWS = {"left": "left", "right": "right", "up": "up", "down": "down", "k": "up", "j": "down"}

Effect = str | tuple | None


@dataclass(frozen=True)
class UiState:
    tab: int = 0                    # 0 dashboard, 1 sessions, 2 devices, 3 accounts, 4 models, 5 projects
    harness: str = "all"
    range: str = "30d"
    view: str = "daily"             # the bins of the model charts: daily or hourly
    metric: str = "tokens"
    day: date | None = None         # the day the calendar's cursor is on
    sel: int = 0                    # the selected row of a tab that lists rows
    help: bool = False
    details: bool = False           # the dashboard's details are open: the range's figures, by device then account
    detail: str | None = None       # the uid of the session whose details are open
    device: str = "all"             # "all" or a device id; "" is this device
    chips: tuple[tuple[str, str], ...] = ()
    search: str = ""
    input: InputLine | None = None  # the open one-line input: a search, or a rename
    rename: str | None = None       # the account key the open input renames; None while it searches
    # The clocks of the motion: seconds on the app's steady clock, or None for what never happened
    # (and for everything while motion is still).
    opened_at: float | None = None      # the opening: the app started, or r replays it
    entered_at: float | None = None     # the tab on show came in: the opening, or a tab switch
    switched_at: float | None = None    # the tab was switched
    switch_dir: int = 1                 # 1: the new tab is to the right of the one that was left; -1: to the left
    switch_from: int | None = None      # the tab that was left
    overlay_at: float | None = None     # an overlay opened: help, or the dashboard's details
    pulled_at: dict[str, float] = field(default_factory=dict, hash=False)   # a pull landed, by device id
    pulling: bool = False               # a pull from the linked devices is under way
    pulling_at: float | None = None     # and when it started

    @property
    def searching(self) -> bool:
        """The open input is the search."""
        return self.input is not None and self.rename is None

    @property
    def filtered(self) -> bool:
        """A filter is on that ``c`` would clear."""
        return bool(self.harness != "all" or self.device != "all" or self.search or self.chips)

    def filters(self, now: float | None = None) -> Filters:
        """The query filters: harness, range, metric, device, search and chips. A day chip is that day alone.
        The range is counted back from ``now``: the time it is, when not given."""
        f = Filters.for_range(self.range if self.range in RANGES else "30d", now, metric=self.metric,
                              search=self.search)
        sets: dict[str, frozenset[str]] = {}
        if self.harness != "all":
            sets["harnesses"] = frozenset({self.harness})
        if self.device != "all":
            sets["devices"] = frozenset({self.device})
        for kind, value in self.chips:
            if kind in _CHIP_FILTER:
                sets[_CHIP_FILTER[kind]] = sets.get(_CHIP_FILTER[kind], frozenset()) | {value}
            elif kind == "day":
                day = _day(value)
                if day is not None:
                    f = f.with_day(datetime.combine(day, datetime.min.time()).timestamp())
        return replace(f, **sets)

    def data_key(self) -> tuple:
        """Everything the queries read. While it stays the same, a new state needs no new data."""
        return self.harness, self.range, self.view, self.metric, self.device, self.search, self.chips, self.detail


# ── helpers ──

def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _step(values, current, by: int = 1):
    """The value ``by`` places after ``current``, going round; the first one when ``current`` is not there."""
    values = list(values)
    return values[(values.index(current) + by) % len(values)] if current in values else values[0]


def opened(st: UiState, now: float | None) -> UiState:
    """The opening starts at ``now``: the water fills, the chrome arrives, the tab on show comes in.
    With no ``now`` (still) every clock is cleared: the screen is simply there."""
    if now is None:
        return at_rest(st)
    return replace(st, opened_at=now, entered_at=now, switched_at=None, switch_from=None)


def at_rest(st: UiState) -> UiState:
    """``st`` with no clock running: what motion still shows."""
    if ((st.opened_at, st.entered_at, st.switched_at, st.overlay_at, st.pulling_at) == (None,) * 5
            and not st.pulled_at):
        return st
    return replace(st, opened_at=None, entered_at=None, switched_at=None, switch_from=None, overlay_at=None,
                   pulled_at={}, pulling_at=None)


def pulled(st: UiState, device: str, now: float | None) -> UiState:
    """A pull from ``device`` landed at ``now``. With no ``now`` (still) nothing is noted."""
    return st if now is None else replace(st, pulled_at={**st.pulled_at, device: now})


def pull_began(st: UiState, now: float | None) -> UiState:
    """A pull from the linked devices started at ``now``. With no ``now`` (still) it is under way all the same."""
    return replace(st, pulling=True, pulling_at=now)


def pull_ended(st: UiState) -> UiState:
    """The pull is over, whatever came of it. What landed is noted by ``pulled``."""
    return replace(st, pulling=False, pulling_at=None) if st.pulling or st.pulling_at is not None else st


def _clocked(old: UiState, new: UiState, now: float | None) -> UiState:
    """``new`` with the clocks of what changed since ``old`` started at ``now``: another tab is a
    switch and an entrance, help or the dashboard's details opening is an overlay. Help opens
    over the details and closes back to them: they are open already. With no ``now`` no clock
    is touched."""
    if new is old or now is None:
        return new
    clocks: dict = {}
    if new.tab != old.tab:
        clocks.update(switched_at=now, switch_dir=1 if new.tab > old.tab else -1, switch_from=old.tab, entered_at=now)
    if new.help != old.help:
        clocks["overlay_at"] = now if new.help else None
    elif new.details != old.details:
        clocks["overlay_at"] = now if new.details else None
    return replace(new, **clocks) if clocks else new


def _to_tab(st: UiState, tab: int) -> UiState:
    """Another tab starts at its top, with nothing open."""
    return st if tab == st.tab else replace(st, tab=tab, sel=0, detail=None, details=False)


def _with_chip(st: UiState, kind: str, value: str) -> UiState:
    """Put the chip on; if it is on already, take it off. One chip of a kind."""
    rest = tuple(c for c in st.chips if c[0] != kind)
    return replace(st, chips=rest if (kind, value) in st.chips else (*rest, (kind, value)))


def _without_chip(st: UiState, kind: str) -> UiState:
    if kind == "device":
        return replace(st, device="all")
    if kind == "search":
        return replace(st, search="")
    return replace(st, chips=tuple(c for c in st.chips if c[0] != kind))


def _pick_row(st: UiState, row) -> UiState:
    """Enter on a row: a session opens its details, anything else becomes a filter."""
    if not row:
        return st
    kind, value = row[0], row[1]
    if kind == "session":
        return replace(st, detail=None if st.detail == value else value)
    if kind == "device":
        return replace(st, device="all" if st.device == value else value)
    return _with_chip(st, kind, value) if kind in _CHIP_FILTER else st


# ── the open input ──

def _input_key(st: UiState, key: str) -> tuple[UiState, Effect]:
    out = st.input.key(key)
    if out == "submit":
        closed = replace(st, input=None, rename=None)
        return (closed, None) if st.rename is None else (closed, ("rename", st.rename, st.input.text.strip()))
    if out == "cancel":                                     # a search is cleared; a rename is left alone
        return replace(st, input=None, rename=None, search="" if st.rename is None else st.search), None
    return _typed(st, out), None


def _typed(st: UiState, line: InputLine) -> UiState:
    """The open input is now ``line``. A search filters the sessions as it is typed."""
    if line == st.input:
        return st
    if st.rename is None:
        return replace(st, input=line, search=line.text, sel=0)
    return replace(st, input=line)


def apply_paste(st: UiState, text: str) -> UiState:
    """The state after ``text`` is pasted: it goes into the open input, at the cursor. With none open, nothing."""
    return st if st.input is None else _typed(st, st.input.insert(text))


# ── keys ──

def apply_key(st: UiState, key: str, ctx: dict) -> tuple[UiState, Effect]:
    """The state after ``key`` (a Textual key name) and the side effect to carry out, if any.

    An open input takes every key. Open help takes them too and closes on ``?``, ``esc`` or
    ``q``. Otherwise ``esc`` closes one thing at a time: the details, the day the calendar has
    selected (on the dashboard), then the chips with the device and the search; with nothing
    left it quits.

    ``v`` moves the device scope on by one: all devices, this machine, then each linked device
    (``ctx["devices"]``), and round again. ``esc`` and ``c`` clear it with the other filters.
    On the dashboard ``enter`` opens the details of the range, and ``enter`` or ``esc`` closes
    them; with a day selected in the calendar it shows that day's sessions instead. The
    filters still answer while the details are open, which show their figures; the arrows wait.

    ``r`` plays the opening again (``"replay"``), which is nothing while motion is still. ``M``
    switches motion between full and still (``"motion"``): that is the app's setting, not the
    state's. ``R`` scans again. A key that changes the tab or opens help starts that clock at
    ``ctx["now"]``.
    """
    new, effect = _key(st, key, ctx)
    return _clocked(st, new, ctx.get("now")), effect


def _key(st: UiState, key: str, ctx: dict) -> tuple[UiState, Effect]:
    if st.input is not None:
        return _input_key(st, key)
    if st.help:
        return (replace(st, help=False), None) if key in ("question_mark", "escape", "q") else (st, None)

    if len(key) == 1 and "1" <= key <= str(len(TABS)):
        return _to_tab(st, int(key) - 1), None
    if key in ("tab", "shift+tab"):
        return _to_tab(st, (st.tab + (1 if key == "tab" else -1)) % len(TABS)), None

    if key in ("h", "H"):
        return replace(st, harness=_step(["all", *ctx.get("harnesses", ())], st.harness, 1 if key == "h" else -1)), None
    if key == "a":
        return replace(st, harness="all"), None
    if key in ("t", "T"):
        return replace(st, range=_step(RANGES, st.range, 1 if key == "t" else -1)), None
    if key == "d":
        return replace(st, view=_step(VIEWS, st.view)), None
    if key == "m":
        return replace(st, metric=_step(METRICS, st.metric)), None
    if key == "v":
        return replace(st, device=_step(["all", *ctx.get("devices", ())], st.device)), None
    if key == "c":
        return replace(st, harness="all", device="all", search="", chips=()), None

    details = st.details and st.tab == DASHBOARD
    if key in _ARROWS:
        return (st, None) if details else (_arrow(st, _ARROWS[key], ctx), None)
    if key == "enter":
        if st.tab != DASHBOARD:
            return _pick_row(st, ctx.get("row")), None
        if details or st.day is None:
            return replace(st, details=not details), None
        chips = (*(c for c in st.chips if c[0] != "day"), ("day", st.day.isoformat()))
        return replace(st, tab=SESSIONS, sel=0, detail=None, chips=chips), None     # that day's sessions

    if key == "slash":
        line = InputLine(SEARCH_PROMPT, st.search, len(st.search))
        return replace(st, tab=SESSIONS, sel=0, detail=None, details=False, input=line, rename=None), None
    if key == "e":
        row = ctx.get("row")
        if st.tab != ACCOUNTS or not row or row[0] != "account":
            return st, None
        label = str(ctx.get("label") or "")
        return replace(st, input=InputLine(f"rename {label} ▸", label, len(label)), rename=row[1]), None
    if key == "y":
        return st, ("copy" if st.tab == SESSIONS else None)
    if key == "question_mark":
        return replace(st, help=True), None
    if key == "p":
        return st, "pull"
    if key == "r":
        now = ctx.get("now")
        return (st, None) if now is None else (opened(st, now), "replay")
    if key == "M":
        return st, "motion"
    if key == "R":
        return st, "rescan"
    if key == "q":
        return st, "quit"
    if key == "escape":
        if details:
            return replace(st, details=False), None
        if st.detail is not None:
            return replace(st, detail=None), None
        if st.day is not None and st.tab == DASHBOARD:
            return replace(st, day=None), None
        if st.chips or st.device != "all" or st.search:
            return replace(st, chips=(), device="all", search=""), None
        return st, "quit"
    return st, None


def _arrow(st: UiState, way: str, ctx: dict) -> UiState:
    """On the dashboard the arrows move the calendar's day; on the other tabs up and down select a row."""
    if st.tab == DASHBOARD:
        span = ctx.get("span")
        return replace(st, day=move_day(st.day, way, span[0], span[1])) if span else st
    if way not in ("up", "down"):
        return st
    sel = max(0, st.sel + (1 if way == "down" else -1))
    rows = ctx.get("rows")
    if rows is not None:
        sel = min(sel, max(0, rows - 1))
    return _select(st, sel, ctx)


def _select(st: UiState, sel: int, ctx: dict) -> UiState:
    """Row ``sel`` is the selected one. Open details go with it."""
    keys = ctx.get("keys") or ()
    follows = st.detail is not None and st.tab == SESSIONS and sel < len(keys)
    return replace(st, sel=sel, detail=keys[sel] if follows else st.detail)


# ── clicks ──

def apply_action(st: UiState, action: str, ctx: dict) -> tuple[UiState, Effect]:
    """The state after a click on a target registered as ``action``, and a side effect, like ``apply_key``.

    ``tab:N``, ``harness:H``, ``view:V``, ``range:R``, ``metric:M`` and ``day:YYYY-MM-DD`` set
    that value; ``device:ID`` sets the device filter, or clears it when it is that device
    (``device:all`` clears it); ``chip:KIND`` takes that filter off. ``row:N`` selects row N of
    the tab; on the session that is selected already it opens the details, or closes them. A
    click closes help or the dashboard's details, and does nothing while an input is open. An
    action that names nothing known changes nothing.
    A click that changes the tab starts that clock at ``ctx["now"]``, as a key does.
    """
    new, effect = _action(st, action, ctx)
    return _clocked(st, new, ctx.get("now")), effect


def _action(st: UiState, action: str, ctx: dict) -> tuple[UiState, Effect]:
    if st.input is not None:
        return st, None
    if st.help:
        return replace(st, help=False), None
    if st.details:
        return replace(st, details=False), None
    kind, sep, value = action.partition(":")
    if kind == "tab":
        return (_to_tab(st, int(value)), None) if value.isdigit() and int(value) < len(TABS) else (st, None)
    if kind == "harness":
        return (replace(st, harness=value), None) if value else (st, None)
    if kind == "view":
        return (replace(st, view=value), None) if value in VIEWS else (st, None)
    if kind == "range":
        return (replace(st, range=value), None) if value in RANGES else (st, None)
    if kind == "metric":
        return (replace(st, metric=value), None) if value in METRICS else (st, None)
    if kind == "day":
        day = _day(value)
        return (replace(st, day=day), None) if day is not None else (st, None)
    if kind == "device" and sep:
        return replace(st, device="all" if st.device == value else value), None
    if kind == "chip" and value:
        return _without_chip(st, value), None
    if kind == "row" and value.isdigit() and st.tab != DASHBOARD:
        i, keys = int(value), ctx.get("keys") or ()
        if i >= ctx.get("rows", len(keys)):
            return st, None
        if st.tab == SESSIONS and i == st.sel and i < len(keys):
            return _pick_row(st, ("session", keys[i])), None
        return _select(st, i, ctx), None
    return st, None
