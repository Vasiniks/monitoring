"""Local SQLite index of sessions and hourly token usage across every harness.

The index lives in the user cache dir and is rebuilt incrementally: collectors
remember file offsets / high-water marks so a refresh only reads what changed.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from . import paths

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(
  uid TEXT PRIMARY KEY,
  harness TEXT NOT NULL,
  sid TEXT NOT NULL,
  account TEXT,
  provider TEXT,
  model TEXT,
  project TEXT,
  title TEXT,
  first_prompt TEXT,
  branch TEXT,
  started REAL,
  updated REAL,
  requests INTEGER DEFAULT 0,
  prompts INTEGER DEFAULT 0,
  input INTEGER DEFAULT 0,
  output INTEGER DEFAULT 0,
  cache_read INTEGER DEFAULT 0,
  cache_write INTEGER DEFAULT 0,
  reasoning INTEGER DEFAULT 0,
  cost REAL DEFAULT 0,
  cost_source TEXT,
  path TEXT,
  parent TEXT,
  resume TEXT,
  extra TEXT
);
CREATE INDEX IF NOT EXISTS sessions_updated ON sessions(updated);
CREATE TABLE IF NOT EXISTS usage(
  uid TEXT NOT NULL,
  model TEXT NOT NULL,
  hour INTEGER NOT NULL,
  harness TEXT NOT NULL,
  account TEXT NOT NULL,
  input INTEGER DEFAULT 0,
  output INTEGER DEFAULT 0,
  cache_read INTEGER DEFAULT 0,
  cache_write INTEGER DEFAULT 0,
  reasoning INTEGER DEFAULT 0,
  cost REAL DEFAULT 0,
  requests INTEGER DEFAULT 0,
  PRIMARY KEY(uid, model, hour, account)
);
CREATE INDEX IF NOT EXISTS usage_hour ON usage(hour);
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY,
  size INTEGER,
  mtime REAL,
  offset INTEGER,
  state TEXT
);
CREATE TABLE IF NOT EXISTS accounts(
  key TEXT PRIMARY KEY,
  harness TEXT NOT NULL,
  account TEXT NOT NULL,
  email TEXT,
  plan TEXT,
  org TEXT,
  quota TEXT,
  updated REAL
);
CREATE TABLE IF NOT EXISTS seen(key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""

TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write", "reasoning")
SESSION_COLUMNS = (
    "harness", "sid", "account", "provider", "model", "project", "title", "first_prompt",
    "branch", "started", "updated", "requests", "prompts", "input", "output", "cache_read",
    "cache_write", "reasoning", "cost", "cost_source", "path", "parent", "resume", "extra",
)


def default_db_path() -> Path:
    return paths.cache_dir() / "index.sqlite"


def hour_of(ts: float) -> int:
    return int(ts // 3600) * 3600


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = self._connect()
        self._migrate()
        self._seen: set[str] | None = None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _migrate(self) -> None:
        cur = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if cur != SCHEMA_VERSION:
            # The index is a cache: on schema change just rebuild it.
            for t in ("sessions", "usage", "files", "accounts", "seen", "meta"):
                self.conn.execute(f"DROP TABLE IF EXISTS {t}")
            self.conn.executescript(SCHEMA)
            self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.conn.commit()
        else:
            self.conn.executescript(SCHEMA)

    def reader(self) -> sqlite3.Connection:
        """A separate read connection (for the UI thread)."""
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    # ---- transactions -------------------------------------------------
    def commit(self) -> None:
        with self._lock:
            self.conn.commit()

    def reset(self) -> None:
        with self._lock:
            for t in ("sessions", "usage", "files", "accounts", "seen", "meta"):
                self.conn.execute(f"DELETE FROM {t}")
            self.conn.commit()
            self._seen = None

    # ---- meta ---------------------------------------------------------
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    # ---- de-duplication ----------------------------------------------
    def seen_add(self, key: str) -> bool:
        """Record ``key``; return True if it was new."""
        if self._seen is None:
            self._seen = {r[0] for r in self.conn.execute("SELECT key FROM seen")}
        if key in self._seen:
            return False
        self._seen.add(key)
        self.conn.execute("INSERT OR IGNORE INTO seen(key) VALUES(?)", (key,))
        return True

    # ---- files --------------------------------------------------------
    def file_state(self, path: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM files WHERE path=?", (path,)).fetchone()

    def set_file_state(self, path: str, size: int, mtime: float, offset: int, state: dict | None = None) -> None:
        self.conn.execute(
            "INSERT INTO files(path,size,mtime,offset,state) VALUES(?,?,?,?,?) "
            "ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, "
            "offset=excluded.offset, state=excluded.state",
            (path, size, mtime, offset, json.dumps(state) if state is not None else None),
        )

    # ---- sessions -----------------------------------------------------
    def get_session(self, uid: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions WHERE uid=?", (uid,)).fetchone()

    def upsert_session(self, uid: str, **fields: Any) -> None:
        """Merge fields into a session row.

        ``started`` keeps the minimum, ``updated`` the maximum; text fields only
        overwrite when the new value is non-empty, unless ``force_`` prefixed.
        """
        fields = {k: v for k, v in fields.items() if v is not None}
        existing = self.get_session(uid)
        if existing is None:
            cols = ["uid"] + list(fields)
            vals = [uid] + [self._enc(v) for v in fields.values()]
            self.conn.execute(
                f"INSERT INTO sessions({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals
            )
            return
        updates: dict[str, Any] = {}
        for k, v in fields.items():
            if k == "started":
                if existing["started"] is None or v < existing["started"]:
                    updates[k] = v
            elif k == "updated":
                if existing["updated"] is None or v > existing["updated"]:
                    updates[k] = v
            elif k in ("title", "first_prompt", "project", "branch", "model", "provider", "account"):
                if v and (not existing[k] or k in ("title", "branch")):
                    updates[k] = v
            elif k == "extra":
                merged = {}
                if existing["extra"]:
                    try:
                        merged = json.loads(existing["extra"])
                    except ValueError:
                        merged = {}
                merged.update(v if isinstance(v, dict) else {})
                updates[k] = merged
            else:
                updates[k] = v
        if updates:
            sets = ",".join(f"{k}=?" for k in updates)
            self.conn.execute(
                f"UPDATE sessions SET {sets} WHERE uid=?", [self._enc(v) for v in updates.values()] + [uid]
            )

    @staticmethod
    def _enc(v: Any) -> Any:
        if isinstance(v, (dict, list)):
            return json.dumps(v)
        return v

    # ---- usage --------------------------------------------------------
    def add_usage(
        self,
        uid: str,
        harness: str,
        account: str,
        model: str,
        ts: float,
        *,
        input: int = 0,
        output: int = 0,
        cache_read: int = 0,
        cache_write: int = 0,
        reasoning: int = 0,
        cost: float = 0.0,
        requests: int = 1,
    ) -> None:
        self.conn.execute(
            "INSERT INTO usage(uid,model,hour,harness,account,input,output,cache_read,cache_write,reasoning,cost,requests) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(uid,model,hour,account) DO UPDATE SET "
            "input=input+excluded.input, output=output+excluded.output, cache_read=cache_read+excluded.cache_read, "
            "cache_write=cache_write+excluded.cache_write, reasoning=reasoning+excluded.reasoning, "
            "cost=cost+excluded.cost, requests=requests+excluded.requests",
            (
                uid, model or "unknown", hour_of(ts), harness, account or f"{harness}:unknown",
                int(input or 0), int(output or 0), int(cache_read or 0), int(cache_write or 0),
                int(reasoning or 0), float(cost or 0.0), int(requests or 0),
            ),
        )

    def clear_usage(self, uid: str) -> None:
        self.conn.execute("DELETE FROM usage WHERE uid=?", (uid,))

    def recompute_sessions(self, uids: Iterable[str]) -> None:
        """Refresh per-session token/cost totals from the usage table."""
        uids = list(dict.fromkeys(uids))
        for i in range(0, len(uids), 400):
            chunk = uids[i : i + 400]
            q = ",".join("?" * len(chunk))
            rows = self.conn.execute(
                f"SELECT uid, sum(input) i, sum(output) o, sum(cache_read) cr, sum(cache_write) cw, "
                f"sum(reasoning) r, sum(cost) c, sum(requests) n, min(hour) h0, max(hour) h1 "
                f"FROM usage WHERE uid IN ({q}) GROUP BY uid",
                chunk,
            ).fetchall()
            for r in rows:
                self.conn.execute(
                    "UPDATE sessions SET input=?, output=?, cache_read=?, cache_write=?, reasoning=?, "
                    "cost=CASE WHEN cost_source='reported' THEN max(cost, ?) ELSE ? END, requests=? WHERE uid=?",
                    (r["i"], r["o"], r["cr"], r["cw"], r["r"], r["c"], r["c"], r["n"], r["uid"]),
                )
            # Dominant model per session (by fresh input + output tokens).
            self.conn.execute(
                f"UPDATE sessions SET model=(SELECT u.model FROM usage u WHERE u.uid=sessions.uid "
                f"GROUP BY u.model ORDER BY sum(u.output+u.input) DESC LIMIT 1) "
                f"WHERE uid IN ({q}) AND EXISTS(SELECT 1 FROM usage u WHERE u.uid=sessions.uid)",
                chunk,
            )

    # ---- accounts -----------------------------------------------------
    def upsert_account(
        self,
        harness: str,
        account: str,
        *,
        email: str | None = None,
        plan: str | None = None,
        org: str | None = None,
        quota: dict | None = None,
    ) -> str:
        key = f"{harness}:{account}"
        existing = self.conn.execute("SELECT * FROM accounts WHERE key=?", (key,)).fetchone()
        if existing is None:
            self.conn.execute(
                "INSERT INTO accounts(key,harness,account,email,plan,org,quota,updated) VALUES(?,?,?,?,?,?,?,?)",
                (key, harness, account, email, plan, org, json.dumps(quota) if quota else None, time.time()),
            )
        else:
            self.conn.execute(
                "UPDATE accounts SET email=coalesce(?,email), plan=coalesce(?,plan), org=coalesce(?,org), "
                "quota=coalesce(?,quota), updated=? WHERE key=?",
                (email, plan, org, json.dumps(quota) if quota else None, time.time(), key),
            )
        return key
