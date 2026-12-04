"""OpenAI Codex CLI / Desktop: ``$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl``.

``token_count`` events carry cumulative ``total_token_usage`` (we take deltas so
usage lands in the right hour) and the account's ``rate_limits`` window.
OpenAI counts cached tokens inside ``input_tokens``; we split them out so all
harnesses use the same meaning: input = fresh input only.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .. import paths, pricing
from ..store import Store
from .base import Collector, Progress, clip, file_sig, loads, parse_ts

H = "codex"
_SKIP = ("<environment_context>", "<user_instructions>", "# AGENTS.md", "<permissions", "<INSTRUCTIONS>")


class CodexCollector(Collector):
    harness = H
    label = "Codex"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or paths.codex_home()
        self._live: dict[str, dict] = {}

    def available(self) -> bool:
        return (self.home / "sessions").is_dir() or (self.home / "archived_sessions").is_dir()

    def _titles(self) -> dict[str, str]:
        out: dict[str, str] = {}
        f = self.home / "session_index.jsonl"
        try:
            for line in f.read_text("utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("id") and d.get("thread_name"):
                    out[d["id"]] = d["thread_name"]
        except OSError:
            pass
        return out

    def scan(self, store: Store, progress: Progress) -> set[str]:
        touched: set[str] = set()
        files = sorted((self.home / "sessions").glob("**/rollout-*.jsonl"))
        files += sorted((self.home / "archived_sessions").glob("**/rollout-*.jsonl"))
        titles = self._titles()
        latest_limits: tuple[float, dict] | None = None
        live: dict[str, dict] = {}
        for i, f in enumerate(files):
            sig = file_sig(f)
            if sig is None:
                continue
            if time.time() - sig[1] < 180:
                live[f"{H}:pending:{f.name}"] = {"path": str(f)}
            prev = store.file_state(str(f))
            if prev and prev["size"] == sig[0] and prev["mtime"] == sig[1]:
                st = json.loads(prev["state"] or "{}")
                if st.get("limits") and (latest_limits is None or st["limits_ts"] > latest_limits[0]):
                    latest_limits = (st["limits_ts"], st["limits"])
                if st.get("uid") and f"{H}:pending:{f.name}" in live:
                    live[st["uid"]] = live.pop(f"{H}:pending:{f.name}")
                continue
            progress(f"Codex  {i + 1}/{len(files)}")
            uid, st = self._scan_file(store, f, titles)
            if st.get("limits") and (latest_limits is None or st["limits_ts"] > latest_limits[0]):
                latest_limits = (st["limits_ts"], st["limits"])
            store.set_file_state(str(f), sig[0], sig[1], sig[0], st)
            if uid:
                touched.add(uid)
                if f"{H}:pending:{f.name}" in live:
                    live[uid] = live.pop(f"{H}:pending:{f.name}")
        self._live = {k: v for k, v in live.items() if ":pending:" not in k}
        if latest_limits:
            lim = latest_limits[1]
            plan = lim.get("plan_type")
            buckets = []
            for name in ("primary", "secondary"):
                b = lim.get(name)
                if isinstance(b, dict) and b.get("used_percent") is not None:
                    mins = b.get("window_minutes") or 0
                    buckets.append({
                        "name": _window_name(mins),
                        "remaining": max(0.0, 1 - float(b["used_percent"]) / 100),
                        "resets_at": parse_ts(b.get("resets_at")),
                    })
            store.upsert_account(H, "default", plan=plan, quota={"buckets": buckets, "as_of": latest_limits[0]})
        store.recompute_sessions(touched)
        store.commit()
        return touched

    def _scan_file(self, store: Store, f: Path, titles: dict[str, str]):
        sid = None
        meta: dict = {}
        model = None
        prev_total = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0}
        rows: list[tuple] = []
        started = updated = None
        prompts = 0
        first_prompt = None
        limits = None
        limits_ts = 0.0
        with open(f, "rb") as fh:
            for line in fh:
                try:
                    d = loads(line)
                except ValueError:
                    continue
                ts = parse_ts(d.get("timestamp"))
                if ts:
                    started = ts if started is None else min(started, ts)
                    updated = ts if updated is None else max(updated, ts)
                typ = d.get("type")
                p = d.get("payload") or {}
                if typ == "session_meta":
                    sid = p.get("id") or p.get("session_id") or sid
                    meta = {
                        "project": p.get("cwd"), "originator": p.get("originator"),
                        "version": p.get("cli_version"), "provider": p.get("model_provider"),
                        "branch": (p.get("git") or {}).get("branch"),
                    }
                elif typ == "turn_context":
                    model = p.get("model") or model
                    if p.get("cwd") and not meta.get("project"):
                        meta["project"] = p["cwd"]
                elif typ == "event_msg" and p.get("type") == "token_count":
                    info = p.get("info") or {}
                    tot = info.get("total_token_usage")
                    if isinstance(tot, dict) and ts:
                        delta = {k: max(0, int(tot.get(k) or 0) - prev_total[k]) for k in prev_total}
                        if any(delta.values()):
                            rows.append((model or "unknown", ts, delta))
                        prev_total = {k: int(tot.get(k) or 0) for k in prev_total}
                    if isinstance(p.get("rate_limits"), dict) and ts:
                        limits, limits_ts = p["rate_limits"], ts
                elif typ == "event_msg" and p.get("type") == "user_message":
                    msg = p.get("message")
                    if isinstance(msg, str) and not msg.startswith(_SKIP):
                        prompts += 1
                        first_prompt = first_prompt or msg
                elif typ == "response_item" and p.get("type") == "message" and p.get("role") == "user":
                    for c in p.get("content") or []:
                        t = c.get("text") if isinstance(c, dict) else None
                        if t and not t.lstrip().startswith(_SKIP):
                            first_prompt = first_prompt or t
                            break
        if not sid:
            sid = f.stem.split("-", 5)[-1] if f.stem.count("-") >= 5 else f.stem
        uid = f"{H}:{sid}"
        acct = f"{H}:default"
        store.clear_usage(uid)
        for m, ts, dl in rows:
            cached = dl["cached_input_tokens"]
            fresh = max(0, dl["input_tokens"] - cached)
            c = pricing.cost(m, input=fresh, output=dl["output_tokens"], cache_read=cached)
            store.add_usage(
                uid, H, acct, m, ts, input=fresh, output=dl["output_tokens"], cache_read=cached,
                reasoning=dl["reasoning_output_tokens"], cost=c or 0.0,
            )
        store.upsert_account(H, "default")
        store.upsert_session(
            uid, harness=H, sid=sid, account=acct, provider=meta.get("provider") or "openai", model=model,
            project=meta.get("project"), branch=meta.get("branch"),
            title=titles.get(sid) or clip(first_prompt, 80), first_prompt=clip(first_prompt, 600),
            started=started, updated=updated, prompts=prompts, cost_source="estimated", path=str(f),
            resume=f"codex resume {sid}",
            extra={"originator": meta.get("originator"), "version": meta.get("version")},
        )
        st = {"uid": uid}
        if limits:
            st.update(limits=limits, limits_ts=limits_ts)
        return uid, st

    def live(self) -> dict[str, dict]:
        return dict(self._live)


def _window_name(minutes: int) -> str:
    if not minutes:
        return "window"
    if minutes <= 300:
        return f"{minutes // 60}h window"
    if minutes < 1440 * 2:
        return "daily"
    if minutes <= 1440 * 7:
        return "weekly"
    return f"{round(minutes / 1440)}d window"
