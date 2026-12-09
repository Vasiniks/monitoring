"""Synthetic data for ``agentmon --demo`` and screenshots (no real user data)."""

from __future__ import annotations

import hashlib
import random
import tempfile
import time
from pathlib import Path

from . import pricing
from .store import Store

PROJECTS = [
    "~/code/atlas-api", "~/code/atlas-web", "~/code/infra", "~/code/ml-pipeline", "~/code/mobile-app",
    "~/code/docs-site", "~/code/cli-tools", "~/oss/textual-widgets", "~/oss/sqlite-utils", "~/scratch",
]
TITLES = [
    "Fix flaky websocket reconnect", "Add OAuth device flow", "Migrate to Postgres 17", "Refactor billing service",
    "Write e2e tests for checkout", "Speed up CI cache", "Design tokens cleanup", "Investigate memory leak",
    "Add dark mode", "Upgrade React 20", "Terraform module for queues", "Rate limiter for public API",
    "Port script to Rust", "Profile slow query", "Add CSV export", "Release notes for v2.4", "Fix iOS push",
    "Kubernetes autoscaling", "Search relevance tuning", "Accessibility audit", "Bump deps + changelog",
]

ACCOUNTS = {
    "claude": [("work", "dev@acme.example", "Max", 0.55), ("personal", "me@example.com", "Pro", 0.25)],
    "opencode": [("anthropic", None, None, 0.12), ("openrouter", None, None, 0.08), ("ollama", None, None, 0.05)],
    "codex": [("default", None, "plus", 0.06)],
    "muse": [("meta", None, None, 0.04)],
    "gemini": [("default", None, None, 0.03)],
}
MODELS = {
    "claude": [("claude-opus-5-5", 0.6), ("claude-sonnet-5-5", 0.25), ("claude-fable-5-2", 0.1), ("claude-haiku-5-5", 0.05)],
    "opencode": [("claude-sonnet-5-5", 0.4), ("qwen3-coder", 0.3), ("deepseek-v4.1", 0.2), ("llama-4-scout", 0.1)],
    "codex": [("gpt-5.5", 0.8), ("gpt-5.4-mini", 0.2)],
    "muse": [("muse-spark-1.3", 1.0)],
    "gemini": [("gemini-3-pro", 0.7), ("gemini-3-flash", 0.3)],
}
HARNESS_WEIGHT = {"claude": 0.5, "opencode": 0.28, "codex": 0.08, "muse": 0.08, "gemini": 0.06}


def _pick(rng: random.Random, items):
    r = rng.random() * sum(w for *_, w in items)
    for it in items:
        r -= it[-1]
        if r <= 0:
            return it
    return items[-1]


PEERS = [("win-desk", "synced", 100), ("win-laptop", "asleep", 1500)]  # (id, state, seconds since last pull)
RECENT_DAYS = 45


