"""Antigravity account quotas from Antigravity Tools (``~/.antigravity_tools/accounts/*.json``).

Only quota/plan fields are read; tokens in those files are never touched or stored.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .. import paths
from ..store import Store
from .base import Collector, Progress, parse_ts

H = "antigravity"


class AntigravityCollector(Collector):
    harness = H
    label = "Antigravity"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or paths.antigravity_tools_home()

    def available(self) -> bool:
        return (self.home / "accounts").is_dir()

    def scan(self, store: Store, progress: Progress) -> set[str]:
        progress("Antigravity accounts")
        for f in sorted((self.home / "accounts").glob("*.json")):
            try:
                d = json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            email = d.get("email")
            if not email:
                continue
            q = d.get("quota") or {}
            buckets = []
            for g in q.get("quota_groups") or []:
                for b in g.get("buckets") or []:
                    if b.get("remaining_fraction") is None:
                        continue
                    name = (g.get("display_name") or "quota").replace(" Models", "").replace(" models", "")
                    name = name.replace(" and ", "+")
                    buckets.append({
                        "name": name + (f" · {b.get('window')}" if b.get("window") else ""),
                        "remaining": float(b["remaining_fraction"]),
                        "resets_at": parse_ts(b.get("reset_time")),
                    })
            models = [
                {"name": m.get("display_name") or m.get("name"), "remaining": (m.get("percentage") or 0) / 100,
                 "resets_at": parse_ts(m.get("reset_time"))}
                for m in q.get("models") or [] if m.get("percentage") is not None
            ]
            store.upsert_account(
                H, hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12], email=email,
                plan=(q.get("subscription_tier") or "").replace("Antigravity ", "").replace(" Quota", "") or None,
                quota={
                    "buckets": buckets,
                    "models": models[:12],
                    "as_of": parse_ts(q.get("last_updated")),
                    "disabled": bool(d.get("disabled")),
                    "forbidden": bool(q.get("is_forbidden")),
                    "last_used": parse_ts(d.get("last_used")),
                },
            )
        store.commit()
        return set()
