"""View model for the r6 draw functions: one snapshot of everything the screen shows."""

from __future__ import annotations

import math
import re
import time
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime

from ..query import EST_SQL, RANGES, TOKENS_SQL, Query, _cube, _daily, _matrix, quota_split, short_project
from ..store import hour_of
from .palette import HARNESS

SYNC_FRESH_S = 600
PULL_LOG_MAX = 20       # the pull events a view model carries
FRESH_PULL_S = 120      # a pull this recent still reads "pulled Ns ago"
QUOTA_WINDOW_S = {"daily": 86400, "day": 86400, "1d": 86400, "weekly": 7 * 86400, "week": 7 * 86400,
                  "seven_day": 7 * 86400, "7d": 7 * 86400, "monthly": 30 * 86400, "month": 30 * 86400,
                  "30d": 30 * 86400}
_HOURS = re.compile(r"(\d+)\s*h(?:ours?)?(?:\s|$)")
SESSIONS_LISTED = 1000  # the most sessions a view model carries; the count beside the list is of all of them
# What a session never takes to another device. A row from one that has them all the same loses them here.
PRIVATE_FIELDS = ("first_prompt", "path", "resume", "extra")
_NOTE = re.compile(r"\s*\([^()]*\)\s*$")       # a note in brackets at the end of a label
OS_NAMES = {"darwin": "macOS", "macos": "macOS", "mac": "macOS", "windows": "Windows", "win32": "Windows",
            "linux": "Linux"}


@dataclass
class ViewModel:
    now: float
    alltime: dict
    ring_items: list[tuple[str, float]]
    daily: list
    models: dict
    live: list[dict]
    quotas: list[dict]
    accounts: list[dict]
    sessions: list[dict]
    projects: list[dict]
    devices: list[dict]
    tokens_per_min: float
    demo: bool = False
    harnesses: list[str] = field(default_factory=list)  # every harness with usage, whatever the filters
    sessions_matched: int | None = None     # the sessions the filters let through, listed or not
    sessions_total: int | None = None       # the same with no search and no chip on
    detail: dict | None = None              # the session whose details are open (``UiState.detail``)
    matrix: list = field(default_factory=list)          # MatrixRow per (device, account) in the range
    device_daily: dict = field(default_factory=dict)    # {day: {device id ("" is this machine): tokens}}
    pull_log: list = field(default_factory=list)        # the last PULL_LOG_MAX PullEvents, the newest last
    account_daily: dict = field(default_factory=dict)   # {device id: {day: {account key: tokens}}} in the range
    estimated_daily: dict = field(default_factory=dict) # {day: estimated tokens} for the last 385 days (with the filters)


@dataclass(frozen=True)
class PullEvent:
    """A pull landed: ``token_delta`` tokens were newly inserted for ``device_id`` at ``at``."""

    device_id: str
    at: float
    token_delta: int


def record_pulls(log: deque, deltas: dict[str, int], at: float) -> list[PullEvent]:
    """Append one PullEvent per device in ``deltas`` (device id to newly inserted tokens) to ``log``."""
    events = [PullEvent(pid, at, int(n)) for pid, n in deltas.items()]
    log.extend(events)
    return events


def pull_log() -> deque:
    return deque(maxlen=PULL_LOG_MAX)


class LiveTracker:
    """Token batches per live session between updates, plus an EMA of tokens per minute.

    A session seen for the first time only sets its baseline: what it used before it turned live
    (a resumed session's history) is not a batch and not activity per minute.
    """

    TAU = 60.0

    def __init__(self) -> None:
        self._prev: dict[str, int] | None = None
        self._t: float | None = None
        self.per_min: float = 0.0

    def update(self, totals: dict[str, int], now: float) -> dict[str, int]:
        prev, t0 = self._prev, self._t
        self._prev, self._t = dict(totals), now
        if prev is None or t0 is None:
            return {}
        batches = {u: n - prev[u] for u, n in totals.items() if u in prev and n > prev[u]}
        dt = now - t0
        if dt > 0:
            alpha = 1 - math.exp(-dt / self.TAU)
            self.per_min += alpha * (sum(batches.values()) / dt * 60 - self.per_min)
        return batches