def build_demo_store(days: int = 400, seed: int = 7) -> tuple[Store, dict]:
    rng = random.Random(seed)
    path = Path(tempfile.mkdtemp(prefix="agentmon-demo-")) / "demo.sqlite"
    store = Store(path, device_id="demo-macbook")  # never touches the real config dir
    now = time.time()
    live: dict = {}
    mine: list[tuple[str, str, float]] = []  # (uid, harness, start) of this device's sessions
    n = 0
    for d in range(days, -1, -1):
        day_start = now - d * 86400
        weekday = time.localtime(day_start).tm_wday
        old = d > RECENT_DAYS
        busy = (0.35 if weekday >= 5 else 1.0) * (0.6 + 0.8 * rng.random()) * (1 + max(0, RECENT_DAYS - d) / RECENT_DAYS)
        for _ in range(rng.randint(1, 4) if old else int(9 * busy)):
            harness = _pick(rng, [(h, w) for h, w in HARNESS_WEIGHT.items()])[0]
            acct_name, email, plan, _w = _pick(rng, ACCOUNTS[harness])
            project = rng.choice(PROJECTS)
            hour = min(23, max(7, int(rng.gauss(14, 3.5))))
            lt = time.localtime(day_start)
            start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, rng.randint(0, 59), 0, 0, 0, -1))
            if start > now:
                start = now - rng.randint(60, 3 * 3600)
            dur = rng.expovariate(1 / 2400) + 120
            end = min(now, start + dur)
            uid = f"{harness}:demo-{n:05d}"
            n += 1
            acct = f"{harness}:{acct_name}"
            store.upsert_account(harness, acct_name, email=email, plan=plan)
            reqs = rng.randint(2, 6) if old else max(2, int(dur / rng.uniform(25, 70)))
            t = start
            for _r in range(reqs):
                model = _pick(rng, MODELS[harness])[0]
                ctx = rng.randint(20_000, 160_000)
                inp = rng.randint(2, 900)
                out = int(rng.expovariate(1 / 900)) + 20
                cr = int(ctx * rng.uniform(0.85, 0.98))
                cw = int(ctx * rng.uniform(0.0, 0.08))
                c = pricing.cost(model, input=inp, output=out, cache_read=cr, cache_write_5m=cw) or 0.0
                if harness in ("opencode",) and "claude" not in model:
                    c = (inp + out) * 0.6 / 1e6 + cr * 0.05 / 1e6
                store.add_usage(uid, harness, acct, model, t, input=inp, output=out, cache_read=cr,
                                cache_write=cw, reasoning=out // 3, cost=c)
                t += (end - start) / reqs
            title = rng.choice(TITLES)
            store.upsert_session(
                uid, harness=harness, sid=f"demo-{n:05d}", account=acct, project=project.replace("~", str(Path.home())),
                title=title, first_prompt=f"{title}. Please look at the failing tests first and explain the root cause.",
                branch=rng.choice(["main", "dev", f"feat/{title.split()[0].lower()}"]), started=start, updated=end,
                prompts=max(1, reqs // 6), cost_source="estimated" if harness != "opencode" else "reported",
                resume={"claude": "claude --resume", "opencode": "opencode --session", "codex": "codex resume"}.get(
                    harness, f"{harness} --resume") + f" demo-{n:05d}",
                extra={"subagents": rng.choice([0, 0, 1, 2, 3])} if harness in ("claude", "opencode") else None,
            )
            store.recompute_sessions([uid])
            mine.append((uid, harness, start))
    # Exactly three live sessions: the most recent ones.
    for uid, harness, start in mine[-3:]:
        store.upsert_session(uid, updated=now - rng.randint(5, 90))
        live[uid] = {"harness": harness, "pid": rng.randint(20000, 60000), "since": start}
    _tag_peers(store, rng, [u for u, *_ in mine[:-3]], now)
    store.upsert_account("codex", "default", plan="plus", quota={
        "buckets": [{"name": "5h window", "remaining": 0.62, "resets_at": now + 2.2 * 3600},
                    {"name": "weekly", "remaining": 0.81, "resets_at": now + 4.5 * 86400}]})
    for i, (email, rem) in enumerate([("team-a@example.com", (0.92, 0.40)), ("team-b@example.com", (0.15, 0.07))]):
        key = hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12]  # keyed by hash, like the collector
        store.upsert_account("antigravity", key, email=email, plan="Pro", quota={
            "buckets": [{"name": "Gemini · weekly", "remaining": rem[0], "resets_at": now + (2 + i) * 86400},
                        {"name": "Claude and GPT · weekly", "remaining": rem[1], "resets_at": now + (2 + i) * 86400}]})
    store.set_meta("last_scan", now - 3)
    store.commit()
    return store, live


def _tag_peers(store: Store, rng: random.Random, uids: list[str], now: float) -> None:
    """Move ~30% of sessions (and their usage) onto two made-up peers, as real peer rows."""
    c = store.conn
    for uid in uids:
        if rng.random() >= 0.3:
            continue
        peer = rng.choice(PEERS)[0]
        new = f"{peer}/{uid}"
        c.execute("UPDATE usage SET uid=?, device=?, rev=0 WHERE uid=?", (new, peer, uid))
        c.execute("UPDATE sessions SET uid=?, device=?, rev=0, project=replace(project, rtrim(project, replace(project, '/', '')), '') "
                  "WHERE uid=?", (new, peer, uid))
    for i, (peer, state, ago) in enumerate(PEERS):
        c.execute(
            "INSERT INTO devices(id,name,os,ip,last_seen,last_pull,cursor,state,epoch) VALUES(?,?,?,?,?,?,?,?,?)",
            (peer, peer, "Windows", f"100.64.0.{20 + i}", now - ago, now - ago, 1000 + i, state, f"demo-{peer}"),
        )
