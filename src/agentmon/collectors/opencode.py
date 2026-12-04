"""OpenCode: ``$XDG_DATA_HOME/opencode/opencode.db`` (SQLite, opened read-only).

``session_v2`` has per-session totals; ``session_message`` (type='assistant')
has per-message model/provider/tokens/cost which we bucket by hour. The legacy
``session``/``message`` tables from older releases are read the same way.
Subagent sessions (``parent_id``) are rolled into their root session, like
Claude Code's subagents. The provider (e.g. ``meta``, ``anthropic``,
``opencode``) is treated as the account.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .. import paths
from ..store import Store
from .base import Collector, Progress, clip

H = "opencode"
LIVE_WINDOW = 180  # seconds since last update that counts as "live"


def _connect(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _model(raw) -> tuple[str | None, str | None]:
    """session.model is JSON {"id","providerID",...} (or a plain string)."""
    if not raw:
        return None, None
    try:
        m = json.loads(raw)
        if isinstance(m, dict):
            return m.get("id"), m.get("providerID")
    except (TypeError, ValueError):
        pass
    s = str(raw)
    if "/" in s:
        prov, _, mid = s.partition("/")
        return mid, prov
    return s, None


class OpenCodeCollector(Collector):
    harness = H
    label = "OpenCode"

    def __init__(self, dbs: list[Path] | None = None) -> None:
        self.dbs = dbs if dbs is not None else paths.opencode_dbs()
        self._live: dict[str, dict] = {}

    def available(self) -> bool:
        return bool(self.dbs)

    def scan(self, store: Store, progress: Progress) -> set[str]:
        touched: set[str] = set()
        live: dict[str, dict] = {}
        for db in self.dbs:
            try:
                conn = _connect(db)
                tables = _tables(conn)
            except sqlite3.Error:
                continue
            try:
                for table, msg_table in (("session_v2", "session_message"), ("session", "message")):
                    if table in tables:
                        touched |= self._scan_tables(store, conn, db, table, msg_table, tables, progress, live)
            except sqlite3.Error as e:  # locked / schema drift: keep what we have
                progress(f"OpenCode: {e}")
            finally:
                conn.close()
        self._live = live
        store.recompute_sessions(touched)
        store.commit()
        return touched

    def _scan_tables(self, store, conn, db, table, msg_table, tables, progress, live) -> set[str]:
        hwm_key = f"opencode:{db}:{table}:hwm"
        hwm = int(store.get_meta(hwm_key, "0") or 0)
        has_project = "project" in tables
        proj_join = "LEFT JOIN project p ON p.id = s.project_id" if has_project else ""
        proj_col = "p.worktree AS worktree" if has_project else "NULL AS worktree"
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        sel = ["s.id", "s.parent_id", "s.directory", "s.title", "s.time_created", "s.time_updated", proj_col]
        for c in ("model", "cost", "agent", "summary_additions", "summary_deletions", "summary_files", "time_archived"):
            sel.append(f"s.{c}" if c in cols else f"NULL AS {c}")
        rows = conn.execute(f"SELECT {','.join(sel)} FROM {table} s {proj_join}").fetchall()
        if not rows:
            return set()
        by_id = {r["id"]: r for r in rows}

        def root_of(sid: str) -> str:
            seen = set()
            while by_id.get(sid) is not None and by_id[sid]["parent_id"] and sid not in seen:
                seen.add(sid)
                parent = by_id[sid]["parent_id"]
                if parent not in by_id:
                    break
                sid = parent
            return sid

        now = time.time()
        changed = [r for r in rows if (r["time_updated"] or 0) > hwm]
        for r in rows:
            if now - (r["time_updated"] or 0) / 1000 < LIVE_WINDOW:
                live[f"{H}:{root_of(r['id'])}"] = {"since": (r["time_created"] or 0) / 1000}
        if not changed:
            return set()
        progress(f"OpenCode  {len(changed)} sessions changed")
        changed_roots = {root_of(r["id"]) for r in changed}
        members = [sid for sid in by_id if root_of(sid) in changed_roots]
        root_map = {sid: root_of(sid) for sid in members}

        # Session metadata (roots only), with subagent counts.
        sub_counts: dict[str, int] = {}
        for sid in members:
            if root_map[sid] != sid:
                sub_counts[root_map[sid]] = sub_counts.get(root_map[sid], 0) + 1
        first_prompts = self._first_prompts(conn, msg_table, list(changed_roots))
        for root in changed_roots:
            r = by_id[root]
            uid = f"{H}:{root}"
            model, provider = _model(r["model"])
            store.upsert_session(
                uid,
                harness=H, sid=root,
                account=f"{H}:{provider or 'unknown'}",
                provider=provider, model=model,
                project=r["directory"] or r["worktree"],
                title=r["title"],
                first_prompt=first_prompts.get(root),
                started=(r["time_created"] or 0) / 1000,
                updated=max((by_id[m]["time_updated"] or 0) for m in members if root_map[m] == root) / 1000,
                cost_source="reported",
                path=str(db),
                resume=f"opencode --session {root}",
                extra={
                    "subagents": sub_counts.get(root, 0),
                    "agent": r["agent"],
                    "lines_added": r["summary_additions"],
                    "lines_removed": r["summary_deletions"],
                    "files_changed": r["summary_files"],
                    "archived": bool(r["time_archived"]),
                },
            )
            store.clear_usage(uid)

        # Per-message usage, bucketed by hour.
        v2 = msg_table == "session_message"
        if v2:
            q = (
                "SELECT session_id sid, json_extract(data,'$.model.id') model, "
                "json_extract(data,'$.model.providerID') prov, (time_created/3600000)*3600 hour, count(*) n, "
                "sum(json_extract(data,'$.tokens.input')) i, sum(json_extract(data,'$.tokens.output')) o, "
                "sum(json_extract(data,'$.tokens.cache.read')) cr, sum(json_extract(data,'$.tokens.cache.write')) cw, "
                "sum(json_extract(data,'$.tokens.reasoning')) rs, sum(json_extract(data,'$.cost')) c "
                f"FROM {msg_table} WHERE type='assistant' AND session_id IN ({{q}}) GROUP BY 1,2,3,4"
            )
        else:
            q = (
                "SELECT session_id sid, json_extract(data,'$.modelID') model, "
                "json_extract(data,'$.providerID') prov, (time_created/3600000)*3600 hour, count(*) n, "
                "sum(json_extract(data,'$.tokens.input')) i, sum(json_extract(data,'$.tokens.output')) o, "
                "sum(json_extract(data,'$.tokens.cache.read')) cr, sum(json_extract(data,'$.tokens.cache.write')) cw, "
                "sum(json_extract(data,'$.tokens.reasoning')) rs, sum(json_extract(data,'$.cost')) c "
                f"FROM {msg_table} WHERE json_extract(data,'$.role')='assistant' AND session_id IN ({{q}}) "
                "GROUP BY 1,2,3,4"
            )
        for i in range(0, len(members), 300):
            chunk = members[i : i + 300]
            progress(f"OpenCode  usage {min(i + 300, len(members))}/{len(members)}")
            for u in conn.execute(q.format(q=",".join("?" * len(chunk))), chunk):
                prov = u["prov"] or "unknown"
                store.add_usage(
                    f"{H}:{root_map[u['sid']]}", H, f"{H}:{prov}", u["model"] or "unknown", float(u["hour"]),
                    input=u["i"] or 0, output=u["o"] or 0, cache_read=u["cr"] or 0, cache_write=u["cw"] or 0,
                    reasoning=u["rs"] or 0, cost=u["c"] or 0.0, requests=u["n"],
                )
                store.upsert_account(H, prov)
        store.set_meta(hwm_key, max(r["time_updated"] or 0 for r in changed))
        store.commit()
        return {f"{H}:{r}" for r in changed_roots}

    @staticmethod
    def _first_prompts(conn, msg_table: str, sids: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        if msg_table != "session_message":
            return out
        for i in range(0, len(sids), 400):
            chunk = sids[i : i + 400]
            for r in conn.execute(
                "SELECT session_id, json_extract(data,'$.text') t, min(seq) FROM session_message "
                f"WHERE type='user' AND session_id IN ({','.join('?' * len(chunk))}) GROUP BY session_id",
                chunk,
            ):
                if r["t"]:
                    out[r["session_id"]] = clip(r["t"], 600)
        return out

    def live(self) -> dict[str, dict]:
        return dict(self._live)
