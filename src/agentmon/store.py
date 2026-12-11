"""Local SQLite index of sessions and hourly token usage across every harness.

The index lives in the user cache dir and is rebuilt incrementally: collectors
remember file offsets / high-water marks so a refresh only reads what changed.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from . import paths

SCHEMA_VERSION = 5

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
  extra TEXT,
  device TEXT NOT NULL DEFAULT '',
  rev INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_rev ON sessions(rev);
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
  device TEXT NOT NULL DEFAULT '',
  rev INTEGER NOT NULL DEFAULT 0,
  est INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(uid, model, hour, account)
);
CREATE INDEX IF NOT EXISTS usage_rev ON usage(rev);
CREATE INDEX IF NOT EXISTS usage_est ON usage(est) WHERE est=1;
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
  updated REAL,
  device TEXT NOT NULL DEFAULT '',
  rev INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS accounts_rev ON accounts(rev);
CREATE TABLE IF NOT EXISTS devices(
  id TEXT PRIMARY KEY,
  name TEXT,
  os TEXT,
  ip TEXT,
  last_seen REAL,
  last_pull REAL,
  cursor INTEGER DEFAULT 0,
  state TEXT,
  epoch TEXT
);
CREATE TABLE IF NOT EXISTS seen(key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stats_hw(day TEXT NOT NULL, model TEXT NOT NULL, tokens INTEGER NOT NULL, PRIMARY KEY(day, model));
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""

EST_MAX = 10**12
TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write", "reasoning")
SESSION_COLUMNS = (
    "harness", "sid", "account", "provider", "model", "project", "title", "first_prompt",
    "branch", "started", "updated", "requests", "prompts", "input", "output", "cache_read",
    "cache_write", "reasoning", "cost", "cost_source", "path", "parent", "resume", "extra",
)

# Fixed allowlists: INSERT column lists are built from these, never from payload keys.
_S_STR = ("account", "provider", "model", "project", "title", "branch", "cost_source")
_S_NUM = ("started", "updated")
_S_INT = ("requests", "prompts", "input", "output", "cache_read", "cache_write", "reasoning")
_S_FLOAT = ("cost",)
EXPORT_SESSION_COLUMNS = ("uid", "harness", "sid") + _S_STR + _S_NUM + _S_INT + _S_FLOAT
_U_INT = ("input", "output", "cache_read", "cache_write", "reasoning", "requests")
EXPORT_USAGE_COLUMNS = ("uid", "model", "hour", "harness", "account") + _U_INT + ("cost", "est")
EXPORT_ACCOUNT_COLUMNS = ("key", "harness", "plan", "quota", "updated")
_QUOTA_MAX = 16 * 1024
_DEVICE_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")   # \Z, not $: "abc\n" must not match


def valid_device_id(v: Any) -> bool:
    """True only for a str of 1-64 safe characters; ids also arrive from the network."""
    return isinstance(v, str) and _DEVICE_ID_RE.match(v) is not None


def default_db_path() -> Path:
    return paths.cache_dir() / "index.sqlite"


def hour_of(ts: float) -> int:
    return int(ts // 3600) * 3600


class Store:
    def __init__(self, path: Path | None = None, device_id: str | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # The device id lives outside the cache DB: _migrate drops every table, and a
        # new id would make every peer keep a duplicate copy of this device's rows.
        if device_id is not None and not valid_device_id(device_id):
            raise ValueError("bad device id")
        self._device_id = device_id or _load_device_id()
        self._rev = 0
        self._rev_loaded = False
        self.conn = self._connect()
        self._migrate()
        self._seen: set[str] | None = None

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def epoch(self) -> str:
        """Random id of this cache DB; changes when it is rebuilt (revs restart)."""
        return self.get_meta("epoch") or ""

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _migrate(self) -> None:
        cur = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if cur == SCHEMA_VERSION or cur > SCHEMA_VERSION:
            # A newer index than this build knows is opened as it is, never rebuilt: history is not a cache.
            self.conn.executescript(SCHEMA)
            if self.get_meta("epoch") is None:
                self.set_meta("epoch", uuid.uuid4().hex)
                self.conn.commit()
        elif cur == 4:
            self._upgrade_4_to_5()
        else:
            # Older than any layout this build can carry forward (and a new file, version 0): start clean.
            for t in ("sessions", "usage", "files", "accounts", "seen", "meta", "devices"):
                self.conn.execute(f"DROP TABLE IF EXISTS {t}")
            self.conn.executescript(SCHEMA)
            self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.set_meta("epoch", uuid.uuid4().hex)
            self.conn.commit()

    def _upgrade_4_to_5(self) -> None:
        """Keep every row. Version 5 adds ``usage.est`` and counts Claude tokens on every transcript line.

        The tokens of a Claude session whose transcripts are all still on disk are zeroed and its files
        forgotten, so the next scan reads them again and counts every line (cost, requests and the
        ``seen`` keys stay, so those are not counted twice). A session whose transcripts are partly or
        wholly gone keeps what it has: usage rows are never deleted for lack of a source file.
        """
        # An older build opening a version 5 index rebuilds it: keep the one copy of the index as it was.
        bak = self.path.with_name(self.path.name + ".v4.bak")
        try:
            dst = sqlite3.connect(bak)
            try:
                self.conn.backup(dst)
            finally:
                dst.close()
        except (sqlite3.Error, OSError):
            pass
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(usage)")}
        if "est" not in cols:
            self.conn.execute("ALTER TABLE usage ADD COLUMN est INTEGER NOT NULL DEFAULT 0")
        self.conn.executescript(SCHEMA)
        by_sid: dict[str, list[str]] = {}
        for (path,) in self.conn.execute("SELECT path FROM files WHERE path LIKE '%.jsonl'").fetchall():
            sid = paths.claude_sid(Path(path))
            if sid:
                by_sid.setdefault(sid, []).append(path)
        for sid, files in by_sid.items():
            if not all(os.path.exists(f) for f in files):
                continue
            self.conn.execute(
                "UPDATE usage SET input=0, output=0, cache_read=0, cache_write=0, reasoning=0, rev=? "
                "WHERE uid=? AND device='' AND est=0", (self.next_rev(), f"claude:{sid}"))
            self.conn.executemany("DELETE FROM files WHERE path=?", [(f,) for f in files])
        self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.commit()

    def reader(self) -> sqlite3.Connection:
        """A separate read connection (for the UI thread)."""
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    # ---- transactions -------------------------------------------------
    def commit(self) -> None:
        with self._lock:
            if self._rev_loaded and self.conn.in_transaction:
                self.set_meta("rev", self._rev)
            self._rev_loaded = False
            self.conn.commit()

    def next_rev(self) -> int:
        """Next local revision, allocated while holding the write lock.

        The counter is read at the start of a write transaction after taking the
        SQLite write lock (BEGIN IMMEDIATE), so a second Store on the same file can
        neither reuse a number nor write a smaller one back: rev order is commit order.
        If DML already ran in this transaction the lock is already held."""
        with self._lock:
            if not (self._rev_loaded and self.conn.in_transaction):
                if not self.conn.in_transaction:
                    self.conn.execute("BEGIN IMMEDIATE")
                self._rev = int(self.get_meta("rev", "0") or 0)
                self._rev_loaded = True
            self._rev += 1
            return self._rev

    def reset(self) -> None:
        with self._lock:
            self.conn.rollback()
            # The stats high-water marks go too: the next scan takes them again from the stats files present.
            for t in ("sessions", "usage", "files", "accounts", "seen", "meta", "stats_hw"):
                self.conn.execute(f"DELETE FROM {t}")
            # Pulled rows are gone, so every peer restarts from cursor 0.
            self.conn.execute("UPDATE devices SET cursor=0")
            self.set_meta("epoch", uuid.uuid4().hex)
            self._rev = 0
            self._rev_loaded = False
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
            fields.pop("rev", None)
            fields.pop("device", None)
            cols = ["uid", "rev"] + list(fields)
            vals = [uid, self.next_rev()] + [self._enc(v) for v in fields.values()]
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
        updates.pop("rev", None)
        updates.pop("device", None)
        if updates:
            updates["rev"] = self.next_rev()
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
            "INSERT INTO usage(uid,model,hour,harness,account,input,output,cache_read,cache_write,reasoning,cost,requests,rev) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(uid,model,hour,account) DO UPDATE SET "
            "input=input+excluded.input, output=output+excluded.output, cache_read=cache_read+excluded.cache_read, "
            "cache_write=cache_write+excluded.cache_write, reasoning=reasoning+excluded.reasoning, "
            "cost=cost+excluded.cost, requests=requests+excluded.requests, rev=excluded.rev",
            (
                uid, model or "unknown", hour_of(ts), harness, account or f"{harness}:unknown",
                int(input or 0), int(output or 0), int(cache_read or 0), int(cache_write or 0),
                int(reasoning or 0), float(cost or 0.0), int(requests or 0), self.next_rev(),
            ),
        )

    def replace_estimated(self, uid_prefix: str, harness: str, desired: dict[tuple[str, str, int, str], int]) -> int:
        """Set this device's estimated rows under ``uid_prefix`` to ``desired``; return how many changed.

        ``desired`` maps ``(uid, model, hour, account)`` to a token count, all of it kept in ``cache_read``
        (the stats file has no split). Only what ``desired`` names is touched: a day the source stopped
        listing keeps its estimate. A value that
        is already right is left alone (no new rev); a row that goes to 0 stays, so the change reaches
        the peers. A row of the same uid and model at another hour (the time zone changed) or under another
        account is zeroed.
        """
        n = len(uid_prefix)
        have = {
            (r[0], r[1], r[2], r[3]): (r[4], r[5])
            for r in self.conn.execute(
                "SELECT uid,model,hour,account,cache_read,input+output+cache_write+reasoning+requests "
                "FROM usage WHERE est=1 AND device='' AND substr(uid,1,?)=?", (n, uid_prefix))
        }
        named = {(k[0], k[1]) for k in desired}
        changed = 0
        for key, tokens in desired.items():
            cur = have.get(key)
            if cur == (tokens, 0) or (cur is None and tokens == 0):
                continue
            uid, model, hour, account = key
            self.conn.execute(
                "INSERT INTO usage(uid,model,hour,harness,account,cache_read,rev,est) VALUES(?,?,?,?,?,?,?,1) "
                "ON CONFLICT(uid,model,hour,account) DO UPDATE SET input=0, output=0, cache_read=excluded.cache_read, "
                "cache_write=0, reasoning=0, cost=0, requests=0, est=1, rev=excluded.rev",
                (uid, model, hour, harness, account, int(tokens), self.next_rev()))
            changed += 1
        for key, cur in have.items():
            if key not in desired and cur != (0, 0) and key[:2] in named:
                self.conn.execute(
                    "UPDATE usage SET input=0, output=0, cache_read=0, cache_write=0, reasoning=0, requests=0, "
                    "cost=0, rev=? WHERE uid=? AND model=? AND hour=? AND account=?", (self.next_rev(),) + key)
                changed += 1
        return changed

    def raise_stats_hw(self, items: dict[tuple[str, str], int]) -> None:
        """Local high-water marks of what stats files said per (``YYYY-MM-DD``, model): they only go up.
        Never synced: they are this device's memory of what Claude Code counted."""
        self.conn.executemany(
            "INSERT INTO stats_hw(day,model,tokens) VALUES(?,?,?) ON CONFLICT(day,model) DO UPDATE SET "
            "tokens=max(tokens, excluded.tokens)", [(d, m, int(n)) for (d, m), n in items.items()])

    def stats_hw(self) -> dict[tuple[str, str], int]:
        return {(r[0], r[1]): int(r[2]) for r in self.conn.execute("SELECT day, model, tokens FROM stats_hw")}

    def estimated_accounts(self) -> dict[tuple[str, str], str]:
        """The account each estimated (uid, model) is on now (the row with tokens, else any)."""
        out: dict[tuple[str, str], str] = {}
        for uid, model, account, n in self.conn.execute(
                "SELECT uid, model, account, cache_read FROM usage WHERE est=1 AND device='' ORDER BY cache_read"):
            out[(uid, model)] = account
        return out

    def drop_legacy_estimates(self) -> int:
        """Set to 0 the estimates written per account (``cc-stats:<account>:<day>``, a layout no release had).
        They are not carried over: the stats files still present rebuild the estimates. Zeroed rather than
        deleted, so the peers get the change. Returns how many rows changed."""
        rows = self.conn.execute(
            "SELECT uid, model, hour, account FROM usage WHERE est=1 AND device='' AND uid LIKE 'cc-stats:%:%' "
            "AND input+output+cache_read+cache_write+reasoning+requests > 0").fetchall()
        for key in rows:
            self.conn.execute(
                "UPDATE usage SET input=0, output=0, cache_read=0, cache_write=0, reasoning=0, requests=0, cost=0, "
                "rev=? WHERE uid=? AND model=? AND hour=? AND account=?", (self.next_rev(),) + tuple(key))
        return len(rows)

    def clear_stats_hw(self) -> None:
        self.conn.execute("DELETE FROM stats_hw")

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
            # Peer sessions (device != '') keep the totals their owner computed.
            for r in rows:
                self.conn.execute(
                    "UPDATE sessions SET input=?, output=?, cache_read=?, cache_write=?, reasoning=?, "
                    "cost=CASE WHEN cost_source='reported' THEN max(cost, ?) ELSE ? END, requests=?, rev=? "
                    "WHERE uid=? AND device=''",
                    (r["i"], r["o"], r["cr"], r["cw"], r["r"], r["c"], r["c"], r["n"], self.next_rev(), r["uid"]),
                )
            # Dominant model per session (by fresh input + output tokens).
            self.conn.execute(
                f"UPDATE sessions SET model=(SELECT u.model FROM usage u WHERE u.uid=sessions.uid "
                f"GROUP BY u.model ORDER BY sum(u.output+u.input) DESC LIMIT 1) "
                f"WHERE uid IN ({q}) AND device='' AND EXISTS(SELECT 1 FROM usage u WHERE u.uid=sessions.uid)",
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
        qjson = json.dumps(quota) if quota else None
        existing = self.conn.execute("SELECT * FROM accounts WHERE key=?", (key,)).fetchone()
        if existing is None:
            self.conn.execute(
                "INSERT INTO accounts(key,harness,account,email,plan,org,quota,updated,device,rev) "
                "VALUES(?,?,?,?,?,?,?,?,'',?)",
                (key, harness, account, email, plan, org, qjson, time.time(), self.next_rev()),
            )
        else:
            shared = (plan is not None and plan != existing["plan"]) or (qjson is not None and qjson != existing["quota"])
            local = (email is not None and email != existing["email"]) or (org is not None and org != existing["org"])
            if shared:
                # Only a real change takes the row back from a peer and re-exports it.
                self.conn.execute(
                    "UPDATE accounts SET email=coalesce(?,email), plan=coalesce(?,plan), org=coalesce(?,org), "
                    "quota=coalesce(?,quota), updated=?, device='', rev=? WHERE key=?",
                    (email, plan, org, qjson, time.time(), self.next_rev(), key),
                )
            elif local:
                self.conn.execute(
                    "UPDATE accounts SET email=coalesce(?,email), org=coalesce(?,org) WHERE key=?", (email, org, key)
                )
        return key

    # ---- device linking -----------------------------------------------
    _REV_UNION = (
        "SELECT rev FROM sessions WHERE device='' AND rev>:s UNION ALL "
        "SELECT rev FROM usage WHERE device='' AND rev>:s UNION ALL "
        "SELECT rev FROM accounts WHERE device='' AND rev>:s AND instr(key,'@')=0"
    )

    def export_since(self, since: int, limit: int) -> dict:
        """This device's own rows with ``rev > since``, at most ~``limit`` rows.

        Rows are taken in rev order across the three tables and a rev is never split
        across pages (one rev with more than ``limit`` rows is returned whole).
        ``rev`` is the highest rev fully included (``since`` if none); ``more`` says
        whether rows with a higher rev remain. Private fields are never exported.
        """
        since = int(since)
        limit = max(1, int(limit))
        # A separate connection in one read transaction: only committed rows, one snapshot.
        c = self.reader()
        try:
            c.execute("BEGIN")
            return self._export(c, since, limit)
        finally:
            c.close()

    def _export(self, c: sqlite3.Connection, since: int, limit: int) -> dict:
        u = self._REV_UNION
        edge = c.execute(f"SELECT rev FROM ({u}) ORDER BY rev LIMIT 1 OFFSET :o", {"s": since, "o": limit - 1}).fetchone()
        if edge is None:
            upper = c.execute(f"SELECT max(rev) FROM ({u})", {"s": since}).fetchone()[0]
        else:
            upper = edge[0]
            n_le = c.execute(f"SELECT count(*) FROM ({u}) WHERE rev<=:u", {"s": since, "u": upper}).fetchone()[0]
            if n_le > limit:
                lower = c.execute(f"SELECT max(rev) FROM ({u}) WHERE rev<:u", {"s": since, "u": upper}).fetchone()[0]
                if lower is not None:
                    upper = lower
        out: dict[str, Any] = {
            "device_id": self.device_id, "epoch": (c.execute("SELECT value FROM meta WHERE key='epoch'").fetchone() or [""])[0], "rev": since, "more": False,
            "sessions": [], "usage": [], "accounts": [],
        }
        if upper is None:
            return out
        out["rev"] = upper
        args = (since, upper)
        for r in c.execute(
            f"SELECT {','.join(EXPORT_SESSION_COLUMNS)} FROM sessions WHERE device='' AND rev>? AND rev<=? ORDER BY rev, uid", args
        ):
            row = dict(r)
            row["project"] = _basename(row["project"])
            out["sessions"].append(row)
        out["usage"] = [
            dict(r) for r in c.execute(
                f"SELECT {','.join(EXPORT_USAGE_COLUMNS)} FROM usage WHERE device='' AND rev>? AND rev<=? ORDER BY rev", args
            )
        ]
        out["accounts"] = [
            dict(r) for r in c.execute(
                f"SELECT {','.join(EXPORT_ACCOUNT_COLUMNS)} FROM accounts WHERE device='' AND rev>? AND rev<=? AND instr(key,'@')=0 ORDER BY rev", args
            )
        ]
        out["more"] = c.execute(f"SELECT 1 FROM ({u}) WHERE rev>:u LIMIT 1", {"s": since, "u": upper}).fetchone() is not None
        return out

    def apply_peer(
        self, device_id: str, payload: dict, cursor: int | None = None, epoch: str | None = None
    ) -> int:
        """Store a peer's exported rows in one transaction; return the rows applied.

        Validates everything first. Raises ValueError (nothing committed) on a bad
        payload or a SQLite error. Unknown keys are dropped.
        """
        if not valid_device_id(device_id):
            raise ValueError("bad device id")
        if device_id == self.device_id:
            raise ValueError("refusing to apply this device's own rows")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if "device_id" in payload and payload["device_id"] != device_id:
            raise ValueError("payload device_id mismatch")
        if "rev" in payload and not _is_int(payload["rev"]):
            raise ValueError("bad rev")
        if cursor is not None and not _is_int(cursor):
            raise ValueError("bad cursor")
        if epoch is not None and not (isinstance(epoch, str) and len(epoch) <= 64):
            raise ValueError("bad epoch")
        sessions = [_check_session(r) for r in _rows(payload, "sessions")]
        usage = [_check_usage(r) for r in _rows(payload, "usage")]
        accounts = [_check_account(r) for r in _rows(payload, "accounts")]

        scols = ("harness", "sid") + _S_STR + _S_NUM + _S_INT + _S_FLOAT
        sess_sql = (
            f"INSERT INTO sessions(uid,{','.join(scols)},device,rev) VALUES({','.join('?' * (len(scols) + 3))}) "
            f"ON CONFLICT(uid) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in scols)}, device=excluded.device"
        )
        ucols = ("harness",) + _U_INT + ("cost", "est")
        usage_sql = (
            f"INSERT INTO usage(uid,model,hour,account,{','.join(ucols)},device,rev) "
            f"VALUES({','.join('?' * (len(ucols) + 6))}) "
            f"ON CONFLICT(uid,model,hour,account) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in ucols)}, device=excluded.device"
        )
        applied = 0
        with self._lock:
            self.commit()  # flush local writes so a rollback below cannot discard them
            try:
                for r in sessions:
                    self.conn.execute(sess_sql, [f"{device_id}/{r['uid']}"] + [r.get(c) for c in scols] + [device_id, 0])
                    applied += 1
                for r in usage:
                    self.conn.execute(
                        usage_sql,
                        [f"{device_id}/{r['uid']}", r["model"], r["hour"], r["account"]] + [r[c] for c in ucols] + [device_id, 0],
                    )
                    applied += 1
                for r in accounts:
                    key = r["key"]
                    cur = self.conn.execute("SELECT updated FROM accounts WHERE key=?", (key,)).fetchone()
                    if cur is None:
                        self.conn.execute(
                            "INSERT INTO accounts(key,harness,account,plan,quota,updated,device,rev) VALUES(?,?,?,?,?,?,?,0)",
                            (key, r["harness"], key[len(r["harness"]) + 1:], r["plan"], r["quota"], r["updated"], device_id),
                        )
                    elif cur[0] is None or r["updated"] > cur[0]:
                        # Local-only fields (email, org) are left as stored.
                        self.conn.execute(
                            "UPDATE accounts SET harness=?, plan=?, quota=?, updated=?, device=?, rev=0 WHERE key=?",
                            (r["harness"], r["plan"], r["quota"], r["updated"], device_id, key),
                        )
                    else:
                        continue
                    applied += 1
                if cursor is not None or epoch is not None:
                    self.conn.execute(
                        "INSERT INTO devices(id,cursor,epoch,last_pull) VALUES(?,coalesce(?,0),?,?) "
                        "ON CONFLICT(id) DO UPDATE SET cursor=coalesce(?,cursor), epoch=coalesce(?,epoch), "
                        "last_pull=excluded.last_pull",
                        (device_id, cursor, epoch, time.time(), cursor, epoch),
                    )
                self.conn.commit()
            except (sqlite3.Error, OverflowError, UnicodeError) as e:
                self.conn.rollback()
                raise ValueError(f"could not store peer rows: {e}") from e
            except BaseException:
                self.conn.rollback()
                raise
        return applied

    def forget_device(self, device_id: str) -> None:
        if not valid_device_id(device_id) or device_id == self.device_id:
            raise ValueError("bad device id")
        with self._lock:
            self.commit()
            for t in ("sessions", "usage", "accounts"):
                self.conn.execute(f"DELETE FROM {t} WHERE device=?", (device_id,))
            self.conn.execute("DELETE FROM devices WHERE id=?", (device_id,))
            self.conn.commit()


def _load_device_id() -> str:
    f = paths.config_dir() / "device-id"
    try:
        v = f.read_text().strip()
        if valid_device_id(v):
            return v
    except OSError:
        pass
    v = uuid.uuid4().hex
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"device-id.{os.getpid()}.tmp")
    tmp.write_text(v + "\n")
    os.replace(tmp, f)
    return v


