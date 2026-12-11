"""The tabs that list things, and the two overlays: sessions with a session's details, devices,
accounts, models, projects, help and the toast.

Each tab draws into the body: the rectangle between the filter bar and the key bar. Its rule is
on the body's first row. From 48 rows of body (a terminal of 52) a tab leaves the last five
open, as the dashboard leaves its tank.

r7 reads device first, then account. Wherever usage is grouped the device comes first, and a
total is the sum of its devices:

- The sessions tab is a table grouped by device, this machine first and the newest first inside
  a device. A device has a header line (its state, its sessions, how many are live, their
  tokens) that is no row: the selection only ever stands on a session. One device alone has
  no header line: its sessions are the list. With details open the
  table gets narrower and the details stand beside it; where the table would get too narrow,
  the details take its place. A session of another device has no resume command here.
- The devices tab is the ring of the devices' shares, a row per device with its accounts as one
  bar under it, the tokens of thirty days stacked by device, and the pulls with the time to the
  next one.
- The accounts tab is a card per device (its ring of accounts, its totals, its accounts with
  their quota windows, its days stacked by account) and under them every account across its
  devices, which is where the selection is.
- The models tab is the ring of the models' shares and the ranked list, each model with the
  devices it ran on, then one chart each for the first five to one scale.
- The projects tab is a treemap of the ten largest projects, each tile with its harness split
  along its bottom edge, and a table of all of them with the devices they were worked on.

Colour: a harness colour means that harness. An account is a step of its harness colour, a
model of a harness with several is a step of it too. Devices are steps of the neutral grey,
this machine the brightest; with one device in scope it alone is lit and the others are bg3.

What the view model does not have per model or per project is estimated from the one matrix it
does have (device x account): a model's devices are its harness's, a project's are its
harnesses' in proportion. A quota's two tones are an estimate too (``here_frac`` and
``by_device``): the lit part is one device's, the card's own or the one the table names. A
window with no tokens from that device is all "elsewhere"; where the split is not known the
bar has one tone that is neither.

Tokens that are estimated (Claude days imported from a stats file, their transcripts gone) are
part of the totals. A total that includes any starts with ``≈``: a device's tokens today, in the
range and of all time, an account's on a device and across them, a model's. In a model's chart a
column most of which is estimated is dim.

Motion: every draw function takes a ``Motion`` and is complete without one. Rules draw
themselves, rows cascade, bars and columns grow, figures count up, the row of a device a pull
just landed from is lit. The rings sweep in clockwise from 12 o'clock (``_tab_ring``), each a
mask over its kept raster.

Help dims the whole screen by one even veil and lists every key. The toast is a small box at
the bottom right; the app takes it away again after a moment.

Click targets: ``row:N`` on a session's row, an account's row, a model's row and a project's
row, ``device:ID`` on a device's row, its header in the sessions and its card, and
``help:close`` on the whole screen while help is open.

Ported from mockups/v4/r7-motion/index.html: drawSessionsTab, drawSessionDetail, drawDevicesTab,
drawAccountsTab, drawModelsTab and drawProjectsTab (lines 1596-1962), halfBar2, halfStack and
quotaTones (1454-1466), stackV and stackCol (235-275), devTone and accSeries (657-662),
helpOverlay (2478-2507); and from r6-fish: brailleBlit, lbar, squarify, drawToast. Not in the
mockup: the selected row of the devices, the accounts, the models and the projects, a session's
models where it lists made-up files, the pages of the cards, one device alone, the keys the
mockup does not have, and everything about smaller terminals.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta

from rich.cells import cell_len

from ...query import RANGE_SECONDS, fmt_approx, fmt_cost, fmt_metric, fmt_tokens, short_project
from ..cells import Buffer, rule, truncate
from ..layout import Rect
from ..model import ViewModel, quota_names
from ..modelchart import _HOW_MANY as HOW_MANY
from ..modelchart import _short as short_day
from ..modelchart import ESTIMATED_DIM, estimated_columns, peak_estimated, short_model
from ..motion import REST, Motion, unfold
from ..palette import C, harness_color, mix
from ..ring import draw_ring, pct_str
from ..side import ACCOUNT_WIDE, _half_bar2, quota_color, quota_tones, window_words     # one rule for every quota bar
from ..side import _half_bar as half_bar
from ..state import UiState
from .dashboard import unit_words

TANK_ROWS = 5           # the rows a table leaves open above the key bar
TANK_FROM = 48          # the body height from which it does: the mockup's 52 rows
DETAIL_W = 44           # the text column of a session's details
DETAIL_GAP = 4          # from the table to the details: two cells, the divider, one cell
DETAIL_ALONE_W = 60     # the widest the details get when they stand alone
BESIDE_MIN = 48         # the narrowest table that keeps the details beside it: from 100 columns
HELP_DIM = 0.66         # how far help sinks everything under it toward the ground
HELP_W = 84
MODEL_ROWS = 6          # the rows a session's details have for its models
DEVICE_STEPS = (0.0, 0.42, 0.68)    # a device's tone: how far fg1 goes toward the ground. This machine is fg1
STEPS = (None, ("fg0", 0.36), ("bg0", 0.36), ("bg0", 0.6), ("fg0", 0.62))   # the steps of one hue
RINGS = ((24.0, 25, 13), (16.0, 17, 9), (12.0, 13, 7))   # a tab's ring: outer radius (octant pixels), cells, rows
CARD_RING = (13.0, 14, 7)                                # a device card's
RING_MS = 520           # a tab's ring sweeping in
DEVICES_LINKED = "pulled every 30 s"
DEVICES_ALONE = "not linked · run mntr link"
DEVICE_PLOT_MIN = 4     # the fewest rows the stacked days are drawn in
DEVICE_PLOT_MOST = 20   # and the most
DAYS = 30               # the days the devices' chart covers
PULL_EVERY = 30         # seconds from one pull of the linked devices to the next (``app.PULL_SECONDS``, ``mntr serve``)
PULL_LINES = 8          # the pulls the log shows
CHIP_SECONDS = 3.0      # how long what a pull brought stands where the device's last pull is
CARD_MIN, CARD_MAX = 42, 86     # a device card's width
CARD_ACCOUNTS = 4       # the accounts a card lists
MODEL_CHARTS = 5        # the models that get a chart
MODEL_LIST = 10         # the models listed beside the ring at the mockup's size
TREEMAP_ROWS = 18       # the treemap's height at the mockup's size
TREEMAP_MOST = 10       # the projects it shows

VB = " ▁▂▃▄▅▆▇█"        # vertical eighths
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_BR_BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))     # a braille cell's dots, by row and column
_RANGE_WORDS = {"24h": "the last 24 hours", "7d": "the last 7 days", "30d": "the last 30 days",
                "90d": "the last 90 days", "all": "all time"}

Seg = tuple     # (text, fg) or (text, fg, bold)


# ── shared ──

def body_rows(h: int) -> int:
    """The rows a table takes of a body ``h`` rows high: all of them, or all but the tank."""
    return h - TANK_ROWS if h >= TANK_FROM else h


def device_name(vm: ViewModel, device: str | None) -> str:
    """The name of the device with this id; ``""`` is this device."""
    device = device or ""
    return next((str(d.get("name") or "") for d in vm.devices if d.get("id") == device), "") or device or "this device"


def braille_blit(buf: Buffer, x0: int, y0: int, w: int, h: int, fn: Callable[[int, int], str | None]) -> None:
    """Draw ``w`` x ``h`` cells of braille: ``fn(dx, dy)`` gives the colour of dot (dx, dy), or ``None``.

    The dots are a grid of ``2 * w`` by ``4 * h``. A cell takes the colour most of its dots
    have; a cell with no dot is left as it is.
    """
    for cy in range(h):
        for cx in range(w):
            bits = 0
            count: dict[str, int] = {}
            for r in range(4):
                for c in range(2):
                    col = fn(cx * 2 + c, cy * 4 + r)
                    if col:
                        bits |= _BR_BITS[r][c]
                        count[col] = count.get(col, 0) + 1
            if bits:
                buf.set(x0 + cx, y0 + cy, chr(0x2800 + bits), max(count, key=count.get))


def _round(v: float) -> int:
    """Round to the nearest whole number, a half going up (JavaScript's ``Math.round``)."""
    return int(v + 0.5) if v >= 0 else -int(-v + 0.5)


def _segs(buf: Buffer, x: int, y: int, segs: Sequence[Seg], bg: str | None = None, maxw: int | None = None) -> int:
    """Write the segments one after the other; with ``maxw`` the one that does not fit is cut and ends them."""
    room = 10 ** 6 if maxw is None else maxw
    for s in segs:
        if room <= 0:
            break
        text = truncate(s[0], room)
        x = buf.put(x, y, text, s[1], bg, bold=len(s) > 2 and bool(s[2]))
        room -= cell_len(text)
    return x


def _seg_len(segs: Sequence[Seg]) -> int:
    return sum(cell_len(s[0]) for s in segs)


def _centered(buf: Buffer, xc: int, y: int, text: str, fg: str, maxw: int) -> None:
    text = truncate(text, maxw)
    buf.put(xc - cell_len(text) // 2, y, text, fg)


def _lbar(buf: Buffer, x: int, y: int, w: int, frac: float, fg: str, track: str | None = None) -> None:
    """A thin bar for a list: a heavy line with a half-cell tip, on a light line in ``track`` if there is one."""
    total = min(w * 2, max(0, _round(frac * w * 2)))
    for i in range(w):
        v = min(2, max(0, total - i * 2))
        if v:
            buf.set(x + i, y, "━" if v == 2 else "╸", fg)
        elif track:
            buf.set(x + i, y, "─", track)


def _half_stack(buf: Buffer, x: int, y: int, w: int, parts: Sequence[tuple[float, str]], track: str | None = None) -> None:
    """A lower-half bar of several parts (a fraction of ``w`` and a colour each), meeting on cell edges."""
    acc, c0 = 0.0, 0
    for v, colour in parts:
        acc += v
        c1 = min(w, _round(acc * w))
        for i in range(c0, c1):
            buf.set(x + i, y, "▄", colour)
        c0 = max(c0, c1)
    if track:
        for i in range(c0, w):
            buf.set(x + i, y, "▄", track)


def _stack_cells(rows: int, parts: Sequence[tuple[float, str]]) -> list[tuple[str, str, str | None]]:
    """A stacked column from its floor up, at most ``rows`` cells: ``(character, colour, colour over it)`` each.

    ``parts`` are ``(rows, colour)``, the lowest first, to an eighth of a cell. Where two parts
    meet inside a cell the lower one is the block and the upper one the cell's background. A
    column with something in it that comes to less than an eighth is a line on the floor.
    """
    edges, acc, prev, most = [], 0.0, 0, None
    for v, colour in parts:
        if v <= 0:
            continue
        if most is None or v > most[0]:
            most = (v, colour)
        acc += v * 8
        e = min(rows * 8, _round(acc))
        if e > prev:
            edges.append((prev, e, colour))
            prev = e
    if not edges:
        return [("▁", most[1], None)] if most else []
    out: list[tuple[str, str, str | None]] = []
    for r in range((prev + 7) // 8):
        c0, c1 = r * 8, r * 8 + 8
        ps = [(min(b, c1) - max(a, c0), colour) for a, b, colour in edges if min(b, c1) > max(a, c0)]
        filled = sum(o for o, _ in ps)
        if filled < 8:
            out.append((VB[filled], max(ps, key=lambda p: p[0])[1], None))
        elif len(ps) == 1:
            out.append(("█", ps[0][1], None))
        else:
            out.append((VB[ps[0][0]], ps[0][1], max(ps[1:], key=lambda p: p[0])[1]))
    return out


def _stack_col(buf: Buffer, x: int, yb: int, cells: Sequence[tuple[str, str, str | None]], wide: int = 1) -> None:
    """Draw ``_stack_cells`` up from row ``yb``, ``wide`` columns of it side by side."""
    for r, (ch, fg, bg) in enumerate(cells):
        for c in range(wide):
            buf.set(x + c, yb - r, ch, fg, bg)


def _box(buf: Buffer, x: int, y: int, w: int, h: int, bg: str) -> None:
    """A plain box in the rule colour. For overlays only: the screens themselves use no boxes."""
    ink = C["rule"]
    buf.fill(x, y, w, h, bg)
    for i in range(x + 1, x + w - 1):
        buf.set(i, y, "─", ink, bg)
        buf.set(i, y + h - 1, "─", ink, bg)
    for j in range(y + 1, y + h - 1):
        buf.set(x, j, "│", ink, bg)
        buf.set(x + w - 1, j, "│", ink, bg)
    for cx, cy, ch in ((x, y, "╭"), (x + w - 1, y, "╮"), (x, y + h - 1, "╰"), (x + w - 1, y + h - 1, "╯")):
        buf.set(cx, cy, ch, ink, bg)


def _ago(ts: float | None, now: float) -> str:
    """How long ago, as the tables write it: ``now``, ``12m ago``, ``3h ago``, ``5d ago``."""
    if not ts:
        return "–"
    minutes = max(0.0, now - ts) / 60
    if minutes < 1:
        return "now"
    if minutes < 60:
        return f"{_round(minutes)}m ago"
    if minutes < 1440:
        return f"{_round(minutes / 60)}h ago"
    return f"{_round(minutes / 1440)}d ago"


def _ago_s(seconds: float) -> str:
    """How long ago a pull was, to the second while it is fresh: ``now``, ``29s ago``, ``2m ago``, ``3h ago``."""
    s = max(0.0, seconds)
    if s < 3:
        return "now"
    if s < 60:
        return f"{int(s)}s ago"
    if s < 3600:
        return f"{int(s // 60)}m ago"
    return f"{int(s // 3600)}h ago" if s < 86400 else f"{int(s // 86400)}d ago"


def _ran(seconds: float) -> str:
    """How long a session ran: ``42m``, ``1h 05m``, ``3h``, ``2d 4h``."""
    minutes = _round(max(0.0, seconds) / 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, rest = divmod(minutes, 60)
    if hours >= 48:
        return f"{hours // 24}d {hours % 24}h"
    return f"{hours}h {rest:02d}m" if rest else f"{hours}h"


def range_words(st: UiState, short: bool = False) -> str:
    """The range in words: ``the last 30 days``, or ``last 30 days`` where there is less room."""
    words = _RANGE_WORDS.get(st.range, st.range)
    return words.removeprefix("the ") if short else words


def _select_row(buf: Buffer, x: int, y: int, w: int) -> None:
    """The selected row of a table: on bg1, with the accent at its left."""
    buf.fill(x, y, w, 1, C["bg1"])
    buf.set(x, y, "▌", C["accent"], C["bg1"])


def _window(n: int, vis: int, sel: int) -> int:
    """The first of the ``vis`` rows shown of ``n``, so that row ``sel`` is among them."""
    return max(0, min(sel - vis + 1, n - vis)) if sel >= vis else 0


# ── devices and accounts: who is which colour, and what they are called ──

def _stepped(hue: str, i: int) -> str:
    """The ``i``-th step of one hue: the hue itself, then lighter and darker ones, going round."""
    step = STEPS[i % len(STEPS)]
    return mix(hue, C[step[0]], step[1]) if step else hue


def device_tone(i: int) -> str:
    """The grey of the ``i``-th device: this machine (the first) is the brightest. There are three
    steps; from the fourth device on the two darker ones take turns, so neighbours differ."""
    t = DEVICE_STEPS[i] if i < len(DEVICE_STEPS) else DEVICE_STEPS[1 + (i - 1) % 2]
    return mix(C["fg1"], C["bg0"], t) if t else C["fg1"]


def device_tones(vm: ViewModel, st: UiState) -> dict[str, str]:
    """Each device's colour by its id. With one device in scope it alone is lit and the others are bg3."""
    out = {}
    for i, d in enumerate(vm.devices):
        ident = d.get("id") or ""
        out[ident] = device_tone(i) if st.device == "all" else C["fg1"] if st.device == ident else C["bg3"]
    return out


def account_book(vm: ViewModel) -> dict[str, dict]:
    """What the tabs need to write an account, by its key: ``name``, ``short``, ``sub``, ``color``,
    ``harness``, ``plan`` and ``address``.

    ``name`` is its label without a note in brackets (``model.quota_names``). ``short`` is for
    where there is no room for the harness beside it: the name where a harness has several
    accounts, the harness where it has one. ``sub`` is ``harness · plan``. ``color`` is the
    harness colour, stepped for a harness's second and third account; the accounts are taken in
    the order of their keys, so an account keeps its step whatever the range. ``address`` is the
    address of an account whose label does not say it (a renamed one), else empty.
    """
    rows: dict[str, dict] = {}
    for a in vm.accounts:
        key = a["key"]
        label, email = str(a.get("label") or key), str(a.get("email") or "")
        rows[key] = {"key": key, "label": label, "plan": str(a.get("plan") or "").lower(),
                     "harness": str(a.get("harness") or key.partition(":")[0]),
                     "address": email if email and email not in label else ""}
    for d in vm.devices:
        for a in d.get("accounts") or ():
            key = a["key"]
            if key not in rows:
                rows[key] = {"key": key, "label": str(a.get("label") or key), "plan": "", "address": "",
                             "harness": str(a.get("harness") or key.partition(":")[0])}
    names = quota_names(list(rows.values()))
    count: dict[str, int] = {}
    for r in rows.values():
        count[r["harness"]] = count.get(r["harness"], 0) + 1
    seen: dict[str, int] = {}
    for key in sorted(rows):
        r = rows[key]
        harness = r["harness"]
        i = seen.get(harness, 0)
        seen[harness] = i + 1
        r["color"] = _stepped(harness_color(harness), i)
        r["name"] = names.get(key) or r["label"]
        r["short"] = r["name"] if count[harness] > 1 else harness
        r["sub"] = f"{harness} · {r['plan']}" if r["plan"] else harness
    return rows


def _account(book: dict[str, dict], key: str | None) -> dict:
    """The book's entry for ``key``, or a plain one for an account the book does not have."""
    key = str(key or "")
    a = book.get(key)
    if a is None:
        harness, _, name = key.partition(":")
        a = {"key": key, "label": name or key, "name": name or key or "–", "short": name or harness or "–",
             "sub": harness, "harness": harness, "plan": "", "address": "", "color": harness_color(harness)}
    return a


def _running(vm: ViewModel) -> dict[str, int]:
    """How many sessions are live on each device, by its id."""
    out: dict[str, int] = {}
    for s in vm.live:
        ident = s.get("device") or ""
        out[ident] = out.get(ident, 0) + 1
    return out


def _state_words(d: dict) -> tuple[str, str]:
    """A device's state and how long ago it was pulled from, out of its ``state_text``:
    ``("this machine", "live")``, ``("linked", "29s ago")``, ``("asleep", "2h ago")``. A device the
    last pull could not reach is ``unreachable``: the view model's text calls that asleep too."""
    text = str(d.get("state_text") or "")
    if not text:                                    # a device without the r7 fields: its r6 state
        return str(d.get("state") or "unreachable"), str(d.get("ago") or "–")
    if not (d.get("id") or ""):
        return text, "live"
    lost = d.get("state") == "unreachable"
    if text.startswith("pulled "):
        return ("unreachable" if lost else "linked"), text.removeprefix("pulled ")
    state, _, ago = text.partition(" · ")
    return ("unreachable" if lost else state), ago or "–"


def _chip(vm: ViewModel, ident: str) -> str:
    """What the pull that just landed from this device brought (``+340K``), for ``CHIP_SECONDS``."""
    for e in reversed(vm.pull_log):
        if e.device_id == ident:
            return f"+{fmt_tokens(e.token_delta)}" if e.token_delta > 0 and vm.now - e.at < CHIP_SECONDS else ""
    return ""


def _pulse(buf: Buffer, x: int, y: int, w: int, h: int, motion: Motion, ident: str) -> bool:
    """Light the rows of a device a pull has just landed from; the light decays in ``PULSE_MS``.
    Says whether it did, so that what is faded in over it keeps the light."""
    lit = 1.0 - motion.pull(ident)
    if lit <= 0.03:
        return False
    for j in range(y, y + h):
        under = buf.ground[j] if buf.ground is not None and 0 <= j < len(buf.ground) else C["bg0"]
        buf.fill(x, j, w, 1, mix(under, C["bg3"], lit))
    return True


def _quota_tones(used: float) -> tuple[str, str]:
    """The two tones of a quota bar: what this machine used, and what was used elsewhere.
    The first is fg1 below 75%, warn from 75% and over from 90%."""
    return quota_tones(used)[:2]


def account_windows(vm: ViewModel, a: dict, names: dict[str, str], device: str = "") -> list[dict]:
    """An account's quota windows: ``short`` and ``long`` (its name), ``used`` (percent), ``here`` and ``alone``.

    ``here`` is the share of the window that ``device`` used (``""`` is this machine): the view
    model's ``here_frac`` for this machine, its ``by_device`` for another. 0.0 is a window none of
    which came from the device, the account's tokens in the range or not. It is ``None`` where
    the split is not known: a window of unknown length, a device with no share worked out, or
    the only device there is (``alone``), which has nothing to split with.
    """
    alone = len(vm.devices) < 2
    quotas = {(q.get("account"), q.get("window")): q for q in vm.quotas}
    out = []
    for b in ((a.get("quota") or {}).get("buckets") or []):
        if isinstance(b, dict) and isinstance(b.get("remaining"), (int, float)) and b["remaining"] == b["remaining"]:
            short, long = window_words(b.get("name"))
            q = quotas.get((names.get(a["key"]), b.get("name", ""))) or {}
            here = q.get("here_frac")
            if device:                              # another device's part: only where this machine's is known too
                by = q.get("by_device")
                here = by.get(device, 0.0) if isinstance(by, dict) and isinstance(here, (int, float)) else None
            known = isinstance(here, (int, float)) and here == here and not alone
            out.append({"short": short, "long": long, "used": min(999.0, max(0.0, (1 - b["remaining"]) * 100)),
                        "here": float(here) if known else None, "alone": alone})
    return out


def _quota_bar(buf: Buffer, x: int, y: int, w: int, q: dict, p: float = 1.0) -> None:
    """One quota window as a lower-half bar ``w`` cells long.

    Where the device's part of it is known the bar has two tones: that part lit, the rest dim
    (all of it dim where the device used none). Where it is not known the bar is account-wide
    and has one tone that is neither, so it never reads as the device's own. The only device
    there is has nothing to tell apart: its bars are the one tone the dashboard's quotas have
    then (``side.quota_color``).
    """
    lit, dim = _quota_tones(q["used"])
    used = min(1.0, q["used"] / 100) * p
    if q["here"] is None:
        half_bar(buf, x, y, w, used, quota_color(q["used"]) if q.get("alone") else mix(lit, C["bg2"], ACCOUNT_WIDE),
                 C["bg2"])
    else:
        _half_bar2(buf, x, y, w, used * min(1.0, max(0.0, q["here"])), used, lit, dim, C["bg2"])


def _tab_ring(buf: Buffer, x: int, y: int, size: tuple[float, int, int], items: list, gs: str, center: tuple[str, str],
              motion: Motion, delay: float = 120, label_at: float = 300) -> None:
    """A tab's ring in its box at (x, y), sweeping in clockwise from 12 o'clock ``delay`` ms after the tab
    came in, and its centre fading in behind it. The sweep is a mask over the ring's kept raster
    (``ring.draw_ring``): no frame of it makes a raster. Still, the ring is whole at once."""
    radius, w, h = size
    said = draw_ring(buf, x, y, w, h, items, gs, center, radius=radius, progress=motion.entrance(delay, RING_MS))
    p = motion.entrance(label_at, 300)
    for sx, sy, n in said:                          # the words alone: a cell of the ring beside them is the sweep's
        buf.fade(sx, sy, n, 1, p)


def pick_ring(width: int, rows: int, least_table: tuple[int, ...] = (105, 80, 80)) -> tuple[float, int, int] | None:
    """The largest of ``RINGS`` that has ``rows`` rows and leaves a table beside it its least width;
    none under 12 pixels of radius, where the gaps eat the slices."""
    for size, least in zip(RINGS, least_table):
        if rows >= size[2] and width - size[1] - 6 >= least:
            return size
    return None


# ── sessions ──

def session_columns(x: int, w: int, beside: bool = False) -> dict[str, int]:
    """Where the columns of the sessions table go under a rule ``w`` wide that starts at ``x``.

    ``swatch``, ``harness``, ``title``, ``project``, ``account`` and ``bar`` are where a column
    starts; ``started`` and ``tokens`` are the cell a right-aligned column ends in; ``tw``,
    ``pw``, ``aw`` and ``bw`` are the widths of the title, the project, the account and the
    bar. A column that is not shown has 0 for its place and its width. ``beside`` is the
    table next to a session's details.

    At 176 and at 128 with ``beside`` these are the mockup's columns. A narrower table gives
    up, in order: width of the bar, the bar, the account, the project, the start, and last
    the harness's name, which leaves its swatch.
    """
    tight = w < 150
    g1, g2, slot, g3 = (3, 2, 22, 4) if tight else (4, 4, 24, 6)    # title-project, project-account, account and start, start-bar
    tokens = x + w - (6 if beside else 3)
    title = x + 16
    c = {"swatch": x + 3, "harness": x + 5, "title": title, "tokens": tokens,
         "tw": 0, "project": 0, "pw": 0, "account": 0, "aw": 0, "started": 0, "bar": 0, "bw": 0}

    def place(tw: int, project: bool, account: bool) -> None:
        at = title + tw
        if project:
            c["project"], c["pw"] = at + g1, 12
            at += g1 + 12
        if account:
            c["account"], c["aw"] = at + g2, slot - 9
        c["tw"] = tw

    flex = tokens - 11 - title - (g1 + 12 + g2 + slot + g3)         # the title and the bar share this
    if flex >= 38:
        tw = 40 + max(0, flex - 96) // 2 if flex >= 62 else flex - 22 if flex >= 52 else 30
        place(tw, True, True)
        c["started"] = c["account"] + slot
        c["bar"], c["bw"] = c["started"] + g3, flex - tw
        return c
    end = tokens - 9                                                # no bar: the start ends here
    for project, account in ((True, True), (True, False), (False, False)):
        tw = end - title - (g1 + 12 if project else 0) - (g2 + slot if account else g2 + 8)
        if tw >= 16:
            place(tw, project, account)
            c["started"] = end
            return c
    tw = tokens - 8 - title
    if tw < 12:                                                     # the title takes the name's place
        c["title"], c["harness"], tw = c["harness"], 0, tw + 11
    c["tw"] = max(0, tw)
    return c


def session_title(s: dict) -> str:
    """What a session is called in the list: its title, or its id."""
    return str(s.get("title") or s.get("sid") or "untitled")


def sessions_note(vm: ViewModel, st: UiState) -> str:
    """The right side of the sessions rule: ``48 · by device, newest first``, or ``3 of 48 · …`` under a search
    or a chip. With one device there is nothing to group by, and it does not say so."""
    listed = len(vm.sessions)
    matched = listed if vm.sessions_matched is None else vm.sessions_matched
    total = matched if vm.sessions_total is None else vm.sessions_total
    count = f"{matched:,} of {total:,}" if st.search or st.chips else f"{matched:,}"
    by = "by device, " if len(vm.devices) > 1 else ""
    return f"{count} · {by}" + ("newest first" if listed >= matched else f"newest {listed:,}")


def session_rows(sessions: Sequence[dict], alone: bool = False) -> list[tuple]:
    """The lines of the sessions table for sessions that are grouped by device (``model.by_device``).

    ``("head", device id, first, count)`` over each device's sessions, ``("row", i)`` for
    session ``i``, and ``("gap",)`` before every head but the first. Only a ``row`` can be
    selected: ``sel`` counts sessions, so the arrows step over heads and gaps by themselves.

    ``alone`` says this device is the only one there is. Its sessions are then the whole list,
    with no line over them: there is nothing to group by. Sessions still held from a device
    that is not linked any more keep the lines, as there are two groups to tell apart.
    """
    if alone and len({s.get("device") or "" for s in sessions}) <= 1:
        return [("row", i) for i in range(len(sessions))]
    out: list[tuple] = []
    start = 0
    n = len(sessions)
    while start < n:
        ident = sessions[start].get("device") or ""
        end = start + 1
        while end < n and (sessions[end].get("device") or "") == ident:
            end += 1
        if out:
            out.append(("gap",))
        out.append(("head", ident, start, end - start))
        out.extend(("row", i) for i in range(start, end))
        start = end
    return out


def _session_head(buf: Buffer, x: int, y: int, w: int, vm: ViewModel, st: UiState, line: tuple, live: set,
                  tones: dict[str, str], motion: Motion, delay: float) -> None:
    """A device's line over its sessions: its tone, its name and state, and at the right its sessions,
    how many are live and their tokens. It is no row; a click on it answers ``device:ID``."""
    _, ident, first, count = line
    d = next((d for d in vm.devices if (d.get("id") or "") == ident), None)
    name = str((d or {}).get("name") or ident or "this device")
    state = str((d or {}).get("state_text") or (d or {}).get("state") or "")
    ink = mix(C["rule"], C["bg0"], 0.45)
    for i in range(x, x + w):
        buf.set(i, y, "─", ink)
    group = vm.sessions[first:first + count]
    n_live = sum(1 for s in group if s.get("uid") in live)
    total = motion.roll(("sessions", ident), sum(s.get("tokens") or 0 for s in group), delay, 300)
    note: list[Seg] = [(f"{count:,} session{'' if count == 1 else 's'}", C["fg1"]),
                       (f" · {n_live} live" if n_live else "", C["fg1"]), (" · ", C["fg2"]),
                       (fmt_tokens(total), C["fg0"], True)]
    if _seg_len(note) > w - 12:
        note = note[-1:]
    nx = x + w - 3 - _seg_len(note)
    if w >= 8:
        buf.put(x + 2, y, " ")
        buf.set(x + 3, y, "█", tones.get(ident, C["fg1"]))
        left: list[Seg] = [(f" {name}", C["accent"] if st.device == ident else C["fg0"], True),
                           (f" · {state} " if state else " ", C["fg2"])]
        end = _segs(buf, x + 4, y, left, maxw=max(0, (nx - 2 if w >= 24 else x + w - 2) - (x + 4)))
        if w >= 24 and nx - 1 >= end:
            buf.put(nx - 1, y, " ")
            _segs(buf, nx, y, note)
            buf.put(nx + _seg_len(note), y, " ")
    buf.hit(x, y, w, 1, f"device:{ident}")


def draw_sessions(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, motion: Motion = REST) -> None:
    """The sessions the filters, the chips and the search let through, grouped by device, and the open details.

    The sessions come grouped (``model.by_device``): this machine first, the newest first inside
    a device. Over each device's sessions stands its line (``_session_head``). A row is the
    harness (its colour on the swatch and the bar), the title, the project, the account, when it
    started (``live`` while it runs), a bar of its tokens against the largest listed, and its
    tokens. The selected row is on bg1 with the accent at its left; the list scrolls to keep it
    in view, and a device's line is never selected. Scrolled into a device's sessions, its line
    stays on top of them. A click on a row answers ``row:N``.

    With ``motion`` the lines cascade in: a device's line is wiped in from the left, a row fades
    in and its bar grows with it.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    rows = vm.sessions
    n = len(rows)
    sel = min(max(0, st.sel), n - 1) if n else 0
    detail = vm.detail if st.detail is not None else None
    x, width = x0 + 2, w - 4
    beside = detail is not None and width - DETAIL_W - DETAIL_GAP >= BESIDE_MIN
    if detail is not None and not beside:
        draw_session_detail(buf, (x, y0, min(width, DETAIL_ALONE_W), h), detail, now=vm.now, divider=False)
        return
    if beside:
        width -= DETAIL_W + DETAIL_GAP
        draw_session_detail(buf, (x0 + w - 2 - DETAIL_W, y0, DETAIL_W, h - 1 if h >= TANK_FROM else h), detail,
                            now=vm.now)

    rule(buf, x, y0, width, "sessions", sessions_note(vm, st), p=motion.rule())
    last = y0 + body_rows(h) - 1                    # the table's last row
    hy, first = y0 + 2, y0 + 4
    if hy > last:
        return
    buf.claim(x - 1, hy, width + 2, last - hy + 1)  # a table: the water stays out of it
    c = session_columns(x, width, beside)
    dim = C["fg2"]
    if c["harness"]:
        buf.put(c["harness"], hy, "harness", dim)
    buf.put(c["title"], hy, "title", dim, maxw=c["tw"])
    if c["pw"]:
        buf.put(c["project"], hy, "project", dim)
    if c["aw"]:
        buf.put(c["account"], hy, "account", dim)
    if c["started"]:
        buf.put_right(c["started"], hy, "started", dim)
    buf.put_right(c["tokens"], hy, "tokens", dim)
    buf.fade(x, hy, width, 1, motion.entrance(60, 240))
    if not n:
        if first <= last:
            _centered(buf, x0 + w // 2, min(y0 + 17, (first + last) // 2), "no sessions match the filters", C["fg1"], width)
        return

    lines = session_rows(rows, alone=len(vm.devices) < 2)
    vis = last - first + 1
    at = next(k for k, line in enumerate(lines) if line[0] == "row" and line[1] == sel)
    top = max(0, min(at - vis // 2, len(lines) - vis))
    most = max((s.get("tokens") or 0 for s in rows), default=0) or 1
    live = {s.get("uid") for s in vm.live}
    tones = device_tones(vm, st)
    book = account_book(vm) if c["aw"] else {}
    shown = lines[top:top + max(0, vis)]
    if vis >= 3 and top and shown and shown[0][0] == "row" and shown[0][1] != sel and lines[0][0] == "head":
        shown[0] = next(line for line in reversed(lines[:top]) if line[0] == "head")    # whose sessions these are
    for k, line in enumerate(shown):
        ry = first + k
        if line[0] == "gap":
            continue
        delay = 90 + k * 9
        p = motion.entrance(delay, 240)
        if line[0] == "head":
            _session_head(buf, x, ry, width, vm, st, line, live, tones, motion, delay)
            buf.wipe(x, ry, width, 1, p)
            continue
        i = line[1]
        s = rows[i]
        on = i == sel
        bg = C["bg1"] if on else None
        ink = C["fg0"] if on else C["fg1"]
        if on:
            buf.fill(x, ry, width, 1, C["bg1"])
            buf.set(x, ry, "▌", C["accent"], C["bg1"])
        harness = s.get("harness")
        hue = harness_color(harness)
        running = s.get("uid") in live
        buf.set(c["swatch"], ry, "█", hue)
        if c["harness"]:
            buf.put(c["harness"], ry, str(harness or ""), C["fg1"], bg, maxw=10)
        buf.put(c["title"], ry, session_title(s), ink, bg, bold=on, maxw=c["tw"])
        if c["pw"]:
            buf.put(c["project"], ry, short_project(s.get("project")), dim, bg, maxw=c["pw"])
        if c["aw"]:
            buf.put(c["account"], ry, _account(book, s.get("account"))["name"], dim, bg, maxw=c["aw"])
        if c["started"]:
            if running:
                buf.put_right(c["started"], ry, "live", C["fg0"], bg, bold=True)
            else:
                buf.put_right(c["started"], ry, _ago(s.get("started") or s.get("updated"), vm.now), dim, bg)
        tokens = s.get("tokens") or 0
        if c["bw"]:                                 # the bar is the harness's: full for the live and the selected one
            _lbar(buf, c["bar"], ry, c["bw"], tokens / most * p, hue if running or on else mix(hue, C["bg0"], 0.5))
        buf.put_right(c["tokens"], ry, fmt_tokens(tokens), ink, bg, bold=on)
        buf.fade(x, ry, width, 1, p, keep_bg=True)
        buf.hit(x, ry, width, 1, f"row:{i}")


def _wrap(text: str, w: int, lines: int = 2) -> list[str]:
    """``text`` on at most ``lines`` lines of ``w`` cells, broken between words; the last one is cut with ``…``."""
    out: list[str] = []
    words = truncate(text, 10 ** 6).split()
    line = ""
    for i, word in enumerate(words):
        if line and cell_len(line) + 1 + cell_len(word) > w:
            if len(out) == lines - 1:
                return [*out, truncate(" ".join([line, *words[i:]]), w)]
            out.append(truncate(line, w))
            line = word
        else:
            line = f"{line} {word}" if line else word
    return [*out, truncate(line, w)]


def _timeline(timeline: Sequence, points: int) -> list[float]:
    """A session's tokens per hour as ``points`` heights from 0 to 1, drawn out evenly from its first hour to its last."""
    hours: dict[int, float] = {}
    for hour, tokens in timeline or ():
        try:
            hours[int(hour) // 3600] = hours.get(int(hour) // 3600, 0.0) + max(0.0, float(tokens or 0))
        except (TypeError, ValueError):
            continue
    if not hours or points < 1:
        return []
    first, last = min(hours), max(hours)
    vals = [hours.get(h, 0.0) for h in range(first, min(last, first + 24 * 400) + 1)]
    peak = max(vals) or 1.0
    out = []
    for dx in range(points):
        t = dx / max(1, points - 1) * (len(vals) - 1)
        i = int(t)
        v = vals[i] * (1 - (t - i)) + vals[min(len(vals) - 1, i + 1)] * (t - i)
        out.append(v / peak)
    return out


def draw_session_detail(buf: Buffer, rect: Rect, s: dict, *, now: float | None = None, divider: bool = True) -> None:
    """One session's details in the text column ``rect``: what it is, its tokens, its activity, its models, its resume command.

    ``s`` is the view model's ``detail``: a session with its ``models``, its ``timeline``, and
    ``device_name``, ``account_label`` and ``live`` (set while it runs). ``divider`` draws the
    line two cells left of the column, for when a table stands beside it.

    Under the title is the device it ran on, then its account, harness, project and branch.
    A session of this device shows its resume command, which ``y`` copies. One of another
    device shows where it can be resumed, and nothing of what stays on that device. A column
    too short for everything gives up, in order: the activity, models from the last, the
    tokens.
    """
    x, y, w, h = rect
    if w < 12 or h < 1:
        return
    now = time.time() if now is None else now
    if divider:
        for j in range(y, y + h):
            buf.set(x - 2, j, "│", C["rule"])
    buf.claim(x - 1, y, w + 2, h)
    harness = s.get("harness")
    live = bool(s.get("live"))
    peer = bool(s.get("device"))
    where = str(s.get("device_name") or s.get("device") or "this device")

    models = [m for m in s.get("models") or [] if isinstance(m, dict)]
    activity, tokens = True, True
    model_rows = min(max(1, len(models)), MODEL_ROWS)

    def need() -> int:
        return 7 + (4 if tokens else 0) + (8 if activity else 0) + (3 + model_rows if model_rows else 0) + 5

    while need() > h:
        if activity:
            activity = False
        elif model_rows > 1:
            model_rows -= 1
        elif model_rows:
            model_rows = 0
        elif tokens:
            tokens = False
        else:
            break
    listed = len(models) if len(models) <= model_rows else max(1, model_rows - 1) if model_rows else 0
    more = len(models) - listed if model_rows > 1 else 0            # the last row counts the models left out
    bottom = y + h

    for i, line in enumerate(_wrap(session_title(s), w)[:h]):
        buf.put(x, y + i, line, C["fg0"], bold=True)
    if y + 3 < bottom:                              # the device first, then the account
        _segs(buf, x, y + 3, [(where, C["fg0"], True), ("" if peer else " · this machine", C["fg2"])], maxw=w)
    if y + 4 < bottom:
        buf.set(x, y + 4, "█", harness_color(harness))
        project = short_project(s.get("project")) if s.get("project") else ""
        words = (str(s.get("account_label") or ""), str(harness or ""), project, str(s.get("branch") or ""))
        buf.put(x + 2, y + 4, " · ".join(p for p in words if p), C["fg1"], maxw=w - 2)
    if y + 5 < bottom:
        started, updated = s.get("started") or s.get("updated"), s.get("updated") or s.get("started")
        ran = ((now if live else updated) - started) if started and updated else 0
        _segs(buf, x, y + 5, [(f"started {_ago(started, now)} · ran {_ran(ran)} · ", C["fg2"]),
                              ("live" if live else "done", C["fg0"] if live else C["fg1"], live)], maxw=w)
    at = y + 7

    if tokens and at + 2 < bottom:
        cost = s.get("cost") or 0
        note = ("est. " if s.get("cost_source") == "estimated" else "") + fmt_cost(cost) if cost else None
        rule(buf, x, at, w, "tokens", note)
        _segs(buf, x, at + 2, [(fmt_tokens(s.get("tokens")), C["fg0"], True), (" tokens", C["fg2"])], maxw=w)
        at += 4

    if activity and at + 6 < bottom:
        rule(buf, x, at, w, "activity")
        levels = _timeline(s.get("timeline") or (), w * 2)
        if levels:
            hue = harness_color(harness)
            heights = [v * 15 for v in levels]

            def dot(dx: int, dy: int) -> str | None:
                up = 15 - dy
                lo, hi = sorted((heights[dx], heights[dx - 1] if dx else heights[dx]))
                return hue if lo - 0.8 < up < hi + 0.8 else None    # the line, joined up where it steps

            braille_blit(buf, x, at + 2, w, 4, dot)
        else:
            buf.put(x, at + 3, "no usage yet", C["fg2"], maxw=w)
        buf.put(x, at + 6, "start", C["fg2"])
        buf.put_right(x + w - 1, at + 6, "now" if live else "end", C["fg2"])
        at += 8

    if model_rows and at + 2 < bottom:
        rule(buf, x, at, w, "models")
        ry = at + 2
        if not models:
            buf.put(x, ry, "no usage yet", C["fg2"], maxw=w)
        for m in models[:listed]:
            buf.put(x, ry, short_model(m.get("model")) or "–", C["fg1"], maxw=max(0, w - 20))
            buf.put_right(x + w - 10, ry, fmt_tokens(m.get("tokens")), C["fg0"])
            buf.put_right(x + w - 1, ry, fmt_cost(m.get("cost")), C["fg2"])
            ry += 1
        if more:
            buf.put(x, ry, f"and {more} more", C["fg2"], maxw=w)
        at += max(3 + model_rows, 9 if h >= 33 else 0)              # the mockup's place for the resume command

    if at + 2 >= bottom:
        return
    rule(buf, x, at, w, "resume")
    command = None if peer else s.get("resume")
    if command:
        buf.fill(x, at + 2, w, 1, C["bg1"])
        buf.put(x + 1, at + 2, f"$ {command}", C["fg1"], C["bg1"], maxw=w - 2)
    else:                                           # another device's session is resumed there, and never from here
        buf.put(x, at + 2, f"resume on {where}" if peer else "no resume command", C["fg2"], maxw=w)
    if at + 4 < bottom:
        keys: list[Seg] = [("y", C["fg0"], True), (" copy    ", C["fg2"])] if command else []
        _segs(buf, x, at + 4, [*keys, ("esc", C["fg0"], True), (" close", C["fg2"])], maxw=w)


# ── devices ──

def devices_layout(w: int, h: int, n: int, linked: bool = True) -> dict:
    """Where the devices tab puts its parts in a body of ``w`` by ``h`` with ``n`` devices.

    Rectangles are ``(x, y, w, h)`` from the body's top left; a part that has no room is
    ``None``. ``ring`` (with ``size``, one of ``RINGS``), ``table`` (its header is its first
    row, the devices follow two rows down, ``pitch`` rows apart, ``vis`` of them), ``chart``
    (its rule is its first row) and ``pulls`` (beside the chart, when devices are linked).

    At 180 by 48 this is the mockup: the ring at the left of the table, a device every four
    rows, the chart twenty rows high from row 16 and the pulls right of it. A lower body brings
    the devices closer (a device and its accounts take two rows), then makes the chart lower,
    then leaves it out; a narrower one makes the ring smaller, then leaves it and the pulls out.
    """
    m = 2 if w >= 60 else 1
    x, width = m, w - 2 * m
    avail = body_rows(h)

    def chart_rows(pitch: int, ring_rows: int) -> tuple[int, int]:
        """The row of the chart's rule and the rows of its plot, for devices ``pitch`` rows apart."""
        end = max(5 + (n - 1) * pitch, 1 + ring_rows)       # the last row of the table and of the ring
        at = end + 2
        return at, min(DEVICE_PLOT_MOST, avail - at - 4)

    size = None
    for cand, least in zip(RINGS, (105, 80, 80)):
        if width - cand[1] - 6 >= least and avail >= 2 + cand[2] and (
                chart_rows(2, cand[2])[1] >= DEVICE_PLOT_MIN or chart_rows(2, 0)[1] < DEVICE_PLOT_MIN):
            size = cand
            break
    ring_rows = size[2] if size else 0
    pitch, chart_at, plot = 1, 0, 0
    for cand_pitch, least in ((4, 8), (3, 8), (2, DEVICE_PLOT_MIN)):
        at, rows = chart_rows(cand_pitch, ring_rows)
        if rows >= least:
            pitch, chart_at, plot = cand_pitch, at, rows
            break
    else:
        if 5 + (n - 1) * 2 < avail:                         # no chart: the devices keep their accounts if they fit
            pitch = 2
    vis = max(1, min(n, (avail - 6) // pitch + 1 if pitch > 1 else avail - 4))
    tx = x + (size[1] + 6 if size else 1)                   # the swatch; the selection's mark is a cell left of it
    rows = min((vis - 1) * pitch + (4 if pitch > 1 else 3), avail - 2)     # the header, an empty row, the devices
    out = {"x": x, "width": width, "avail": avail, "size": size, "pitch": pitch, "vis": vis,
           "ring": (x + 1, 2, size[1], size[2]) if size else None,
           "table": (tx - 1, 2, x + width - tx + 1, rows) if rows > 0 else None,
           "chart": None, "pulls": None}
    if plot:
        pulls_w = (44 if width >= 150 else 34 if width >= 112 else 0) if linked else 0
        chart_w = width - (pulls_w + 4 if pulls_w else 0)
        out["chart"] = (x, chart_at, chart_w, plot + 4)     # the rule, an empty row, the plot, the axis, its dates
        if pulls_w:
            out["pulls"] = (x + chart_w + 4, chart_at, pulls_w, avail - chart_at)
    return out


def _device_columns(tx: int, right: int) -> dict[str, int]:
    """The columns of the devices table from ``tx`` to ``right``: where each starts, or ends for a number
    (``last``, ``today``, ``range``, ``all``, ``pct``). 0: not shown. As wide as the mockup's they are
    its columns; a narrower table gives up the bar, then the system and today, then the last pull and
    the range, then the state."""
    t = right - tx + 1
    c = {"name": tx + 3, "os": 0, "state": 0, "state_w": 0, "last": 0, "today": 0, "range": 0, "all": right - 1,
         "bar": 0, "bw": 0, "pct": 0}
    if t >= 140:
        c.update(os=tx + 15, state=tx + 29, last=tx + 67, today=tx + 79, range=tx + 91, all=tx + 103, bar=tx + 107,
                 pct=right - 1)
        c["bw"] = c["pct"] - 6 - c["bar"]
    elif t >= 105:
        c.update(os=tx + 15, state=tx + 29, pct=right - 1, all=right - 9, range=right - 21, today=right - 33,
                 last=right - 45)
    elif t >= 80:
        c.update(state=tx + 16, pct=right - 1, all=right - 9, range=right - 21, last=right - 33)
    elif t >= 52:
        c.update(state=tx + 16, pct=right - 1, all=right - 8)
    if c["state"]:
        c["state_w"] = (c["last"] - 9 if c["last"] else c["all"] - 8) - c["state"]
    c["name_w"] = (c["os"] or c["state"] or c["all"] - 7) - 1 - c["name"]
    return c


def draw_devices(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, gs: str = "octant", motion: Motion = REST) -> None:
    """The devices: their shares as a ring, a row each, thirty days stacked by device, and the pulls.

    The ring and the share bars are the devices' tokens of all time, this machine first. A row
    is the device's tone, its name, its system, its state (with how many sessions run there),
    how long ago it was pulled from, its tokens today, in the range and of all time, and its
    share. Under it are its accounts in the range as one bar, with a legend. No address and no
    path is ever written. The selected row is on bg1; the device the filter is on has its name
    in the accent, and the others sink to bg3. A click on a row answers ``device:ID``.

    The chart stacks the last thirty days by device, this machine at the bottom. Beside it are
    the pulls: the time to the next one and what each of the last brought. A pull that has just
    landed lights its device's row and its line (``Motion.pull``), and for three seconds what it
    brought stands where the device's last pull is. With this device alone there are no pulls
    to list, and the rule says how to link.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    devices = vm.devices
    n = len(devices)
    linked = any(d.get("id") for d in devices)
    L = devices_layout(w, h, n, linked)
    x, width = x0 + L["x"], L["width"]
    asleep = sum(1 for d in devices if d.get("id") and _state_words(d)[0] not in ("linked", "synced"))
    if linked:
        note = f"{n} linked over the tailnet · {DEVICES_LINKED} · " if width >= 100 else f"{DEVICES_LINKED} · "
        right_note = note + (f"{asleep} asleep" if asleep else "in sync")
    else:
        right_note = DEVICES_ALONE
    rule(buf, x, y0, width, "devices", right_note, p=motion.rule())
    last = y0 + L["avail"] - 1
    hy, first = y0 + 2, y0 + 4
    if hy > last or not n:
        return
    tones = device_tones(vm, st)
    alls = [(d.get("totals") or {}).get("all", d.get("tokens") or 0) or 0 for d in devices]
    whole = sum(alls) or 1

    if L["ring"]:
        rx, ry_, rw, rh = L["ring"]
        focus = next((i for i, d in enumerate(devices) if (d.get("id") or "") == st.device), 0)
        items = [(str(d.get("name") or ""), alls[i], tones[d.get("id") or ""]) for i, d in enumerate(devices)]
        share = motion.roll("devices-share", alls[focus] / whole, 300, 420)
        _tab_ring(buf, x0 + rx, y0 + ry_, L["size"], items, gs,
                  (pct_str(share), str(devices[focus].get("name") or "")), motion)

    # the table
    tx, right = x0 + L["table"][0] + 1, x + width - 1
    c = _device_columns(tx, right)
    dim = C["fg2"]
    buf.put(c["name"], hy, "device", dim, maxw=max(0, c["name_w"]))
    if c["os"]:
        buf.put(c["os"], hy, "system", dim)
    if c["state_w"] >= 5:
        buf.put(c["state"], hy, "state", dim)
    if c["last"]:
        buf.put_right(c["last"], hy, "last pull", dim)
    if c["today"]:
        buf.put_right(c["today"], hy, "today", dim)
    if c["range"]:
        buf.put_right(c["range"], hy, "range" if st.range == "all" else st.range, dim)
    buf.put_right(c["all"], hy, "all time", dim)
    if c["bar"]:
        buf.put(c["bar"], hy, "share of all devices", dim, maxw=c["bw"] + 6)
    elif c["pct"]:
        buf.put_right(c["pct"], hy, "share", dim)
    buf.fade(tx, hy, right - tx + 1, 1, motion.entrance(100, 240))

    pitch, vis = L["pitch"], L["vis"]
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)
    most = max(alls) or 1
    running = _running(vm)
    book = account_book(vm)
    span = right - tx + 2                           # a row, from the cell left of its swatch
    for k, d in enumerate(devices[top:top + vis]):
        i, ry = top + k, first + k * pitch
        if ry > last:
            break
        ident = d.get("id") or ""
        tone = tones[ident]
        delay = 160 + k * 80
        p = motion.entrance(delay, 380)
        two = pitch > 1 and ry + 1 <= last
        lit = _pulse(buf, tx - 1, ry, span, 2 if two else 1, motion, ident)
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, tx - 1, ry, span)
        buf.set(tx, ry, "█", tone, bg)
        buf.set(tx + 1, ry, "█", tone, bg)
        buf.put(c["name"], ry, str(d.get("name") or ident or "this device"),
                C["accent"] if st.device == ident else C["fg0"], bg, bold=True, maxw=max(0, c["name_w"]))
        if c["os"]:
            buf.put(c["os"], ry, str(d.get("os") or ""), dim, bg, maxw=c["state"] - 1 - c["os"])
        state, ago = _state_words(d)
        if c["state_w"] >= 5:
            run = running.get(ident, 0)
            buf.put(c["state"], ry, state + (f" · {run} running" if run else ""),
                    C["warn"] if state == "unreachable" else C["fg1"], bg, maxw=c["state_w"])
        if c["last"]:
            chip = _chip(vm, ident)
            if chip:
                buf.put_right(c["last"], ry, f"now {chip}", C["fg0"], bg, bold=True)
            else:
                buf.put_right(c["last"], ry, ago, dim, bg)
        totals = d.get("totals") or {}
        est = d.get("estimates") or {}              # how much of each total is estimated: it then starts with ≈
        if c["today"]:
            buf.put_right(c["today"], ry, fmt_approx(motion.roll(("device-today", ident), totals.get("today", 0), delay, 380),
                                                     est.get("today")), C["fg1"], bg)
        if c["range"]:
            buf.put_right(c["range"], ry, fmt_approx(motion.roll(("device-range", ident), totals.get("range", 0), delay, 380),
                                                     est.get("range")), C["fg1"], bg)
        buf.put_right(c["all"], ry, fmt_approx(motion.roll(("device-all", ident), alls[i], delay, 380),
                                               est.get("all", d.get("estimated_all"))), C["fg0"], bg, bold=True)
        if c["bw"] > 0:
            _lbar(buf, c["bar"], ry, c["bw"], alls[i] / most * p, tone, C["bg2"])
        if c["pct"]:
            buf.put_right(c["pct"], ry, pct_str(alls[i] / whole), C["fg1"], bg)
        if two:                                     # under it: its accounts in the range, as one bar and a legend
            accounts = [a for a in d.get("accounts") or () if (a.get("tokens") or 0) > 0]
            in_range = sum(a["tokens"] for a in accounts) or 1
            room = right - c["name"] + 1
            if accounts:
                bar_w = min(40, max(8, room // 3))
                _half_stack(buf, c["name"], ry + 1, bar_w,
                            [(a["tokens"] / in_range * p, _account(book, a["key"])["color"]) for a in accounts], C["bg2"])
                lx = c["name"] + bar_w + 3
                for a in accounts:
                    entry = _account(book, a["key"])
                    share = pct_str(a["tokens"] / in_range)
                    if lx + 2 + cell_len(entry["short"]) + 1 + len(share) > right:
                        break
                    buf.set(lx, ry + 1, "█", entry["color"])
                    lx = buf.put(lx + 2, ry + 1, entry["short"], C["fg1"])
                    lx = buf.put(lx + 1, ry + 1, share, dim) + 3
            else:
                words = "no usage in " + range_words(st) if st.harness == "all" else f"no {st.harness} account on this device"
                buf.put(c["name"], ry + 1, words, dim, maxw=room)
        buf.fade(tx - 1, ry, span, 2 if two else 1, p, keep_bg=lit)
        buf.hit(tx - 1, ry, span, 2 if two else 1, f"device:{ident}")
    buf.claim(x0 + L["table"][0], hy, L["table"][2], min(L["table"][3], last - hy + 1))

    if L["chart"]:
        cx, cy, cw, _ = L["chart"]
        _device_days(buf, x0 + cx, y0 + cy, cw, L["chart"][3] - 4, vm, st, tones, motion)
    if L["pulls"]:
        px, py, pw, ph = L["pulls"]
        _pulls(buf, x0 + px, y0 + py, pw, min(ph, last - (y0 + py) + 1), vm, tones, motion)


def _device_days(buf: Buffer, x: int, y: int, w: int, plot_h: int, vm: ViewModel, st: UiState, tones: dict[str, str],
                 motion: Motion) -> None:
    """Tokens per day over the last thirty days, stacked by device in the devices' tones, this machine
    at the bottom. The rule at (x, y) names the devices; the columns rise one after another."""
    devices = vm.devices
    days = min(DAYS, max((len(d.get("daily") or ()) for d in devices), default=0))
    px, room = x + 2, w - 4
    slot = min(4, room // max(1, days))
    legend: list[Seg] = []
    for d in devices:
        ident = d.get("id") or ""
        legend += [("█ ", tones[ident]), (str(d.get("name") or ident) + "   ", C["accent"] if st.device == ident else C["fg2"])]
    words = f"last {days} days"
    title = "tokens per day by device"
    fits = _seg_len(legend) + len(words) <= w - len(title) - 12
    rule(buf, x, y, w, title, [*legend, (words, C["fg2"])] if fits else words, p=motion.rule())
    if days < 1 or slot < 1:
        return
    bar = slot - 1 if slot > 1 else 1
    plot_top, base = y + 2, y + 1 + plot_h
    series = [list((d.get("daily") or ())[-days:]) for d in devices]
    totals = [sum(s[i] or 0 for s in series) for i in range(days)]
    scale = plot_h / (max(totals) * 1.04) if max(totals) > 0 else 0.0
    inks = [tones[d.get("id") or ""] for d in devices]
    today = datetime.fromtimestamp(vm.now).date()
    every = 7 if slot * 7 >= 9 else 14
    for i in range(days):
        g = motion.entrance(240 + i * 12, 400)
        bx = px + i * slot
        _stack_col(buf, bx, base, _stack_cells(plot_h, [((s[i] or 0) * scale * g, ink) for s, ink in zip(series, inks)]), bar)
        back = days - 1 - i
        if back % every == 0:
            label = "today" if not back else short_day(today - timedelta(days=back))
            _centered(buf, bx + bar // 2 + cell_len(label) % 2, base + 2, label, C["accent"] if not back else C["fg2"], room)
    for i in range(px, px + days * slot - (1 if slot > 1 else 0)):
        buf.set(i, base + 1, "─", C["rule"])
    buf.claim(x - 1, plot_top, w + 2, plot_h + 3)


def next_pull(vm: ViewModel) -> int | None:
    """Seconds to the next pull of the linked devices, from the last one this app saw; ``None`` when
    that is unknown or overdue (no device is linked, or something else does the pulling)."""
    seen = [e.at for e in vm.pull_log] + [d.get("last_pull") or 0 for d in vm.devices if d.get("id")]
    newest = max(seen, default=0)
    left = PULL_EVERY - (vm.now - newest)
    return math.ceil(left) if newest and 0 < left <= PULL_EVERY else None


def _pulls(buf: Buffer, x: int, y: int, w: int, h: int, vm: ViewModel, tones: dict[str, str], motion: Motion) -> None:
    """The pulls, in a column ``w`` wide and ``h`` rows high: the time to the next one, then what each of
    the last brought, the newest first, then what to know about a device that is asleep.

    A pull that brought nothing says ``no change``. Before this app has pulled, the linked
    devices' last pulls stand in for the log.
    """
    rule(buf, x, y, w, "pulls", [("p", C["fg0"], True), (" pull now", C["fg2"])], p=motion.rule())
    bottom = y + h
    top = y + 2
    if top >= bottom:
        return
    left = next_pull(vm)
    if left is None:
        buf.put(x, top, DEVICES_LINKED, C["fg2"], maxw=w)
    else:
        _segs(buf, x, top, [("next pull in ", C["fg2"]), (f"{left} s", C["fg1"])], maxw=w)
    names = {(d.get("id") or ""): str(d.get("name") or d.get("id") or "") for d in vm.devices}
    ry = top + 2
    events = list(reversed(vm.pull_log))[:PULL_LINES]
    seen: set[str] = set()
    for i, e in enumerate(events):
        if ry >= bottom:
            break
        ago = vm.now - e.at
        if e.device_id not in seen:                 # the newest line of a device is lit with its row
            seen.add(e.device_id)
            _pulse(buf, x, ry, w, 1, motion, e.device_id)
        buf.put_right(x + 6, ry, _ago_s(ago).removesuffix(" ago"), C["fg2"])
        buf.set(x + 9, ry, "█", tones.get(e.device_id, C["fg2"]))
        buf.put(x + 11, ry, names.get(e.device_id, e.device_id), C["fg1"], maxw=10)
        if e.token_delta > 0:
            fresh = i == 0 and ago < CHIP_SECONDS
            buf.put(x + 22, ry, f"+{fmt_tokens(e.token_delta)}", C["fg0"] if fresh else C["fg1"], bold=fresh, maxw=w - 22)
        else:
            buf.put(x + 22, ry, "no change", C["fg2"], maxw=w - 22)
        ry += 1
    if not events:                                  # nothing pulled by this app yet: where each device stands
        for d in vm.devices:
            if not d.get("id") or ry >= bottom:
                continue
            buf.put_right(x + 6, ry, truncate(_state_words(d)[1].removesuffix(" ago"), 7), C["fg2"])
            buf.set(x + 9, ry, "█", tones.get(d["id"], C["fg2"]))
            buf.put(x + 11, ry, names.get(d["id"], d["id"]), C["fg1"], maxw=10)
            buf.put(x + 22, ry, "last pull", C["fg2"], maxw=w - 22)
            ry += 1
    notes = []
    for d in vm.devices:
        state, ago = _state_words(d)
        if d.get("id") and state not in ("linked", "synced"):
            notes.append(f"{d.get('name') or d['id']} is {state}: its numbers are from its last pull"
                         + (f", {ago}." if ago != "–" else "."))
    notes = notes[:2] + ["Devices are pulled over the tailnet, your own machines only."]
    ry += 1
    for note in notes:
        lines = _wrap(note, w, 3)
        if ry + len(lines) > bottom:
            break
        for line in lines:
            buf.put(x, ry, line, C["fg2"])
            ry += 1
        ry += 1
    buf.claim(x, top - 1, w, max(0, min(bottom, ry) - top + 1))
    buf.fade(x, top, w, bottom - top, motion.entrance(300, 320), keep_bg=True)


# ── accounts ──

def accounts_plan(w: int, h: int, devices: int, accounts: int) -> dict:
    """How the accounts tab lays a card per device and the table of the accounts out in a body of ``w`` by ``h``.

    ``cols`` cards, each ``cw`` wide and ``card`` rows high, ``cw + gap`` cells apart from
    ``margin``. A card lists ``k`` accounts ``pitch`` rows apart and has its days under them if
    ``chart``. ``side`` is ``(x, w)`` of the days when they stand beside the card instead: with
    one device, where there is room. ``table`` is ``(row of its rule, accounts it lists)``, or
    ``None`` with no room for it. ``note`` is the row of the line that says which devices are
    shown, or ``None`` when all are. Rows and columns are from the body's top left.

    At 180 by 48 with three devices this is the mockup: cards at columns 3, 62 and 121, 31 rows
    high, and the table from row 32. A lower body gives up, in order: the days in the cards,
    the empty row between a card's accounts, two of the four accounts, then the table.
    """
    margin = 3 if w >= 60 else 1
    gap = 3
    inner = w - 2 * margin
    avail = body_rows(h)
    cols = 1
    for c in (3, 2):
        if devices >= c and (inner - gap * (c - 1)) // c >= CARD_MIN:
            cols = c
            break
    cw = max(8, min(CARD_MAX, (inner - gap * (cols - 1)) // cols))
    side = None
    if devices <= 1:
        cw = max(8, min(56, inner))
        if inner - cw - 4 >= 40:
            side = (margin + cw + 4, inner - cw - 4)
    paged = devices > cols
    rows = avail - (2 if paged else 0)
    card, k, pitch, chart, table = max(0, rows), 0, 2, False, None
    for card_h, card_k, card_pitch, days in ((31, 4, 3, True), (24, 4, 3, False), (20, 4, 2, False), (16, 2, 2, False)):
        if days and side:
            continue
        t = rows - card_h - 4
        if accounts and t >= min(accounts, 2):
            card, k, pitch, chart, table = card_h, card_k, card_pitch, days, (card_h + 1, min(accounts, t))
            break
    else:                                           # no room for the table: the cards alone
        if rows >= 31 and not side:
            card, k, pitch, chart = 31, 4, 3, True
        elif rows >= 24:
            card, k, pitch = 24, 4, 3
        elif rows >= 14:
            k = min(CARD_ACCOUNTS, (rows - 12) // 2)
            card = 12 + 2 * k
    return {"margin": margin, "gap": gap, "cols": cols, "cw": cw, "card": card, "k": k, "pitch": pitch, "chart": chart,
            "side": side, "table": table, "note": avail - 1 if paged and avail >= 3 else None, "avail": avail}


def _days_of(vm: ViewModel, st: UiState) -> list[date]:
    """The days the cards' charts cover, to today: the range's, or from the first day any device has
    tokens on where the range has no start (``all``, or one day picked)."""
    today = datetime.fromtimestamp(vm.now).date()
    if st.range in RANGE_SECONDS:
        first = datetime.fromtimestamp(vm.now - RANGE_SECONDS[st.range]).date()
    else:
        first = min((day for per in vm.account_daily.values() for day in per), default=None)
    if first is None or first > today:
        return []
    return [first + timedelta(days=i) for i in range((today - first).days + 1)]


def _account_days(buf: Buffer, x: int, base: int, w: int, rows: int, vals: Sequence[Sequence[float]],
                  inks: Sequence[str], p: float = 1.0) -> None:
    """Tokens per day as columns stacked by account, ``w`` cells wide and ``rows`` high up from row
    ``base``, the first account at the bottom. ``vals`` is a row of the accounts' tokens per day.
    The days are drawn out evenly over the width; with more days than columns a column shows the
    largest of the days it covers. At progress ``p`` the columns have risen that far, the left first."""
    n = len(vals)
    if n < 1 or w < 1 or rows < 1:
        return
    peak = max((sum(v) for v in vals), default=0) or 1
    scale = (rows - 0.1) / peak
    for c in range(w):
        if n > w:
            day = max(vals[c * n // w:max(c * n // w + 1, (c + 1) * n // w)], key=sum)
        elif n == 1:
            day = vals[0]
        else:
            t = c / max(1, w - 1) * (n - 1)
            i0 = int(t)
            i1, fr = min(n - 1, i0 + 1), t - i0
            day = [a * (1 - fr) + b * fr for a, b in zip(vals[i0], vals[i1])]
        g = 1.0 if p >= 1.0 else min(1.0, max(0.0, p * 1.35 - c / w * 0.35))
        _stack_col(buf, x + c, base, _stack_cells(rows, [(v * scale * g, ink) for v, ink in zip(day, inks)]))


def _device_card(buf: Buffer, x: int, y: int, g: dict, d: dict, vm: ViewModel, st: UiState, gs: str, book: dict,
                 ctx: dict, motion: Motion, t0: float, bottom: int) -> None:
    """One device's card at (x, y): its rule, the ring of its accounts, its totals, its accounts with their
    quota windows, and its days stacked by account.

    ``ctx`` is what the cards share: ``whole`` (every device's tokens of all time), ``running``,
    ``windows`` (by device, an account's quota windows with that device's part), ``index`` (its row in the tab),
    ``days``, ``selected`` (the selected account's key) and ``alone`` (the card has no table
    under it, so its accounts are the rows to click).
    """
    cw = g["cw"]
    ident = d.get("id") or ""
    name = str(d.get("name") or ident or "this device")
    scoped = st.device == ident
    rule(buf, x, y, cw, name, ("this machine · " if d.get("is_self", not ident) else "") + str(d.get("os") or ""))
    if cw >= 7:                                     # the device's name is the card's title: fg0, or the accent in scope
        buf.put(x + 3, y, name, C["accent"] if scoped else C["fg0"], bold=True, maxw=cw - 6)
    buf.wipe(x, y, cw, 1, motion.rule())
    buf.hit(x, y, cw, 1, f"device:{ident}")
    buf.claim(x, y + 1, cw, max(0, min(g["card"] - 1, bottom - y - 1)))
    dim = C["fg2"]

    def free(row: int) -> bool:
        return row < bottom and row < y + g["card"]

    accounts = [a for a in d.get("accounts") or () if (a.get("tokens") or 0) > 0]
    totals = d.get("totals") or {}
    in_range = sum(a["tokens"] for a in accounts)
    if not accounts and not totals.get("all"):
        if free(y + 2):
            words = "no usage on this device yet" if st.harness == "all" else f"no {st.harness} account on this device"
            buf.put(x, y + 2, words, dim, maxw=cw)
            buf.fade(x, y + 2, cw, 1, motion.entrance(t0, 300))
        return

    # the ring: this device's accounts by their tokens in the range, and beside it the device's totals
    radius, rw, rh = CARD_RING
    sx = x
    if cw >= CARD_MIN and free(y + 1 + rh):
        items = [(a["key"], a["tokens"], _account(book, a["key"])["color"]) for a in accounts]
        share = motion.roll(("card-share", ident), accounts[0]["tokens"] / in_range if in_range else 0.0, t0 + 200, 400)
        _tab_ring(buf, x + 1, y + 2, CARD_RING, items, gs, (pct_str(share) if accounts else "", ""), motion, t0, t0 + 200)
        sx = x + 19
    room = x + cw - sx
    wide = room >= 33
    run = ctx["running"].get(ident, 0)
    stats = [(y + 2, totals.get("all", 0), "tokens, all time", True, "all"),
             (y + 5, totals.get("range", in_range), "in " + range_words(st, not wide), True, "range"),
             (y + 6, totals.get("today", 0), "today", False, "today")]
    est = d.get("estimates") or {}
    for row, value, words, lead, key in stats:
        if free(row):                               # a ≈ stands left of the figures' column: they stay in line
            buf.put_right(sx + 4, row, fmt_approx(motion.roll(("card", ident, key), value, t0, 500), est.get(key)),
                          C["fg0"] if lead else C["fg1"], bold=lead)
            buf.put(sx + 6, row, words, dim, maxw=room - 6)
    if free(y + 3) and len(vm.devices) > 1:
        buf.put_right(sx + 4, y + 3, pct_str((totals.get("all", 0) or 0) / ctx["whole"]), C["fg1"])
        buf.put(sx + 6, y + 3, "of all linked devices" if wide else "of all devices", dim, maxw=room - 6)
    if free(y + 8):
        state = str(d.get("state_text") or d.get("state") or "")
        chip = _chip(vm, ident)
        running = f"{run} running" if run else "nothing running"
        if not wide:
            segs: list[Seg] = [(running, C["fg1"])] if run or not state else [(state, dim)]
        elif chip:
            segs = [(running, C["fg1"] if run else dim), (" · ", dim), (f"pulled now {chip}", C["fg0"], True)]
        else:
            segs = [(running, C["fg1"] if run else dim), (" · " if state else "", dim), (state, dim)]
        _segs(buf, sx, y + 8, segs, maxw=room)
    buf.fade(sx - 1, y + 2, room + 1, 7, motion.entrance(t0 + 60, 320))

    # its accounts: tokens in the range, and each account's quota windows
    if g["k"] < 1 or not free(y + 10):
        return
    shown = accounts[:g["k"]]
    title = f"accounts on {name}" + (f" · {len(shown)} of {len(accounts)}" if len(accounts) > len(shown) else "")
    short = range_words(st, True)
    buf.put(x, y + 10, title, dim, maxw=cw - len(short) - 2 if cw >= 40 else cw)
    if cw >= 40:
        buf.put_right(x + cw - 1, y + 10, short, dim)
    buf.fade(x, y + 10, cw, 1, motion.entrance(t0 + 100, 300))
    named = cw >= 50                                # room for the harness and plan beside the name
    bar_x = x + (29 if named else 14)
    bar_w = cw - (42 if named else 28)
    slot = min(23, (cw - 3) // 2)
    most = shown[0]["tokens"] if shown else 1
    if not shown and free(y + 12):
        buf.put(x, y + 12, "no usage in " + range_words(st), dim, maxw=cw)
    for j, a in enumerate(shown):
        ry = y + 12 + j * g["pitch"]
        if not free(ry):
            break
        entry = _account(book, a["key"])
        delay = t0 + 140 + j * 60
        p = motion.entrance(delay, 380)
        on = ctx["selected"] == a["key"]
        if on and ctx["alone"]:
            _select_row(buf, x - 1, ry, cw + 1)
        bg = C["bg1"] if on and ctx["alone"] else None
        buf.set(x, ry, "█", entry["color"], bg)
        buf.set(x + 1, ry, "█", entry["color"], bg)
        buf.put(x + 3, ry, entry["name"], C["accent"] if on else C["fg0"] if j == 0 else C["fg1"], bg, bold=on or j == 0,
                maxw=9 if cw >= 28 else max(0, cw - 12))
        if named:
            buf.put(x + 13, ry, entry["sub"], dim, bg, maxw=15)
        if bar_w >= 4:
            _lbar(buf, bar_x, ry, bar_w, a["tokens"] / most * p, entry["color"], C["bg2"])
        if cw >= 28:
            buf.put_right(x + cw - 7, ry, fmt_approx(motion.roll(("card-account", ident, a["key"]), a["tokens"], delay, 380),
                                                     a.get("estimated")), C["fg0"], bg)
            buf.put_right(x + cw - 1, ry, pct_str(a["tokens"] / in_range if in_range else 0), dim, bg)
        else:
            buf.put_right(x + cw - 1, ry, fmt_approx(a["tokens"], a.get("estimated")), C["fg0"], bg)
        if g["pitch"] > 1 and free(ry + 1):
            windows = (ctx["windows"].get(ident) or {}).get(a["key"]) or []     # lit: this card's device's part
            if not windows:
                words = "no quota · billed per token" if entry["plan"] in ("", "api") else "no quota window reported"
                buf.put(x + 3, ry + 1, words, dim, maxw=cw - 3)
            for i, q in enumerate(windows[:max(1, (cw - 3) // max(1, slot))] if slot >= 12 else ()):
                qx = x + 3 + i * slot
                qw = min(11, slot - 9)
                buf.put(qx, ry + 1, q["short"], dim, maxw=3)
                _quota_bar(buf, qx + 4, ry + 1, qw, q, p)
                buf.put_right(qx + 8 + qw, ry + 1, f"{_round(q['used'] * p)}%", C["fg1"])
        buf.fade(x, ry, cw, 2 if g["pitch"] > 1 else 1, p, keep_bg=bool(bg))
        if a["key"] in ctx["index"]:
            buf.hit(x, ry, cw, min(2, g["pitch"]), f"row:{ctx['index'][a['key']]}")

    # tokens per day, stacked by account, the biggest at the bottom
    days = ctx["days"]
    if not days or not accounts:
        return
    per_day = vm.account_daily.get(ident) or {}
    vals = [[(per_day.get(day) or {}).get(a["key"], 0) for a in accounts] for day in days]
    inks = [_account(book, a["key"])["color"] for a in accounts]
    first_day = short_day(days[0])
    if g["chart"]:
        cy = y + 12 + g["k"] * g["pitch"] + 1
        if not free(cy + 5):
            return
        buf.put(x, cy, "tokens per day", dim, maxw=cw)
        if cw >= 30:
            buf.put_right(x + cw - 1, cy, "by account", dim)
        _account_days(buf, x, cy + 4, cw, 4, vals, inks, motion.entrance(t0 + 260, 440))
        buf.put(x, cy + 5, first_day, dim)
        buf.put_right(x + cw - 1, cy + 5, "today", C["accent"])
        buf.fade(x, cy, cw, 1, motion.entrance(t0 + 240, 300))
        buf.fade(x, cy + 5, cw, 1, motion.entrance(t0 + 240, 300))
    elif g["side"] and g["card"] >= 9:              # one device: its days stand beside the card, as high as it
        sx0, sw = ctx["x0"] + g["side"][0], g["side"][1]
        rows = min(g["card"], bottom - y) - 4
        if rows < 3:
            return
        rule(buf, sx0, y, sw, "tokens per day", f"by account · {short}", p=motion.rule())
        _account_days(buf, sx0, y + 1 + rows, sw, rows, vals, inks, motion.entrance(t0 + 260, 440))
        buf.put(sx0, y + 2 + rows, first_day, dim)
        buf.put_right(sx0 + sw - 1, y + 2 + rows, "today", C["accent"])
        buf.claim(sx0, y + 1, sw, rows + 2)


def _account_columns(x: int, width: int, devices: int) -> dict:
    """The columns of the accounts table in a rule ``width`` wide from ``x``, with a column per device for
    ``devices`` of them: where each starts, or ends for a number (``all`` and ``dev``). 0 or empty: not
    shown. A narrower table gives up, in order: the bar, the plan, the second quota window, the
    devices' columns, the first quota window."""
    right = x + width - 1
    room = width - 31                               # less the name, the sum and the margin
    c = {"name": x + 4, "plan": 0, "bar": 0, "bw": 0, "dev": [], "all": right - 2, "q": []}
    quotas = 1 if room >= 23 else 0
    room -= 23 * quotas
    cols = devices if devices > 1 and room >= 12 * devices else 0
    room -= 12 * cols
    if quotas and room >= 21:
        quotas, room = 2, room - 21
    plan = room >= 17
    room -= 17 if plan else 0
    if quotas:
        c["q"] = [right - 19 - 21 * (quotas - 1 - i) for i in range(quotas)]
        c["all"] = c["q"][0] - 6
    c["dev"] = [c["all"] - 15 - 12 * (cols - 1 - j) for j in range(cols)]
    if plan:
        c["plan"] = x + 14
    if room >= 14:
        c["bar"], c["bw"] = (x + 31 if plan else x + 15), min(44, room - 4)
    c["name_w"] = (c["plan"] or c["bar"] or (c["dev"][0] - 11 if c["dev"] else c["all"] - 7)) - 1 - c["name"]
    return c


def _accounts_table(buf: Buffer, x: int, y: int, width: int, rows: int, vm: ViewModel, st: UiState, book: dict,
                    ctx: dict, tones: dict[str, str], motion: Motion) -> None:
    """Every account across its devices, from its rule at (x, y): the account, its harness and plan (or
    its address, where it was renamed), its tokens in the range by device as one bar and a column each,
    their sum, and its quota windows. With one device the bar is one tone and there are no columns.
    The selected account is on bg1; a click answers ``row:N``."""
    devices = vm.devices
    many = len(devices) > 1
    accounts = vm.accounts
    n = len(accounts)
    shown = [d for d in devices][:3]
    c = _account_columns(x, width, len(shown) if many else 0)
    focus = ctx["focus"]                            # the device the table's quota bars light: the one in scope
    this = next((str(d.get("name") or focus) for d in devices if (d.get("id") or "") == focus), "this machine")
    mine = [q for qs in ctx["columns"].values() for q in qs if q]
    legend: list[Seg] = []
    if many and any(q["here"] is not None for q in mine):
        lit, dim_tone = _quota_tones(0)
        legend = [("▄ ", lit), (f"from {this}   ", C["fg2"]), ("▄ ", dim_tone), ("from elsewhere", C["fg2"])]
        if any(q["here"] is None for q in mine):    # a bar with no split among them: what its tone is
            legend += [("   ▄ ", mix(lit, C["bg2"], ACCOUNT_WIDE)), ("account-wide", C["fg2"])]
        more = "   a quota counts every device on the account, linked or not"
        if _seg_len(legend) + len(more) <= width - 46:
            legend.append((more, C["fg2"]))
        elif _seg_len(legend) > width - 46:
            legend = []
    title = "every account, across its devices" if many else "every account"
    rule(buf, x, y, width, title, legend or (None if many else range_words(st, True)), p=motion.rule())
    hy = y + 2
    dim = C["fg2"]
    buf.put(x + 1, hy, "account", dim)
    if c["bar"] and many:
        buf.put(c["bar"], hy, "by device", dim, maxw=c["bw"])
    for j, xr in enumerate(c["dev"]):
        ident = shown[j].get("id") or ""
        label = truncate(str(shown[j].get("name") or ident), 9)
        at = buf.put_right(xr, hy, label, C["accent"] if st.device == ident else dim)
        buf.set(at - 2, hy, "█", tones[ident])
    buf.put_right(c["all"], hy, "all linked" if many else "tokens", dim)
    heads = []
    for i, qx in enumerate(c["q"]):                 # a column is named after the window most accounts have in it
        names = [qs[i]["long"] for qs in ctx["columns"].values() if i < len(qs) and qs[i]]
        heads.append(max(set(names), key=names.count) if names else "")
        buf.put(qx, hy, heads[-1], dim, maxw=20)
    buf.fade(x, hy, width, 1, motion.entrance(420, 300))

    by: dict[tuple[str, str], int] = {}
    est: dict[tuple[str, str], int] = {}            # what of them is estimated: a figure with any starts with ≈
    for m in vm.matrix:
        by[(m.account, m.device_id)] = by.get((m.account, m.device_id), 0) + m.tokens
        est[(m.account, m.device_id)] = est.get((m.account, m.device_id), 0) + m.estimated
    sums = {a["key"]: sum(by.get((a["key"], d.get("id") or ""), 0) for d in devices) for a in accounts}
    est_sums = {a["key"]: sum(est.get((a["key"], d.get("id") or ""), 0) for d in devices) for a in accounts}
    most = max(sums.values(), default=0) or 1
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, rows, sel)
    for k, a in enumerate(accounts[top:top + rows]):
        i, ry = top + k, y + 3 + k
        key = a["key"]
        entry = _account(book, key)
        delay = 440 + k * 45
        p = motion.entrance(delay, 380)
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, x, ry, width)
        buf.set(x + 1, ry, "█", entry["color"], bg)
        buf.set(x + 2, ry, "█", entry["color"], bg)
        buf.put(c["name"], ry, entry["name"], C["accent"] if on else C["fg0"] if i < 3 else C["fg1"], bg,
                bold=on or i < 3, maxw=max(0, c["name_w"]))
        if c["plan"]:                               # a renamed account keeps its address in sight
            buf.put(c["plan"], ry, entry["address"] or entry["sub"], dim, bg, maxw=16)
        if c["bw"] > 0:
            _half_stack(buf, c["bar"], ry, c["bw"],
                        [(by.get((key, d.get("id") or ""), 0) / most * p, tones[d.get("id") or ""]) for d in devices])
        for j, xr in enumerate(c["dev"]):
            ident = shown[j].get("id") or ""
            v = by.get((key, ident), 0)
            if v > 0:
                buf.put_right(xr, ry, fmt_approx(motion.roll(("account-device", key, ident), v, delay, 380),
                                                 est.get((key, ident))), C["fg0"] if not ident else C["fg1"], bg)
            else:
                buf.put_right(xr, ry, "–", dim, bg)
        buf.put_right(c["all"], ry, fmt_approx(motion.roll(("account-all", key), sums[key], delay, 380), est_sums[key]),
                      C["fg0"], bg, bold=True)
        windows = ctx["columns"].get(key) or []
        if c["q"] and not any(windows):
            words = "billed per token" if entry["plan"] in ("", "api") else "none reported"
            buf.put(c["q"][0], ry, words, dim, bg, maxw=x + width - 1 - c["q"][0])
        for (qx, head), q in zip(zip(c["q"], heads), windows):
            if not q:
                continue
            buf.put_right(qx + 3, ry, f"{_round(q['used'] * p)}%", C["fg1"], bg)
            _quota_bar(buf, qx + 5, ry, 11, q, p)
            if q["long"] != head:                   # a window of another length than its column's: it says so
                buf.put(qx + 17, ry, q["short"], dim, bg, maxw=3)
        buf.fade(x, ry, width, 1, p, keep_bg=True)
        buf.hit(x, ry, width, 1, f"row:{i}")
    buf.claim(x - 1, y + 1, width + 2, 2 + min(rows, n))


def _quota_columns(windows: list[dict]) -> list[dict | None]:
    """An account's windows as the table's two columns: the first one that is not weekly, then the weekly one."""
    weekly = next((q for q in windows if q["long"].endswith("weekly")), None)
    other = next((q for q in windows if q is not weekly), None)
    return [other, weekly]


def draw_accounts(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, gs: str = "octant", motion: Motion = REST) -> None:
    """A card per device, this machine first, and under them every account across its devices.

    A card is the device's name in its rule, the ring of its accounts in the range, its tokens
    of all time, in the range and today, its share of all devices, what runs there, then its
    accounts: tokens, share and quota windows each, and its days stacked by account. A quota
    belongs to the account, so its bar is as long on every card: the lit part is what the
    card's own device used (an estimate), the dim part what was used elsewhere. The table's
    bars light this machine's part, or that of the device in scope, and its rule says whose.
    A bar whose split is not known has one tone that is neither (``_quota_bar``). The table
    has a row per account (``tab_rows``): the selected one is on bg1, and ``e`` renames it.

    With more devices than cards have room, the cards show the device in scope and its
    neighbours, and a line says so. With one device there is one card, its days beside it where
    there is room, and the table has no columns per device. A click on a card's rule answers
    ``device:ID``, one on an account ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    accounts, devices = vm.accounts, vm.devices
    if not accounts and not vm.matrix:
        words = "no accounts for this harness" if st.harness != "all" else "no accounts yet"
        _centered(buf, x0 + w // 2, y0 + min(17, h // 2), words, C["fg1"], w - 4)
        return
    g = accounts_plan(w, h, len(devices), len(accounts))
    book = account_book(vm)
    names = quota_names(accounts)
    idents = [d.get("id") or "" for d in devices] or [""]
    focus = st.device if st.device in idents else idents[0]      # whose part the table lights: the device in scope
    windows = {ident: {a["key"]: account_windows(vm, a, names, ident) for a in accounts} for ident in {*idents, focus}}
    sel = min(max(0, st.sel), len(accounts) - 1) if accounts else -1
    ctx = {"whole": sum((d.get("totals") or {}).get("all", 0) or 0 for d in devices) or 1, "running": _running(vm),
           "windows": windows, "focus": focus, "columns": {k: _quota_columns(v) for k, v in windows[focus].items()},
           "index": {a["key"]: i for i, a in enumerate(accounts)}, "days": _days_of(vm, st),
           "selected": accounts[sel]["key"] if sel >= 0 else None, "alone": g["table"] is None, "x0": x0}
    bottom = y0 + (g["note"] - 1 if g["note"] is not None else g["avail"])
    n, cols = len(devices), g["cols"]
    at = next((i for i, d in enumerate(devices) if (d.get("id") or "") == st.device), 0)
    start = max(0, min(at, n - cols))
    for k, d in enumerate(devices[start:start + cols]):
        _device_card(buf, x0 + g["margin"] + k * (g["cw"] + g["gap"]), y0, g, d, vm, st, gs, book, ctx, motion,
                     100 + k * 90, bottom)
    if g["table"]:
        m = 2 if w >= 60 else 1
        _accounts_table(buf, x0 + m, y0 + g["table"][0], w - 2 * m, g["table"][1], vm, st, book, ctx,
                        device_tones(vm, st), motion)
    if g["note"] is not None and n > cols:
        last = min(n, start + cols)
        shown = f"device {last}" if last == start + 1 else f"devices {start + 1}–{last}"
        _segs(buf, x0 + g["margin"], y0 + g["note"], [(f"{shown} of {n} · ", C["fg2"]), ("v", C["fg0"], True),
                                                     (" for the others", C["fg2"])], maxw=w - 2 * g["margin"])


# ── models ──

def model_colors(rows: Sequence[dict]) -> list[str]:
    """A colour per model row: its own (``color``, set when one harness is picked), or its harness's
    colour, stepped where a harness has several models, in the order they are ranked."""
    seen: dict[str, int] = {}
    out = []
    for r in rows:
        harness = str(r.get("harness") or "")
        i = seen.get(harness, 0)
        seen[harness] = i + 1
        out.append(r.get("color") or _stepped(harness_color(harness), i))
    return out


def device_shares(vm: ViewModel) -> dict[str, list[float]]:
    """Per harness, each device's share of its tokens in the range, in the devices' order (the matrix)."""
    order = {(d.get("id") or ""): i for i, d in enumerate(vm.devices)}
    sums: dict[str, list[float]] = {}
    for m in vm.matrix:
        if m.device_id in order:
            sums.setdefault(m.harness, [0.0] * len(order))[order[m.device_id]] += m.tokens
    return {h: [v / (sum(vs) or 1) for v in vs] for h, vs in sums.items()}


def _device_split(vm: ViewModel, st: UiState, tones: dict[str, str], weights: Sequence[float] | None,
                  p: float = 1.0) -> list[tuple[float, str]]:
    """The parts of a ``by device`` bar: the devices' shares in their tones. With one device in scope the
    bar is that device's alone."""
    if st.device != "all":
        return [(p, tones[d.get("id") or ""]) for d in vm.devices if (d.get("id") or "") == st.device]
    if not weights:
        return []
    return [(v * p, tones[d.get("id") or ""]) for v, d in zip(weights, vm.devices)]


def models_layout(w: int, h: int, n: int) -> dict:
    """Where the models tab puts its parts in a body of ``w`` by ``h`` with ``n`` models.

    ``size`` is the ring's (one of ``RINGS``) or ``None``, ``vis`` the models listed, ``charts``
    how many get a chart and ``pitch`` the rows of one (5: an area four rows high, 3: two rows),
    ``charts_at`` the row of their rule. At 180 by 48 this is the mockup: ten models beside the
    ring, five charts of five rows from row 15. A lower body makes the charts lower, then
    fewer; a narrower one makes the ring smaller, then leaves it out.
    """
    m = 2 if w >= 60 else 1
    width = w - 2 * m
    avail = body_rows(h)
    charts, pitch, vis = 0, 3, max(1, min(n, avail - 4))
    if width >= 60:
        for cand_pitch, k, least in ((5, 5, MODEL_LIST), *((3, k, 6 if k == 5 else 3) for k in range(5, 0, -1))):
            k = min(k, n)
            room = avail - 5 - (2 + cand_pitch * k + (1 if cand_pitch == 5 else 0))
            if k and room >= min(n, least):
                charts, pitch, vis = k, cand_pitch, min(n, room)
                break
    charts_at = 5 + vis if charts else 0                    # the rule, the header, the list and an empty row
    if charts and 15 + (2 + pitch * charts + (1 if pitch == 5 else 0)) <= avail:
        charts_at = max(charts_at, 15)                      # where the mockup has them, when the list ends above
    size = pick_ring(width, charts_at - 2 if charts else avail - 2, (100, 84, 80))
    tx = m + (size[1] + 6 if size else 1)
    return {"x": m, "width": width, "avail": avail, "size": size, "vis": vis, "charts": charts, "pitch": pitch,
            "charts_at": charts_at, "ring": (m + 1, 2, size[1], size[2]) if size else None,
            "list": (tx - 1, 2, m + width - tx + 1, min(2 + vis, avail - 2)) if avail > 2 else None,
            "plots": (m, charts_at, width, 2 + pitch * charts + (1 if pitch == 5 else 0)) if charts else None}


def _area(series: Sequence[float], width: int, peak: float, steps: int, p: float = 1.0) -> list[int]:
    """The height of an area in each of ``width`` columns, 0 to ``steps``, where ``peak`` is ``steps``.

    The points are drawn out evenly over the width; with more points than columns a column
    takes the largest it covers. Anything above zero shows as at least one step. At progress
    ``p`` the area has risen that far, the left first.
    """
    n = len(series)
    if not n or width < 1 or peak <= 0:
        return [0] * max(0, width)
    out = []
    for c in range(width):
        if n > width:
            v = max(series[c * n // width:max(c * n // width + 1, (c + 1) * n // width)])
        elif n == 1:
            v = series[0]
        else:
            t = c / max(1, width - 1) * (n - 1)
            i0 = int(t)
            v = series[i0] * (1 - (t - i0)) + series[min(n - 1, i0 + 1)] * (t - i0)
        v = (v or 0) * (1.0 if p >= 1.0 else min(1.0, max(0.0, p * 1.35 - c / width * 0.35)))
        out.append(min(steps, max(1, _round(v / peak * steps))) if v > 0 else 0)
    return out


def _model_plots(buf: Buffer, x: int, y: int, w: int, rows: list[dict], inks: Sequence[str], bins: Sequence[float],
                 pitch: int, st: UiState, vm: ViewModel, motion: Motion) -> None:
    """One filled chart per model from the rule at (x, y), all to one scale: the name and the peak at the
    left, the area, and at the right the model's value over the bins and how many they are."""
    hourly = len(bins) > 1 and bins[1] - bins[0] < 43200
    span = f"{len(bins)} {'hour' if hourly else 'day'}{'' if len(bins) == 1 else 's'}"
    note = [span if hourly else f"last {span}"]
    if len(rows) > 1:
        note.append("one scale for " + HOW_MANY.get(len(rows), f"all {len(rows)}"))
    rule(buf, x, y, w, f"{unit_words(st, bins)} · top {len(rows)}", " · ".join(note), p=motion.rule())
    high = pitch - 1 if pitch == 5 else 2                   # the rows of an area
    left = 24 if w >= 110 else 18 if w >= 80 else 12        # the names' column
    right = 14 if w >= 80 else 0                            # the totals'
    px, pw = x + left, w - left - right - 2
    if pw < 8:
        return
    peaks = [max((v or 0 for v in r.get("series") or ()), default=0) for r in rows]
    shared = max(peaks, default=0) or 1
    steps = high * 8

    def fmt(v: float) -> str:
        return fmt_metric(st.metric, v)

    for i, r in enumerate(rows):
        y0 = y + 2 + i * pitch
        ink, lead = inks[i], i == 0
        delay = 260 + i * 70
        p = motion.entrance(delay, 440)
        ty = y0 + (1 if pitch == 5 else 0)
        buf.set(x + 1, ty, "█", ink)
        buf.set(x + 2, ty, "█", ink)
        buf.put(x + 4, ty, short_model(r.get("model")), C["fg0"] if lead else C["fg1"], bold=lead, maxw=left - 6)
        series, est = [v or 0 for v in r.get("series") or ()], r.get("est_series")
        buf.put(x + 4, ty + 1, "peak " + ("≈" if peak_estimated(series, est) else "") + fmt(peaks[i]), C["fg2"],
                maxw=left - 6)
        base = y0 + high - 1
        faint = estimated_columns(series, est, pw, ends=True)   # the columns that are mostly estimated: dim
        sunk = mix(ink, C["bg2"], ESTIMATED_DIM)
        for c, e in enumerate(_area(series, pw, shared, steps, p)):
            if not e:
                buf.set(px + c, base, "▁", C["bg2"])
                continue
            for k in range((e + 7) // 8):
                buf.set(px + c, base - k, VB[min(8, e - k * 8)], sunk if faint[c] else ink)
        if right:
            xr = x + w - 3
            total = motion.roll(("model-total", r.get("model")), r.get("value", r.get("tokens", 0)) or 0, delay, 440)
            buf.put_right(xr, base - 1, ("≈" if est else "") + fmt(total), C["fg0"] if lead else C["fg1"], bold=lead)
            buf.put_right(xr, base, f"in {span}", C["fg2"], maxw=right)
            buf.fade(xr - right + 1, base - 1, right, 2, p)
        buf.fade(x + 1, ty, left - 2, 2, p)
        buf.hit(x, y0, w, high, f"row:{i}")
    end = y + 2 + len(rows) * pitch                         # the axis: under the last chart, in its spacer
    ay = end if pitch == 5 else end - 1
    if bins:
        today = datetime.fromtimestamp(vm.now)
        n = len(bins)
        every = next((e for e in ((1, 3, 6, 12, 24, 48) if hourly else (1, 7, 14, 28, 56, 91, 182, 365))
                      if pw * e >= 12 * n), n)             # labels a dozen cells apart, on whole weeks
        for back in range(0, n, every):
            at = datetime.fromtimestamp(bins[n - 1 - back])
            col = px + _round((n - 1 - back) / max(1, n - 1) * (pw - 1))
            if not back:
                current = at.date() == today.date() and (not hourly or at.hour == today.hour)
                label = ("now" if hourly else "today") if current else (f"{at.hour:02d}:00" if hourly else short_day(at.date()))
                buf.put_right(px + pw - 1, ay, label, C["accent"] if current else C["fg2"])
            elif col - 3 >= px and col + 4 < px + pw - 8:
                _centered(buf, col, ay, f"{at.hour:02d}:00" if hourly else short_day(at.date()), C["fg2"], 8)
    buf.claim(x, y + 2, w, ay - y - 1)


def draw_models(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, gs: str = "octant", motion: Motion = REST) -> None:
    """The models: their shares as a ring, the ranked list, then one chart each for the first five to one scale.

    The ring is the first five models and one bg3 slice for the rest. A row is its rank, the
    model, its harness, a bar of its value against the largest, its tokens, its share, the
    devices it ran on as one bar (left out with one device alone, where the first bar gets its
    room), and its cost at list prices. A model takes its harness's
    colour, stepped where the harness has several (``model_colors``), in the ring, the list and
    its chart. The devices of a model are its harness's (``device_shares``): the view model has
    no tokens per model and device. The charts cover the bins of the range and their rule says
    how many they are. The selected row is on bg1 and the list scrolls to keep it in view. A
    click on a row answers ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    rows, bins = vm.models.get("rows") or [], vm.models.get("bins") or []
    n = len(rows)
    L = models_layout(w, h, n)
    x, width = x0 + L["x"], L["width"]
    rule(buf, x, y0, width, "models", f"ranked by {st.metric} · cost at list prices", p=motion.rule())
    last = y0 + L["avail"] - 1
    hy, first = y0 + 2, y0 + 4
    if hy > last:
        return
    if not n:
        _centered(buf, x0 + w // 2, min(y0 + 7, last), "no model activity in range", C["fg1"], width)
        return
    inks = model_colors(rows)
    whole = sum(r.get("value") or 0 for r in rows) or 1
    if L["ring"]:
        items = [(short_model(r.get("model")), r.get("value") or 0, inks[i]) for i, r in enumerate(rows[:5])]
        rest = sum(r.get("value") or 0 for r in rows[5:])
        if rest > 0:
            items.append(("other", rest, C["bg3"]))
        share = motion.roll("models-share", (rows[0].get("value") or 0) / whole, 300, 420)
        _tab_ring(buf, x0 + L["ring"][0], y0 + L["ring"][1], L["size"], items, gs,
                  (pct_str(share), short_model(rows[0].get("model"))), motion)

    vis = L["vis"]
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)
    tx, right = x0 + L["list"][0] + 1, x + width - 1
    t = right - tx + 1
    model_x = tx + 3
    cost_r = right - 2 if t >= 60 else 0
    dev_x = cost_r - 22 if t >= 84 and len(vm.devices) > 1 else 0    # one device alone: every bar would be the same
    share_r = (dev_x - 4 if dev_x else cost_r - 9) if t >= 70 else 0
    tok_r = share_r - 7 if share_r else cost_r - 10 if cost_r else right - 2
    harness_x = tx + 25 if t >= 72 else 0
    named = t >= 112
    bar_x = harness_x + (12 if named else 3) if harness_x else 0
    bar_w = tok_r - 10 - bar_x if bar_x else 0
    model_w = (harness_x or tok_r - 8) - 1 - model_x
    dim = C["fg2"]
    buf.put(tx, hy, "#", dim)
    buf.put(model_x, hy, "model", dim)
    if harness_x and named:
        buf.put(harness_x, hy, "harness", dim)
    buf.put_right(tok_r, hy, "tokens", dim)
    if share_r:
        buf.put_right(share_r, hy, "share", dim)
    if dev_x:
        buf.put(dev_x, hy, "by device", dim)
    if cost_r:
        buf.put_right(cost_r, hy, "cost", dim)
    buf.fade(tx - 1, hy, right - tx + 2, 1, motion.entrance(100, 240))
    most = max((r.get("value") or 0 for r in rows), default=0) or 1
    tones = device_tones(vm, st)
    shares = device_shares(vm) if dev_x else {}
    for k, r in enumerate(rows[top:top + vis]):
        i, ry = top + k, first + k
        if ry > last:
            break
        delay = 160 + k * 35
        p = motion.entrance(delay, 360)
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, tx - 1, ry, right - tx + 2)
        lead = i < 3
        buf.put(tx, ry, str(i + 1), dim, bg, maxw=2)
        buf.put(model_x, ry, str(r.get("model") or "") if model_w >= 20 else short_model(r.get("model")),
                C["fg0"] if lead or on else C["fg1"], bg, bold=lead, maxw=model_w)
        if harness_x:
            buf.set(harness_x, ry, "█", inks[i], bg)
            if named:
                buf.put(harness_x + 2, ry, str(r.get("harness") or ""), dim, bg, maxw=9)
        if bar_w >= 6:
            _lbar(buf, bar_x, ry, bar_w, (r.get("value") or 0) / most * p, inks[i], C["bg2"])
        buf.put_right(tok_r, ry, fmt_approx(motion.roll(("model", r.get("model")), r.get("tokens") or 0, delay, 360),
                                            r.get("estimated")), C["fg0"], bg)
        if share_r:
            buf.put_right(share_r, ry, pct_str((r.get("value") or 0) / whole), dim, bg)
        if dev_x:
            _half_stack(buf, dev_x, ry, 12, _device_split(vm, st, tones, shares.get(str(r.get("harness") or "")), p))
        if cost_r:
            buf.put_right(cost_r, ry, fmt_cost(r.get("cost") or 0), dim, bg)
        buf.fade(tx - 1, ry, right - tx + 2, 1, p, keep_bg=True)
        buf.hit(tx - 1, ry, right - tx + 2, 1, f"row:{i}")
    buf.claim(tx - 1, hy, right - tx + 2, first + vis - hy)
    if L["charts"]:
        _model_plots(buf, x, y0 + L["charts_at"], width, rows[:L["charts"]], inks, bins, L["pitch"], st, vm, motion)


# ── projects ──

def squarify(values: Sequence[float], x: float, y: float, w: float,
             h: float) -> list[tuple[int, float, float, float, float]]:
    """A squarified treemap of ``values`` in the rectangle: ``(index, x, y, w, h)`` each, areas as the values.

    The values are taken in their order, which should be the largest first. One that is not
    above zero gets no rectangle.
    """
    rest = [(i, float(v)) for i, v in enumerate(values) if v and v > 0]
    total = sum(v for _, v in rest)
    if not rest or w <= 0 or h <= 0:
        return []
    scale = w * h / total
    out: list[tuple[int, float, float, float, float]] = []

    def worst(row: list[tuple[int, float]], short: float) -> float:
        side = sum(v * scale for _, v in row) / short
        return max(max(side / (v * scale / side), (v * scale / side) / side) for _, v in row)

    while rest:
        short = max(min(w, h), 1e-9)
        row, i = [rest[0]], 1
        while i < len(rest) and worst([*row, rest[i]], short) <= worst(row, short):
            row.append(rest[i])
            i += 1
        side = sum(v * scale for _, v in row) / short
        if w >= h:                                      # a column at the left, as wide as the row is deep
            yy = y
            for k, v in row:
                out.append((k, x, yy, side, v * scale / side))
                yy += v * scale / side
            x, w = x + side, w - side
        else:
            xx = x
            for k, v in row:
                out.append((k, xx, y, v * scale / side, side))
                xx += v * scale / side
            y, h = y + side, h - side
        rest = rest[len(row):]
    return out


def project_trend(trend: Sequence[float] | None) -> str:
    """The last seven days against the seven before, from fourteen days of tokens: ``▲ 12%``, ``▼ 5%``.

    Nothing when there are not fourteen days, or no tokens in either week; ``▲ new`` when
    only the last week has any.
    """
    if not trend or len(trend) < 14:
        return ""
    before, after = sum(trend[-14:-7]), sum(trend[-7:])
    if before <= 0:
        return "▲ new" if after > 0 else ""
    change = (after - before) / before
    return f"{'▲' if change >= 0 else '▼'} {_round(abs(change) * 100)}%"


def _treemap(buf: Buffer, ax: int, ay: int, aw: int, ah: int, projects: list[dict], order: dict[str, int],
             motion: Motion = REST) -> None:
    """The projects as cells of one neutral tone, in half rows: the name, the share, the trend, and
    along the bottom edge the project's tokens split by harness.

    A cell shows what it has room for: the name alone, then the share, then the trend, then the
    split. A name too long is cut; a number that does not fit is left out, and a cell too small
    for any text has none. The cells come up one after another.
    """
    total = sum(p.get("tokens") or 0 for p in projects) or 1
    tone = C["bg2"]
    for n, (k, rx, ry, rw, rh) in enumerate(squarify([p.get("tokens") or 0 for p in projects], 0, 0, aw, ah * 2)):
        p = projects[k]
        x, x1 = ax + _round(rx), ax + _round(rx + rw) - 2
        h0, h1 = _round(ry), _round(ry + rh) - 1        # half rows h0 .. h1 - 1: the gap is half a row
        w = x1 - x + 1
        if w < 2 or h1 - h0 < 1:
            continue
        for cy in range(h0 // 2, (h1 + 1) // 2):
            up, low = h0 <= cy * 2 < h1, h0 <= cy * 2 + 1 < h1
            if up and low:
                buf.fill(x, ay + cy, w, 1, tone)
            elif up or low:
                for i in range(w):
                    buf.set(x + i, ay + cy, "▀" if up else "▄", tone)
        ty = ay + (h0 + 1) // 2                         # the first whole row
        rows = (h1 - (h0 + h0 % 2)) // 2
        room = w - 2
        if rows >= 1 and room >= 4:
            buf.put(x + 1, ty + (1 if rows >= 3 else 0), truncate(short_project(p.get("key")), room), C["fg0"], tone, bold=True)
            share = f"{_round((p.get('tokens') or 0) / total * 100)}%"
            if rows >= 3 and cell_len(share) <= room:
                buf.put(x + 1, ty + 2, share, C["fg1"], tone)
            trend = project_trend(p.get("trend"))
            if rows >= 4 and trend and cell_len(trend) <= room:
                buf.put(x + 1, ty + 3, trend, C["fg2"], tone)
            if rows >= 5 and room >= 6:                 # its split by harness, along the bottom edge of the cell
                by = p.get("by_harness") or {p.get("harness"): p.get("tokens") or 0}
                whole = sum(v for v in by.values() if v > 0) or 1
                acc, c0 = 0.0, 0
                for hn, v in sorted(by.items(), key=lambda kv: (order.get(kv[0], len(order)), str(kv[0]))):
                    if v <= 0:
                        continue
                    acc += v / whole
                    c1 = min(room, _round(acc * room))
                    for i in range(c0, c1):
                        buf.set(x + 1 + i, ty + rows - 1, "▄", harness_color(hn), tone)
                    c0 = max(c0, c1)
        buf.fade(x, ay + h0 // 2, w, (h1 + 1) // 2 - h0 // 2, motion.entrance(90 + n * 45, 320))


def _split_row(buf: Buffer, x: int, y: int, w: int, parts: Sequence[tuple[float, str]]) -> None:
    """A bar of ``parts`` (a fraction of ``w`` and a colour each), one after the other."""
    acc, prev = 0.0, 0
    for v, colour in parts:
        acc += v * w
        b = min(w, _round(acc))
        for i in range(prev, b):
            buf.set(x + i, y, "█", colour)
        prev = max(prev, b)
    if prev == 0 and parts and w > 0:                   # too little for a cell
        buf.set(x, y, "▏", max(parts, key=lambda p: p[0])[1])


def projects_layout(w: int, h: int, n: int, with_tokens: bool = True) -> dict:
    """Where the projects tab puts its parts in a body of ``w`` by ``h`` with ``n`` projects.

    ``treemap`` is the rectangle of the cells under the first rule, or ``None`` where it has no
    room (then the first rule is the table's). ``table`` is the table from its header, with
    ``vis`` projects ``pitch`` rows apart; ``table_rule`` is the row of its rule. At 180 by 48
    this is the mockup: eighteen rows of cells, the table from row 22, a project every second row.
    """
    m = 2 if w >= 60 else 1
    width = w - 2 * m
    avail = body_rows(h)
    ah = min(TREEMAP_ROWS, (avail - 2) * TREEMAP_ROWS // 41) if with_tokens and n else 0
    treemap = (m, 2, width, ah) if ah >= 4 and width >= 40 else None
    ty = 2 + ah + 2 if treemap else 0
    first, last = ty + 4, avail - 1
    pitch = 2 if (last - first) // 2 + 1 >= min(n, 3) else 1
    vis = max(0, min(n, (last - first) // pitch + 1)) if first <= last else 0
    return {"x": m, "width": width, "avail": avail, "treemap": treemap, "table_rule": ty, "pitch": pitch, "vis": vis,
            "table": (m - 1, ty + 2, width + 2, 2 + max(0, (vis - 1) * pitch + 1)) if vis else None}


def draw_projects(buf: Buffer, rect: Rect, vm: ViewModel, st: UiState, motion: Motion = REST) -> None:
    """A treemap of the ten largest projects, then every project with its tokens split by harness.

    In the treemap the area is the tokens, in one neutral tone, with the project's harness split
    along the bottom edge of its cell; the trend is a word and not a colour. A row of the table
    is the project, its tokens by harness as one bar against the largest project, its tokens,
    its cost, the devices it was worked on as one bar (left out with one device alone, where the
    split gets its room), and when it was last active. The devices
    of a project are those of its harnesses, in proportion (``device_shares``): the view model
    has no tokens per project and device. Only the last part of a project's path is written.
    The selected row is on bg1 and the list scrolls to keep it in view. A click on a row answers
    ``row:N``.
    """
    x0, y0, w, h = rect
    if w < 24 or h < 1:
        return
    projects = [p for p in vm.projects if (p.get("tokens") or 0) > 0]
    n = len(vm.projects)
    L = projects_layout(w, h, n, bool(projects))
    x, width = x0 + L["x"], L["width"]
    last = y0 + L["avail"] - 1
    if not n:
        rule(buf, x, y0, width, "projects", p=motion.rule())
        if y0 + 2 <= last:
            _centered(buf, x0 + w // 2, min(y0 + 7, last), "no project activity in range", C["fg1"], width)
        return

    order = {hn: i for i, hn in enumerate(vm.harnesses)}
    ty = y0 + L["table_rule"]
    if L["treemap"]:
        ah = L["treemap"][3]
        rule(buf, x, y0, width, "projects", "area = tokens · trend = last 7 days vs the 7 before", p=motion.rule())
        largest = sorted(projects, key=lambda p: -(p.get("tokens") or 0))[:TREEMAP_MOST]
        _treemap(buf, x + 1, y0 + 2, width, ah, largest, order, motion)    # a cell ends a cell short: at the rule's end
        buf.claim(x, y0 + 2, width, ah)
        rule(buf, x, ty, width, "split by harness", p=motion.rule())
    else:
        rule(buf, x, y0, width, "projects", "split by harness", p=motion.rule())
    hy, first = ty + 2, ty + 4
    if not L["vis"]:
        return

    right = x + width - 1
    ago_r = right - 2 if width >= 100 else 0
    dev_x = ago_r - 32 if width >= 108 and len(vm.devices) > 1 else 0   # one device alone: every bar would be the same
    cost_r = (dev_x - 5 if dev_x else ago_r - 17) if ago_r else (right - 3 if width >= 56 else 0)
    tok_r = cost_r - 12 if cost_r else right - 3
    name_x = x + 1
    name_w = 15 if width >= 80 else max(8, tok_r - 9 - name_x)
    split_x = name_x + name_w + 1
    split_w = tok_r - 11 - split_x if width >= 80 else 0
    dim = C["fg2"]
    buf.put(name_x, hy, "project", dim)
    if split_w > 0:
        buf.put(split_x, hy, "split", dim)
    buf.put_right(tok_r, hy, "tokens", dim)
    if cost_r:
        buf.put_right(cost_r, hy, "cost", dim)
    if dev_x:
        buf.put(dev_x, hy, "by device", dim)
    if ago_r:
        buf.put_right(ago_r, hy, "last active", dim)
    buf.fade(x, hy, width, 1, motion.entrance(300, 240))
    rows = vm.projects
    pitch, vis = L["pitch"], L["vis"]
    sel = min(max(0, st.sel), n - 1)
    top = _window(n, vis, sel)
    most = max((p.get("tokens") or 0 for p in rows), default=0) or 1
    tones = device_tones(vm, st)
    shares = device_shares(vm) if dev_x else {}
    for k, p in enumerate(rows[top:top + vis]):
        i, ry = top + k, first + k * pitch
        delay = 320 + k * 40
        g = motion.entrance(delay, 380)
        on = i == sel
        bg = C["bg1"] if on else None
        if on:
            _select_row(buf, x, ry, width)
        lead = i < 3
        buf.put(name_x, ry, short_project(p.get("key")), C["fg0"] if lead or on else C["fg1"], bg, bold=lead,
                maxw=name_w)
        by = p.get("by_harness") or {p.get("harness"): p.get("tokens") or 0}
        if split_w > 0:
            parts = [(v / most * g, harness_color(hn)) for hn, v in
                     sorted(by.items(), key=lambda kv: (order.get(kv[0], len(order)), str(kv[0]))) if v > 0]
            _split_row(buf, split_x, ry, split_w, parts)
        buf.put_right(tok_r, ry, fmt_tokens(motion.roll(("project", p.get("key")), p.get("tokens") or 0, delay, 380)),
                      C["fg0"], bg)
        if cost_r:
            buf.put_right(cost_r, ry, fmt_cost(p.get("cost") or 0), dim, bg)
        if dev_x:
            whole = sum(v for v in by.values() if v > 0) or 1
            weights = [sum(v / whole * shares[hn][j] for hn, v in by.items() if v > 0 and hn in shares)
                       for j in range(len(vm.devices))]
            _half_stack(buf, dev_x, ry, 14, _device_split(vm, st, tones, weights if sum(weights) > 0 else None, g))
        if ago_r:
            buf.put_right(ago_r, ry, _ago(p.get("last"), vm.now), dim, bg)
        buf.fade(x, ry, width, 1, g, keep_bg=True)
        buf.hit(x, ry, width, 1, f"row:{i}")
    buf.claim(x - 1, hy, width + 2, first + (vis - 1) * pitch - hy + 1)


# ── help ──

# As the mockup's helpOverlay groups them: what moves about, what filters, the dashboard's own, and the
# devices with the motion. The box keeps its rows, so two pairs of keys share a row.
_NAVIGATE = (("1 - 6", "switch tab"), ("tab", "next tab"), ("↑ ↓", "select a row"),
             ("enter", "details, or filter to the row"), ("y  e", "copy resume / rename account"),
             ("click", "tabs, filters, days, devices"), ("?", "toggle this help"), ("esc  q", "back a step / quit"))
_FILTER = (("v", "all devices, then each"), ("h  H", "next / previous harness"), ("a", "all harnesses"),
           ("t  T", "next / previous range"), ("d", "charts: daily / hourly"), ("m", "next metric"),
           ("/", "search sessions"), ("c", "clear filters"))
_ON_DASHBOARD = (("← →", "a week back or forward"), ("↑ ↓", "a day back or forward"), ("enter", "that day's sessions"))
_DEVICES_MOTION = (("p", "pull linked devices now"), ("r", "replay the opening"), ("R", "scan again"),
                   ("M", "motion: full / still"))
_ABOUT = ("Tokens, quotas and live sessions for every AI coding agent, on every",
          "device, and under each device its accounts.")
_PROSE = (
    # true with one device too: only between linked devices is there a part to light
    ("devices first", ("Every total is the sum of its devices, this machine first. A quota is",
                       "account-wide: all devices on the account count, linked or not. With devices",
                       "linked, a bar lights its own device's part. Yellow from 75%, red from 90%.")),
    ("colour", ("A harness colour only ever means that harness; an account is a step of its",
                "harness. Devices are steps of grey. The accent marks what is selected.")),
    ("the water", ("Each live session is a fish in its harness colour; the school grows with",
                   "the live tokens per minute.")),
    ("motion", ("Things draw in when a tab opens, numbers roll to new values, and a pulled",
                "device lights up. With motion still, every change is simply there.")),
)
_ESTIMATES = "Costs are estimates at list prices."
_MADE_UP = "All data is made up. "


def draw_help(buf: Buffer, vm: ViewModel, p: float = 1.0) -> None:
    """Dim everything by one even veil and draw the keys over it, in a box in the middle of the screen.

    ``p`` is how far help has unfolded (``Motion.overlay()``): the box opens from its middle row
    (``motion.unfold``), what is in it shows in the rows that are open so far, and the veil
    deepens with it. The words on its border come when it is open.

    Every key is listed at every size, grouped as the mockup's: navigate, filter, dashboard,
    devices and motion. From 46 rows and 88 columns the box also says what devices first means
    and what the colours, the water and the motion are; a smaller screen keeps the keys, then
    loses the name on top, then the empty rows.

    As the mockup's ``helpOverlay``: the tab stays under the veil, and only the box is help's
    own. The open cells stay as the tab left them (``Buffer.hold_open``), so the water and what
    swims in it show through, dimmed by the same ``HELP_DIM``, and pass behind the box. The
    whole screen answers a click with ``help:close``.
    """
    cols, rows = buf.cols, buf.rows
    if cols < 1 or rows < 1:
        return
    buf.hold_open()
    buf.dim(C["bg0"], HELP_DIM * min(1.0, max(0.0, p)))
    buf.hit(0, 0, cols, rows, "help:close")
    w = min(HELP_W, cols - 4)
    if w < 24:
        return
    prose = rows >= 46 and w == HELP_W
    named = rows >= 24
    airy = rows >= 21
    h = 44 if prose else 22 if named else 19 if airy else 16
    x, y, bg = (cols - w) // 2, max(0, (rows - h) // 2), C["bg1"]
    top, open_ = unfold(y, h, p)
    _box(buf, x, top, w, open_, bg)
    if open_ < h:                                   # still unfolding: the text that the open rows have room for
        with buf.clip_rows(top + 1, top + open_ - 1):
            _help_text(buf, vm, x, y, w, bg, prose, named, airy)
        return
    buf.put(x + 2, y, " keys ", C["fg1"], bg)
    if w >= 40:
        buf.put_right(x + w - 3, y, " q / esc close ", C["fg2"], bg)
    _help_text(buf, vm, x, y, w, bg, prose, named, airy)


def _help_text(buf: Buffer, vm: ViewModel, x: int, y: int, w: int, bg: str, prose: bool, named: bool,
               airy: bool) -> None:
    """What the help box at (x, y), ``w`` wide, holds between its borders."""
    left, right = x + 4, x + w // 2 + 4
    keys = 11 if w == HELP_W else 8                 # the width of the column the keys are in

    def column(cx: int, cy: int, title: str, items: Sequence[tuple[str, str]], stop: int) -> None:
        buf.put(cx, cy, title, C["fg2"], bg, maxw=max(0, stop - cx))
        for i, (key, does) in enumerate(items):
            buf.put(cx, cy + 1 + i, key, C["fg0"], bg, bold=True, maxw=keys - 1)
            buf.put(cx + keys, cy + 1 + i, does, C["fg1"], bg, maxw=max(0, stop - cx - keys))

    at = y + 1
    if named:
        buf.put(x + 4, y + 3, "mntr", C["fg0"], bg, bold=True)
        buf.put(x + 10, y + 3, "monitoring", C["fg2"], bg, maxw=max(0, w - 12))
        if prose:
            for i, line in enumerate(_ABOUT):
                buf.put(x + 4, y + 5 + i, line, C["fg1"], bg)
            at = y + 8
        else:
            at = y + 5
    elif airy:
        at = y + 2
    edge = x + w - 2
    column(left, at, "navigate", _NAVIGATE, right - 1)
    column(right, at, "filter", _FILTER, edge)
    at += len(_NAVIGATE) + (2 if airy else 1)
    column(left, at, "dashboard", _ON_DASHBOARD, right - 1)
    column(right, at, "devices and motion", _DEVICES_MOTION, edge)
    if not prose:
        return
    at += len(_DEVICES_MOTION) + 2
    for title, lines in _PROSE:
        if title:
            buf.put(x + 4, at, title, C["fg2"], bg)
            at += 1
        for line in lines:
            buf.put(x + 4, at, line, C["fg1"], bg)
            at += 1
        at += 1
    buf.put(x + 4, at, (_MADE_UP if vm.demo else "") + _ESTIMATES, C["fg2"], bg)


# ── toast ──

def draw_toast(buf: Buffer, text: str) -> None:
    """A short note in a box at the bottom right, fg1 on bg1, over whatever is there."""
    cols, rows = buf.cols, buf.rows
    text = truncate(text, cols - 8)
    if not text or rows < 3:
        return
    w = cell_len(text) + 4
    x, y = cols - w - 2, max(0, rows - 5)
    _box(buf, x, y, w, 3, C["bg1"])
    buf.put(x + 2, y + 1, text, C["fg1"], C["bg1"])
