"""View model for the r6 draw functions: one snapshot of everything the screen shows."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field, replace

from ..query import RANGES, Query, short_project
from .palette import HARNESS

SYNC_FRESH_S = 600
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


def _live(q: Query, live_map: dict, devices: list[dict]) -> list[dict]:
    """The live sessions, this device's and the linked devices', newest first.

    One of a linked device has that device's id and name (``device``, ``device_name``) and is
    cut down like every row from there (``peer_safe``). It may not be in the index yet: then
    it is its harness and its device alone. One of a device that is not linked any more is
    left out.
    """
    names = {d["id"]: str(d.get("name") or d["id"]) for d in devices}
    out = []
    for s in q.live(live_map):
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


def build_view_model(q: Query, st, live_map: dict, tracker: LiveTracker, demo: bool) -> ViewModel:
    now = time.time()
    f = replace(st.filters(), metric=st.metric)
    if st.search and not f.search:
        f = replace(f, search=st.search)
    if st.device != "all":
        f = replace(f, devices=frozenset({st.device}))
    alltime = q.alltime(f)
    ring = sorted(alltime["by_harness"].items(), key=lambda kv: -kv[1])
    accounts = q.accounts(f)
    totals = q.account_totals(f)
    for a in accounts:
        a["alltime"] = totals.get(a["key"], 0)
    quotas = []
    names = quota_names(accounts)
    for a in accounts:
        for b in ((a.get("quota") or {}).get("buckets") or []):
            if not isinstance(b, dict) or not isinstance(b.get("remaining"), (int, float)):
                continue
            quotas.append({"account": names[a["key"]], "window": b.get("name", ""),
                           "used_pct": round((1 - b["remaining"]) * 100), "resets_at": b.get("resets_at")})
    devices = [_device_view(d, now) for d in
               q.devices(f, this_name="macbook" if demo else None, this_os="macOS" if demo else None)]
    sessions = [peer_safe(s) for s in q.sessions(f, limit=SESSIONS_LISTED)]
    matched = len(sessions) if len(sessions) < SESSIONS_LISTED else q.session_count(f)
    total = matched
    if f.search or f.accounts or f.models or f.projects or f.until:     # a search or a chip is on (a day sets until)
        rng = getattr(st, "range", f.range)
        base = f.with_range(rng) if rng in RANGES else f
        total = q.session_count(replace(base, search="", accounts=None, models=None, projects=None))
    projects = q.top(f, "project", limit=50)
    split = q.project_split(f, now)
    for p in projects:                      # the projects tab's split bars and its trend
        p.update(split.get(p["key"]) or {"by_harness": {}, "trend": []})
    uid = getattr(st, "detail", None)
    return ViewModel(
        now=now, alltime=alltime, ring_items=ring, daily=q.daily(f, 385, now),
        models=q.model_series(f, st.view, now), live=_live(q, live_map, devices), quotas=quotas, accounts=accounts,
        sessions=sessions, projects=projects, devices=devices,
        tokens_per_min=tracker.per_min, demo=demo, harnesses=_harnesses(q),
        sessions_matched=matched, sessions_total=total,
        detail=_detail(q, uid, live_map, accounts, devices) if uid else None,
    )
