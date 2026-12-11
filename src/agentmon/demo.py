"""Synthetic data for ``agentmon --demo`` and screenshots (no real user data)."""

from __future__ import annotations

import random
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import pricing
from .store import Store, hour_of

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

# The mockup's six made-up accounts, as (account, plan, its share of the harness's sessions). The two
# claude accounts share that harness as their all-time totals do in the mockup, 22.6B to 16.3B.
ACCOUNTS = {
    "claude": [("alex", "Max", 0.58), ("work", "Team", 0.42)],
    "opencode": [("zen", "API", 1.0)],
    "muse": [("dev", "Pro", 1.0)],
    "codex": [("plus", "Plus", 1.0)],
    "gemini": [("free", "Free", 1.0)],
}
# The names the accounts were given, as a user's labels are kept: by account key. The app and the
# tests hand them to ``Query``.
LABELS = {
    "claude:alex": "alex@ (personal)", "claude:work": "work@acme", "opencode:zen": "opencode zen",
    "muse:dev": "muse dev", "codex:plus": "codex plus", "gemini:free": "gemini free",
}
MONDAY = "monday"   # a window that resets on the next Monday at 09:00
# The mockup's quota windows, as (window, percent used, resets in so many seconds or on ``MONDAY``).
# ``opencode zen`` and ``muse dev`` report none.
QUOTAS = {
    "claude:alex": [("5h window", 18, 3 * 3600 + 41 * 60), ("weekly", 59, MONDAY)],
    "claude:work": [("5h window", 82, 1 * 3600 + 12 * 60), ("weekly", 88, MONDAY)],
    "codex:plus": [("5h window", 75, 2 * 3600 + 3 * 60)],
    "gemini:free": [("daily", 22, 9 * 3600 + 5 * 60)],
}
MODELS = {
    "claude": [("claude-opus-5-5", 0.6), ("claude-sonnet-5-5", 0.25), ("claude-fable-5-2", 0.1), ("claude-haiku-5-5", 0.05)],
    "opencode": [("claude-sonnet-5-5", 0.4), ("qwen3-coder", 0.3), ("deepseek-v4.1", 0.2), ("llama-4-scout", 0.1)],
    "codex": [("gpt-5.5", 0.8), ("gpt-5.4-mini", 0.2)],
    "muse": [("muse-spark-1.3", 1.0)],
    "gemini": [("gemini-3-pro", 0.7), ("gemini-3-flash", 0.3)],
}
HARNESS_WEIGHT = {"claude": 0.62, "opencode": 0.2, "codex": 0.06, "muse": 0.08, "gemini": 0.04}
# Days whose transcripts are gone and whose tokens come from Claude Code's stats file, as the collector
# imports them: (days ago, tokens), one estimated row each at local noon, for one Claude account on this
# machine. More than an old day's own tokens (a million or so) and fewer than a recent one's, so each
# of these days is mostly estimated and no account, device or model changes its rank for them.
ESTIMATED_ACCOUNT, ESTIMATED_MODEL = "claude:alex", "claude-opus-5-5"
ESTIMATED_DAYS = ((11, 18_400_000), (52, 9_600_000), (58, 14_200_000), (59, 6_100_000), (84, 7_400_000))
ESTIMATED_UID = "cc-stats:"         # as the collector's rows: ``cc-stats:<the local day>``, one a day and model


def _cost(harness: str, model: str, inp: int, out: int, cr: int, cw: int) -> float:
    """What a made-up request costs: the price list, or a flat rate for opencode's other models."""
    if harness == "opencode" and "claude" not in model:
        return (inp + out) * 0.6 / 1e6 + cr * 0.05 / 1e6
    return pricing.cost(model, input=inp, output=out, cache_read=cr, cache_write_5m=cw) or 0.0


