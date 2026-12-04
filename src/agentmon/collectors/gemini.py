"""Gemini CLI (``~/.gemini/tmp/<hash>/chats/session-*.json``) and Qwen Code.

Qwen Code (a Gemini CLI fork) writes one summary per session to
``~/.qwen/usage_record.jsonl`` with per-model token counts, and chat logs to
``~/.qwen/projects/<project>/chats/<session>.jsonl`` which we use for titles.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import paths
from ..store import Store
from .base import Collector, Progress, clip, file_sig, loads, parse_ts


class GeminiCollector(Collector):
    harness = "gemini"
    label = "Gemini CLI"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or paths.gemini_home()

    def _files(self) -> list[Path]:
        tmp = self.home / "tmp"
        if not tmp.is_dir():
            return []
        return sorted(tmp.glob("*/chats/session-*.json")) + sorted(tmp.glob("*/chats/session-*.jsonl"))

    def available(self) -> bool:
        return bool(self._files())

    def scan(self, store: Store, progress: Progress) -> set[str]:
        touched: set[str] = set()
        H = self.harness
        for f in self._files():
            sig = file_sig(f)
            if sig is None:
                continue
            prev = store.file_state(str(f))
            if prev and prev["size"] == sig[0] and prev["mtime"] == sig[1]:
                continue
            try:
                if f.suffix == ".jsonl":
                    msgs = [loads(line) for line in f.read_bytes().splitlines() if line.strip()]
                    data = {"messages": msgs}
                else:
                    data = loads(f.read_bytes())
            except (OSError, ValueError):
                continue
            msgs = data.get("messages") or []
            sid = data.get("sessionId") or f.stem
            uid = f"{H}:{sid}"
            store.clear_usage(uid)
            first = None
            started = parse_ts(data.get("startTime"))
            updated = parse_ts(data.get("lastUpdated"))
            prompts = 0
            for m in msgs:
                ts = parse_ts(m.get("timestamp")) or updated or started
                if ts:
                    started = min(started or ts, ts)
                    updated = max(updated or ts, ts)
                if m.get("type") == "user":
                    prompts += 1
                    c = m.get("content")
                    if isinstance(c, list):
                        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
                    first = first or c
                tok = m.get("tokens")
                if isinstance(tok, dict) and ts:
                    cached = int(tok.get("cached") or 0)
                    store.add_usage(
                        uid, H, f"{H}:default", m.get("model") or "gemini", ts,
                        input=max(0, int(tok.get("input") or 0) - cached), output=int(tok.get("output") or 0)
                        + int(tok.get("thoughts") or 0), cache_read=cached, reasoning=int(tok.get("thoughts") or 0),
                    )
            store.upsert_account(H, "default")
            store.upsert_session(
                uid, harness=H, sid=sid, account=f"{H}:default", provider="google",
                title=clip(data.get("summary") or first, 80), first_prompt=clip(first, 600),
                started=started, updated=updated, prompts=prompts, path=str(f),
                resume="gemini --resume",
            )
            store.set_file_state(str(f), sig[0], sig[1], sig[0])
            touched.add(uid)
        store.recompute_sessions(touched)
        store.commit()
        return touched


class QwenCollector(Collector):
    harness = "qwen"
    label = "Qwen Code"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or paths.qwen_home()

    def available(self) -> bool:
        return (self.home / "usage_record.jsonl").is_file() or (self.home / "projects").is_dir()

    def _chat_meta(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for f in (self.home / "projects").glob("*/chats/*.jsonl"):
            meta: dict = {"path": str(f), "prompts": 0}
            try:
                with open(f, "rb") as fh:
                    for line in fh:
                        try:
                            d = loads(line)
                        except ValueError:
                            continue
                        ts = parse_ts(d.get("timestamp"))
                        if ts:
                            meta["started"] = min(meta.get("started", ts), ts)
                            meta["updated"] = max(meta.get("updated", ts), ts)
                        meta.setdefault("cwd", d.get("cwd"))
                        if d.get("type") == "user":
                            parts = (d.get("message") or {}).get("parts") or []
                            text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                            if text:
                                meta["prompts"] += 1
                                meta.setdefault("first", text)
            except OSError:
                continue
            out[f.stem] = meta
        return out

    def scan(self, store: Store, progress: Progress) -> set[str]:
        H = self.harness
        rec = self.home / "usage_record.jsonl"
        sig = file_sig(rec)
        chats_sig = sum((file_sig(f) or (0, 0))[1] for f in (self.home / "projects").glob("*/chats/*.jsonl"))
        prev = store.file_state(str(rec))
        if prev and sig and prev["size"] == sig[0] and prev["mtime"] == sig[1] and prev["offset"] == int(chats_sig):
            return set()
        progress("Qwen Code")
        records: dict[str, dict] = {}
        if sig:
            for line in rec.read_text("utf-8", errors="replace").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                sid = d.get("sessionId")
                if sid and (sid not in records or (d.get("timestamp") or 0) >= (records[sid].get("timestamp") or 0)):
                    records[sid] = d
        chats = self._chat_meta()
        touched: set[str] = set()
        for sid in set(records) | set(chats):
            uid = f"{H}:{sid}"
            r = records.get(sid, {})
            c = chats.get(sid, {})
            store.clear_usage(uid)
            ts = parse_ts(r.get("startTime")) or c.get("started")
            for model, u in (r.get("models") or {}).items():
                if not isinstance(u, dict) or not ts:
                    continue
                cached = int(u.get("cachedTokens") or 0)
                store.add_usage(
                    uid, H, f"{H}:default", model, ts,
                    input=max(0, int(u.get("inputTokens") or 0) - cached),
                    output=int(u.get("outputTokens") or 0) + int(u.get("thoughtsTokens") or 0),
                    cache_read=cached, reasoning=int(u.get("thoughtsTokens") or 0),
                    requests=int(u.get("requests") or 0),
                )
            end = parse_ts(r.get("timestamp")) or c.get("updated")
            store.upsert_account(H, "default")
            store.upsert_session(
                uid, harness=H, sid=sid, account=f"{H}:default",
                project=r.get("project") or c.get("cwd"), title=clip(c.get("first"), 80),
                first_prompt=clip(c.get("first"), 600), started=ts, updated=end, prompts=c.get("prompts"),
                path=c.get("path") or str(rec), resume=f"qwen --resume {sid}",
            )
            touched.add(uid)
        if sig:
            store.set_file_state(str(rec), sig[0], sig[1], int(chats_sig))
        store.recompute_sessions(touched)
        store.commit()
        return touched