def _ago(ts: float | None, now: float) -> str:
    if not ts:
        return "–"
    d = max(0, now - ts)
    if d < 3600:
        return f"{int(d // 60)}m ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    return f"{int(d // 86400)}d ago"


def _device_view(d: dict, now: float) -> dict:
    out = dict(d)
    out["os"] = OS_NAMES.get(str(d.get("os") or "").lower(), d.get("os") or "")
    if d["id"] == "":
        out["state"], out["ago"] = "this device", "now"
        return out
    lp = d.get("last_pull")
    out["ago"] = _ago(lp, now)
    state = d.get("state") or ""
    if state == "synced":
        state = "synced" if lp and now - lp <= SYNC_FRESH_S else "unreachable"
    out["state"] = state or "unreachable"
    return out


def _state_text(d: dict, now: float) -> str:
    """`this machine`, `pulled 40s ago` or `asleep · 2h ago`."""
    if d["id"] == "":
        return "this machine"
    t = d.get("last_pull") or d.get("last_seen")
    state = d.get("state") or ""
    if state == "synced" and t and now - t <= FRESH_PULL_S:
        return f"pulled {int(max(0, now - t))}s ago"
    if state == "synced" and t:
        return f"pulled {_ago(t, now)}"
    return f"asleep · {_ago(t, now)}" if t else "asleep"


def _device_tokens(q: Query, f, now: float) -> dict[str, tuple[int, int, int, int]]:
    """Per device id: (today, all time, all time estimated, today estimated) tokens under the filters
    other than the range and the devices."""
    w, p = q._usage_where(replace(f, since=None, until=None, devices=None))
    today = datetime.combine(datetime.fromtimestamp(now).date(), datetime.min.time()).timestamp()   # hours start here
    return {r[0]: (int(r[1] or 0), int(r[2] or 0), int(r[3] or 0), int(r[4] or 0)) for r in q.conn.execute(
        f"SELECT u.device, sum(CASE WHEN u.hour >= ? THEN {TOKENS_SQL} ELSE 0 END), sum({TOKENS_SQL}), {EST_SQL}, "
        f"sum(CASE WHEN u.hour >= ? AND u.est=1 THEN {TOKENS_SQL} ELSE 0 END) "
        f"FROM usage u WHERE {w} GROUP BY u.device", [today, today] + p)}


def _device_rows(q: Query, f, devices: list[dict], matrix: list, now: float) -> None:
    """Add to each device its ``is_self``, ``state_text``, ``totals`` (today, range, all), ``share`` of the
    range and ``accounts`` (the matrix row per account, the biggest first). ``estimates`` says how much of
    each of the three totals is estimated, and an account's ``estimated`` how much of its tokens."""
    tok = _device_tokens(q, f, now)
    by_dev: dict[str, list[dict]] = {}
    for m in matrix:
        by_dev.setdefault(m.device_id, []).append(
            {"key": m.account, "harness": m.harness, "label": q.label(m.account), "tokens": m.tokens,
             "estimated": m.estimated})
    in_range = {pid: sum(a["tokens"] for a in accs) for pid, accs in by_dev.items()}
    whole = sum(in_range.values())
    for d in devices:
        pid = d["id"]
        today, alltime, est_all, est_today = tok.get(pid, (0, 0, 0, 0))
        rng = in_range.get(pid, 0)
        d["is_self"] = pid == ""
        d["state_text"] = _state_text(d, now)
        d["totals"] = {"today": today, "range": rng, "all": alltime}
        d["estimated_all"] = est_all          # the part of totals["all"] that is estimated (from a stats file)
        d["estimates"] = {"today": est_today, "all": est_all,   # the same for each of the three totals
                          "range": sum(a["estimated"] for a in by_dev.get(pid, ()))}
        d["share"] = rng / whole if whole else 0.0
        d["accounts"] = by_dev.get(pid, [])


def _account_daily(cube: list) -> dict[str, dict]:
    """Tokens per device, local day and account from the cube's rows: ``{device id: {day: {account: tokens}}}``.
    It is the cube the matrix is made of, so a device's days add up to its row of the matrix."""
    days: dict = {}
    out: dict[str, dict] = {}
    for dev, _harness, acct, hour, t, *_ in cube:
        if not t:
            continue
        day = days.get(hour)
        if day is None:
            day = days[hour] = datetime.fromtimestamp(hour).date()
        of_day = out.setdefault(dev, {}).setdefault(day, {})
        of_day[acct] = of_day.get(acct, 0) + int(t)
    return out


def by_device(sessions: list[dict], devices: list[dict]) -> list[dict]:
    """The sessions grouped by device, in the devices' order (this machine first); inside a device they
    keep their order, the newest first. This is the order the sessions tab lists and selects them in."""
    order = {d["id"]: i for i, d in enumerate(devices)}
    return sorted(sessions, key=lambda s: order.get(s.get("device") or "", len(order)))


def _window_seconds(name: str) -> int | None:
    """The length of a quota window from its name (`5h window`, `weekly`, `seven_day`); None if unknown."""
    n = (name or "").lower().strip()
    m = _HOURS.match(n)
    if m:
        return int(m.group(1)) * 3600
    return QUOTA_WINDOW_S.get(n) or QUOTA_WINDOW_S.get(re.split(r"\s+", n)[0])


def _here_frac(q: Query, key: str, bucket: dict, now: float) -> float | None:
    """The share of the quota's window that this machine used: its tokens over every device's. It estimates
    from the linked devices only, so usage on unlinked devices is spread across the dim part. A window
    with no tokens at all is all elsewhere; one of unknown length gives None."""
    span = _window_seconds(str(bucket.get("name", "")))
    if span is None:
        return None
    end = bucket.get("resets_at")
    end = float(end) if isinstance(end, (int, float)) else now
    here, total = quota_split(q, key, end - span, end, "")
    return here / total if total else 0.0


def _window_shares(q: Query, key: str, bucket: dict, now: float) -> dict[str, float] | None:
    """Each device's share of the tokens in the quota's window, by device id (``""`` is this machine): the
    same estimate as ``_here_frac``, for every device at once. A device that is not in it used none; a
    window with no tokens at all gives ``{}``, and one of unknown length None."""
    span = _window_seconds(str(bucket.get("name", "")))
    if span is None:
        return None
    end = bucket.get("resets_at")
    end = float(end) if isinstance(end, (int, float)) else now
    rows = q.conn.execute(
        f"SELECT u.device, sum({TOKENS_SQL}) FROM usage u WHERE u.account=? AND u.hour >= ? AND u.hour < ? "
        "GROUP BY u.device", (key, hour_of(end - span), end)).fetchall()
    total = sum(int(t or 0) for _, t in rows)
    return {str(d or ""): int(t or 0) / total for d, t in rows if t} if total else {}


def _harnesses(q: Query) -> list[str]:
    """The harnesses the index has usage for: the five of the palette in its order, then the rest by name."""
    found = [h for h in q.distinct("harness") if h]
    return [h for h in HARNESS if h in found] + sorted(h for h in found if h not in HARNESS)


def quota_names(accounts: list[dict]) -> dict[str, str]:
    """What the quota rows call each account, by its key: its label without a note in brackets at its end.

    The rows have eleven cells for a name, so ``alex@ (personal)`` is ``alex@`` there, as in
    the mockup. A label keeps its note when without it two accounts would have one name.
    """
    full = {a["key"]: str(a.get("label") or "") for a in accounts}
    short = {k: _NOTE.sub("", v) or v for k, v in full.items()}
    taken = list(short.values())
    return {k: v if taken.count(v) == 1 else full[k] for k, v in short.items()}


def peer_safe(s: dict) -> dict:
    """A session row as the views may show it.

    A session of another device arrives without its first prompt, path, resume command and
    extra, and with the last part of its project's path only. A row that carries more than
    that is cut down to it here, so that no view can show what is not shared.
    """
    if not s.get("device"):
        return s
    out = dict(s)
    if out.get("first_prompt") and out.get("title") == out["first_prompt"]:
        out["title"] = out.get("sid") or ""             # the list's title falls back to the first prompt
    for k in PRIVATE_FIELDS:
        out[k] = None
    if out.get("project"):
        out["project"] = short_project(out["project"])
    return out


def peer_live_map(peers: dict[str, list[dict]]) -> dict[str, dict]:
    """The linked devices' live sessions (``puller.peer_live()``) as entries of a live map.

    A session of another device is stored as ``<device id>/<its uid there>``, so that is its
    key here too. Its entry says which device it runs on and nothing a collector of this
    device would add: no name, no folder, no step.
    """
    return {f"{device}/{r['uid']}": {"harness": r.get("harness"), "since": r.get("since"), "device": device}
            for device, rows in peers.items() if device for r in rows}


def _live(q: Query, live_map: dict, devices: list[dict], now: float | None = None) -> list[dict]:
    """The live sessions, this device's and the linked devices', newest first.

    One of a linked device has that device's id and name (``device``, ``device_name``) and is
    cut down like every row from there (``peer_safe``). It may not be in the index yet: then
    it is its harness and its device alone. One of a device that is not linked any more is
    left out.
    """
    names = {d["id"]: str(d.get("name") or d["id"]) for d in devices}
    out = []
    for s in q.live(live_map, now):
        device = s.get("device") or (s.get("live") or {}).get("device") or ""
        if device:
            if device not in names:
                continue
            s = peer_safe({**s, "device": device})
            s["device_name"] = names[device]
        out.append(s)
    return out


def _detail(q: Query, uid: str, live_map: dict, accounts: list[dict], devices: list[dict]) -> dict | None:
    """The session ``uid`` for its details: its models and timeline, and the names to write."""
    s = q.session(uid)
    if s is None:
        return None
    s = peer_safe(s)
    s["title"] = s.get("title") or s.get("first_prompt") or s.get("sid") or ""
    device = s.get("device") or ""
    s["device_name"] = next((str(d.get("name") or "") for d in devices if d.get("id") == device), "") or device
    key = s.get("account")
    s["account_label"] = next((str(a["label"]) for a in accounts if a["key"] == key), None) or (q.label(key) if key else "")
    s["live"] = live_map.get(uid)
    return s


def build_view_model(q: Query, st, live_map: dict, tracker: LiveTracker, demo: bool,
                     pulls: deque | None = None, now: float | None = None) -> ViewModel:
    """Everything the screen shows for the state ``st``, read at ``now``: the time it is, when not given.
    Every range, every "today" and every "ago" in it is counted from that one moment."""
    now = time.time() if now is None else now
    f = replace(st.filters(now), metric=st.metric)
    if st.search and not f.search:
        f = replace(f, search=st.search)
    if st.device != "all":
        f = replace(f, devices=frozenset({st.device}))
    alltime = q.alltime(f)
    ring = sorted(alltime["by_harness"].items(), key=lambda kv: -kv[1])
    accounts = q.accounts(f, now)
    totals = q.account_totals(f)
    est_totals = q.account_estimated(f)
    for a in accounts:
        a["alltime"] = totals.get(a["key"], 0)
        a["alltime_estimated"] = est_totals.get(a["key"], 0)
    quotas = []
    names = quota_names(accounts)
    for a in accounts:
        for b in ((a.get("quota") or {}).get("buckets") or []):
            if not isinstance(b, dict) or not isinstance(b.get("remaining"), (int, float)):
                continue
            quotas.append({"account": names[a["key"]], "window": b.get("name", ""),
                           "used_pct": round((1 - b["remaining"]) * 100), "resets_at": b.get("resets_at"),
                           "here_frac": _here_frac(q, a["key"], b, now),
                           "by_device": _window_shares(q, a["key"], b, now)})
    devices = [_device_view(d, now) for d in
               q.devices(f, this_name="macbook" if demo else None, this_os="macOS" if demo else None, now=now)]
    fd = replace(f, devices=None)
    _, cube = _cube(q, f.since, f.until, None, fd)
    matrix = _matrix(q, cube, devices[0]["name"])
    _device_rows(q, f, devices, matrix, now)
    sessions = by_device([peer_safe(s) for s in q.sessions(f, limit=SESSIONS_LISTED)], devices)
    matched = len(sessions) if len(sessions) < SESSIONS_LISTED else q.session_count(f)
    total = matched
    if f.search or f.accounts or f.models or f.projects or f.until:     # a search or a chip is on (a day sets until)
        rng = getattr(st, "range", f.range)
        base = f.with_range(rng, now) if rng in RANGES else f
        total = q.session_count(replace(base, search="", accounts=None, models=None, projects=None))
    projects = q.top(f, "project", limit=50)
    split = q.project_split(f, now)
    for p in projects:                      # the projects tab's split bars and its trend
        p.update(split.get(p["key"]) or {"by_harness": {}, "trend": []})
    uid = getattr(st, "detail", None)
    return ViewModel(
        now=now, alltime=alltime, ring_items=ring, daily=q.daily(f, 385, now),
        models=q.model_series(f, st.view, now), live=_live(q, live_map, devices, now), quotas=quotas, accounts=accounts,
        sessions=sessions, projects=projects, devices=devices,
        tokens_per_min=tracker.per_min, demo=demo, harnesses=_harnesses(q),
        sessions_matched=matched, sessions_total=total,
        detail=_detail(q, uid, live_map, accounts, devices) if uid else None,
        matrix=matrix, device_daily=_daily(cube, "device"),
        pull_log=list(pulls or ()), account_daily=_account_daily(cube),
        estimated_daily=q.estimated_days(f, 385, now),
    )
