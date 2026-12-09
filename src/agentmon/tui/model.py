"""View model for the r6 draw functions: one snapshot of everything the screen shows."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace

from ..query import Query
from .palette import HARNESS

SYNC_FRESH_S = 600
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


class LiveTracker:
    """Token batches per live session between updates, plus an EMA of tokens per minute."""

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
        batches = {u: n - prev.get(u, 0) for u, n in totals.items() if n - prev.get(u, 0) > 0}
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
    quotas = []
    for a in accounts:
        for b in ((a.get("quota") or {}).get("buckets") or []):
            if not isinstance(b, dict) or not isinstance(b.get("remaining"), (int, float)):
                continue
            quotas.append({"account": a["label"], "window": b.get("name", ""),
                           "used_pct": round((1 - b["remaining"]) * 100), "resets_at": b.get("resets_at")})
    devices = [_device_view(d, now) for d in
               q.devices(f, this_name="macbook" if demo else None, this_os="macOS" if demo else None)]
    return ViewModel(
        now=now, alltime=alltime, ring_items=ring, daily=q.daily(f, 385, now),
        models=q.model_series(f, st.view, now), live=q.live(live_map), quotas=quotas, accounts=accounts,
        sessions=q.sessions(f, limit=300), projects=q.top(f, "project", limit=50), devices=devices,
        tokens_per_min=tracker.per_min, demo=demo, harnesses=_harnesses(q),
    )
