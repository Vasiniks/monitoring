"""Muse Code: ``$XDG_DATA_HOME/muse/sessions/YYYY/MM/DD/<session>/session.jsonl``.

The log is an append-only event stream. Model responses carry
``{"usage": {...}, "model": ...}`` somewhere inside the record payload; some
lines are ``retained_frame`` wrappers whose children hold JSON-encoded records.
``session-index.db`` (if present) supplies titles, workspace and branch.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .. import paths
from ..store import Store
from .base import Collector, Progress, clip, file_sig, loads, read_new_lines

H = "muse"


def _iter_usage(obj, depth=0):
    """Yield dicts that look like a model response with usage."""
    if depth > 8:
        return
    if isinstance(obj, dict):
        u = obj.get("usage")
        if isinstance(u, dict) and ("input_tokens" in u or "output_tokens" in u):
            yield obj
        for v in obj.values():
            if isinstance(v, (dict, list)):
                yield from _iter_usage(v, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                yield from _iter_usage(v, depth + 1)


def _model_name(m) -> str | None:
    if isinstance(m, dict):
        m = m.get("id") or m.get("model_id") or m.get("name")
    return str(m) if m else None


def _records(line: bytes):
    try:
        d = loads(line)
    except ValueError:
        return
    if isinstance(d, dict) and "retained_frame" in d:
        for ch in (d.get("children") or []):
            raw = ch.get("record_json") if isinstance(ch, dict) else None
            if raw and "usage" in raw:
                try:
                    yield loads(raw)
                except ValueError:
                    continue
    elif isinstance(d, dict):
        yield d


class MuseCollector(Collector):
    harness = H
    label = "Muse"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or paths.muse_home()
        self._live: dict[str, dict] = {}

    def available(self) -> bool:
        return (self.home / "sessions").is_dir()

    def _index(self) -> dict[str, dict]:
        db = self.home / "session-index.db"
        out: dict[str, dict] = {}
        if not db.is_file():
            return out
        try:
            conn = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            for r in conn.execute("SELECT * FROM sessions"):
                keys = r.keys()
                g = lambda k: r[k] if k in keys else None  # noqa: E731
                out[r["session_id"]] = {
                    "title": g("session_name") or g("title") or g("msp_title"),
                    "project": g("workspace_root"),
                    "branch": g("git_branch") or g("msp_branch"),
                    "provider": g("provider_id") or g("msp_provider_id"),
                    "model": g("model_id") or g("msp_model_id"),
                    "first_prompt": g("first_user_prompt") or g("msp_first_user_prompt"),
                    "prompts": g("prompt_count"),
                    "status": g("status"),
                }
            conn.close()
        except sqlite3.Error:
            pass
        return out

    def scan(self, store: Store, progress: Progress) -> set[str]:
        touched: set[str] = set()
        files = sorted((self.home / "sessions").glob("*/*/*/*/session.jsonl"))
        index = self._index()
        live: dict[str, dict] = {}
        now = time.time()
        for i, f in enumerate(files):
            sig = file_sig(f)
            if sig is None:
                continue
            sid = f.parent.name
            uid = f"{H}:{sid}"
            if now - sig[1] < 180:
                live[uid] = {"path": str(f)}
            prev = store.file_state(str(f))
            if prev and prev["size"] == sig[0] and prev["mtime"] == sig[1]:
                continue
            offset = prev["offset"] if prev and prev["offset"] <= sig[0] else 0
            if i % 25 == 0:
                progress(f"Muse  {i + 1}/{len(files)}")
            started = updated = None
            meta = index.get(sid, {})
            provider = meta.get("provider") or "meta"
            acct = f"{H}:{provider}"
            lines, end = read_new_lines(f, offset)
            project = None
            for line in lines:
                if project is None and b'"workspace_root"' in line:
                    try:
                        project = json.loads(line.split(b'"workspace_root":', 1)[1].split(b",", 1)[0].decode())
                    except (ValueError, IndexError, UnicodeDecodeError):
                        project = None
                if b"usage" not in line:
                    continue
                for rec in _records(line):
                    ts = rec.get("recorded_at")
                    ts = ts / 1e6 if isinstance(ts, (int, float)) and ts > 1e14 else ts
                    rid = rec.get("id")
                    for n, resp in enumerate(_iter_usage(rec)):
                        if not ts:
                            continue
                        if rid and not store.seen_add(f"m:{rid}:{n}"):
                            continue
                        u = resp["usage"]
                        cache_read = int(u.get("cache_read_tokens") or u.get("cached_tokens") or 0)
                        store.add_usage(
                            uid, H, acct, _model_name(resp.get("model")) or meta.get("model") or "muse", ts,
                            input=max(0, int(u.get("input_tokens") or 0) - cache_read),
                            output=int(u.get("output_tokens") or 0), cache_read=cache_read,
                            cache_write=int(u.get("cache_write_tokens") or 0),
                            reasoning=int(u.get("reasoning_tokens") or 0),
                        )
                        started = ts if started is None else min(started, ts)
                        updated = ts if updated is None else max(updated, ts)
            if started is None:
                started = updated = sig[1]
            store.upsert_account(H, provider)
            store.upsert_session(
                uid, harness=H, sid=sid, account=acct, provider=provider, model=meta.get("model"),
                project=meta.get("project") or project, branch=meta.get("branch"),
                title=clip(meta.get("title") or meta.get("first_prompt"), 80),
                first_prompt=clip(meta.get("first_prompt"), 600), prompts=meta.get("prompts"),
                started=started, updated=max(updated or 0, sig[1]), path=str(f),
                resume=f"muse --resume {sid}",
            )
            store.set_file_state(str(f), sig[0], sig[1], end())
            touched.add(uid)
            if i % 50 == 0:
                store.commit()
        self._live = live
        store.recompute_sessions(touched)
        store.commit()
        return touched

    def live(self) -> dict[str, dict]:
        return dict(self._live)