class DemoLive:
    """The demo's live sessions at work: every few seconds one of them gets a made-up batch of tokens.

    ``step(now)`` is told the time and the batches come from a seeded generator, so the same
    calls write the same batches. Only the demo store is written to.
    """

    GAP = (2.0, 5.0)            # seconds from one batch to the next
    BATCH = (20_000, 400_000)   # tokens in a batch
    CATCH_UP = 30.0             # after a longer pause than this, one batch and not all that were missed

    def __init__(self, store: Store, live: dict, start: float, seed: int = 11) -> None:
        self.store = store
        self.uids = list(live)
        self.rng = random.Random(seed)
        self.next_at = start + self.rng.uniform(*self.GAP)

    @property
    def typical_rate(self) -> float:
        """Tokens per minute these batches come to on average."""
        return sum(self.BATCH) / sum(self.GAP) * 60

    def step(self, now: float) -> dict[str, int]:
        """Write the batches due by ``now`` and return the tokens each session got: ``{uid: tokens}``."""
        if not self.uids:
            return {}
        if now - self.next_at > self.CATCH_UP:
            self.next_at = now
        out: dict[str, int] = {}
        while now >= self.next_at:
            uid = self.rng.choice(self.uids)
            tokens = self.rng.randint(*self.BATCH)
            self._add(uid, tokens, self.next_at)
            out[uid] = out.get(uid, 0) + tokens
            self.next_at += self.rng.uniform(*self.GAP)
        if out:
            self.store.recompute_sessions(out)
            self.store.commit()
        return out

    def _add(self, uid: str, tokens: int, ts: float) -> None:
        """One request of ``tokens`` in all, most of them read from the cache, as a long session's are."""
        s = self.store.get_session(uid)
        if s is None:
            return
        out = tokens // 50
        inp = tokens // 200
        cw = tokens // 20
        cr = tokens - out - inp - cw
        cost = _cost(s["harness"], s["model"], inp, out, cr, cw)
        self.store.add_usage(uid, s["harness"], s["account"], s["model"], ts, input=inp, output=out, cache_read=cr,
                             cache_write=cw, reasoning=out // 3, cost=cost)
        self.store.upsert_session(uid, updated=ts)


def _pick(rng: random.Random, items):
    r = rng.random() * sum(w for *_, w in items)
    for it in items:
        r -= it[-1]
        if r <= 0:
            return it
    return items[-1]


PEERS = [("win-desk", "synced", 100), ("win-laptop", "asleep", 1500)]  # (id, state, seconds since last pull)
RECENT_DAYS = 45


def build_demo_store(days: int = 400, seed: int = 7, now: float | None = None) -> tuple[Store, dict]:
    """The demo's index and its live sessions, made up for the ``days`` up to ``now``: the time it is,
    when not given."""
    rng = random.Random(seed)
    path = Path(tempfile.mkdtemp(prefix="agentmon-demo-")) / "demo.sqlite"
    store = Store(path, device_id="demo-macbook")  # never touches the real config dir
    now = time.time() if now is None else now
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
            acct_name, plan, _w = _pick(rng, ACCOUNTS[harness])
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
            store.upsert_account(harness, acct_name, plan=plan)
            reqs = rng.randint(2, 6) if old else max(2, int(dur / rng.uniform(25, 70)))
            t = start
            for _r in range(reqs):
                model = _pick(rng, MODELS[harness])[0]
                ctx = rng.randint(20_000, 160_000)
                inp = rng.randint(2, 900)
                out = int(rng.expovariate(1 / 900)) + 20
                cr = int(ctx * rng.uniform(0.85, 0.98))
                cw = int(ctx * rng.uniform(0.0, 0.08))
                c = _cost(harness, model, inp, out, cr, cw)
                store.add_usage(uid, harness, acct, model, t, input=inp, output=out, cache_read=cr,
                                cache_write=cw, reasoning=out // 3, cost=c)
                t += (end - start) / reqs
            title = rng.choice(TITLES)
            store.upsert_session(
                uid, harness=harness, sid=f"demo-{n:05d}", account=acct, project=project,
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
    _estimated_days(store, now, days)
    plans = {f"{h}:{name}": (h, name, plan) for h, accounts in ACCOUNTS.items() for name, plan, _ in accounts}
    for key, windows in QUOTAS.items():
        harness, name, plan = plans[key]
        store.upsert_account(harness, name, plan=plan, quota={"buckets": [
            {"name": window, "remaining": round(1 - used / 100, 2),
             "resets_at": next_monday(now) if resets == MONDAY else now + resets}
            for window, used, resets in windows]})
    store.set_meta("last_scan", now - 3)
    store.commit()
    return store, live


def _estimated_days(store: Store, now: float, days: int) -> None:
    """The ``ESTIMATED_DAYS`` that fall in the demo's ``days``, as estimated rows of this device
    (``Store.replace_estimated``): they are marked ``≈`` wherever a total includes them."""
    today = datetime.fromtimestamp(now).date()
    rows = {}
    for ago, tokens in ESTIMATED_DAYS:
        if ago > days:
            continue
        day = today - timedelta(days=ago)
        noon = hour_of(datetime(day.year, day.month, day.day, 12).timestamp())
        rows[(ESTIMATED_UID + day.isoformat(), ESTIMATED_MODEL, noon, ESTIMATED_ACCOUNT)] = tokens
    store.replace_estimated(ESTIMATED_UID, "claude", rows)


def next_monday(now: float) -> float:
    """The next Monday at 09:00, local time, after ``now``."""
    lt = time.localtime(now)
    for ahead in ((7 - lt.tm_wday) % 7, (7 - lt.tm_wday) % 7 + 7):
        at = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + ahead, 9, 0, 0, 0, 0, -1))
        if at > now:
            break
    return at


def _tag_peers(store: Store, rng: random.Random, uids: list[str], now: float) -> None:
    """Move ~30% of sessions (and their usage) onto two made-up peers, as real peer rows."""
    c = store.conn
    for uid in uids:
        if rng.random() >= 0.3:
            continue
        peer = rng.choice(PEERS)[0]
        new = f"{peer}/{uid}"
        c.execute("UPDATE usage SET uid=?, device=?, rev=0 WHERE uid=?", (new, peer, uid))
        c.execute("UPDATE sessions SET uid=?, device=?, rev=0 WHERE uid=?", (new, peer, uid))
    for i, (peer, state, ago) in enumerate(PEERS):
        c.execute(
            "INSERT INTO devices(id,name,os,ip,last_seen,last_pull,cursor,state,epoch) VALUES(?,?,?,?,?,?,?,?,?)",
            (peer, peer, "Windows", f"100.64.0.{20 + i}", now - ago, now - ago, 1000 + i, state, f"demo-{peer}"),
        )