def _basename(p: Any) -> Any:
    if not isinstance(p, str) or not p:
        return p
    return re.split(r"[\\/]+", p.rstrip("/\\"))[-1] or p


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and -(2**63) <= v < 2**63


def _is_num(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return -(2**63) <= v < 2**63
    return isinstance(v, float) and math.isfinite(v)


def _rows(payload: dict, name: str) -> list:
    v = payload.get(name, [])
    if not isinstance(v, list) or not all(isinstance(r, dict) for r in v):
        raise ValueError(f"{name} must be a list of objects")
    return v


def _need(r: dict, name: str, ok: Any, nullable: bool = False) -> Any:
    v = r.get(name)
    if v is None and nullable:
        return None
    if v is None or not ok(v):
        raise ValueError(f"bad or missing field {name!r}")
    return v


def _is_str(v: Any) -> bool:
    return isinstance(v, str)


def _check_session(r: dict) -> dict:
    out = {"uid": _need(r, "uid", lambda v: _is_str(v) and v != ""), "harness": _need(r, "harness", _is_str),
           "sid": _need(r, "sid", _is_str)}
    for c in _S_STR:
        out[c] = _need(r, c, _is_str, True)
    for c in _S_NUM + _S_FLOAT:
        out[c] = _need(r, c, _is_num, True)
    for c in _S_INT:
        out[c] = _need(r, c, _is_int, True)
    return out


def _check_usage(r: dict) -> dict:
    out = {"uid": _need(r, "uid", lambda v: _is_str(v) and v != ""), "model": _need(r, "model", _is_str),
           "hour": _need(r, "hour", _is_int), "harness": _need(r, "harness", _is_str),
           "account": _need(r, "account", _is_str)}
    for c in _U_INT:
        out[c] = _need(r, c, _is_int, True) or 0
    out["cost"] = _need(r, "cost", _is_num, True) or 0.0
    est = _need(r, "est", _is_int, True) or 0     # a peer from before version 5 sends none: not estimated
    out["est"] = 1 if est else 0
    if out["est"]:                                # an estimate is never past a day's worth: no sum can overflow
        for c in _U_INT:
            out[c] = min(max(out[c], 0), EST_MAX)
    return out


def _check_account(r: dict) -> dict:
    out = {"key": _need(r, "key", lambda v: _is_str(v) and v != ""), "harness": _need(r, "harness", _is_str),
           "plan": _need(r, "plan", _is_str, True), "quota": _need(r, "quota", _is_str, True),
           "updated": _need(r, "updated", _is_num)}
    if not out["key"].startswith(out["harness"] + ":") or len(out["key"]) <= len(out["harness"]) + 1:
        raise ValueError("account key does not match harness")
    if out["quota"] is not None:
        if len(out["quota"]) > _QUOTA_MAX:
            raise ValueError("quota too large")
        try:
            parsed = json.loads(out["quota"])
        except (ValueError, RecursionError) as e:
            raise ValueError("quota is not valid JSON") from e
        if not isinstance(parsed, dict):
            raise ValueError("quota must be a JSON object")
    return out
