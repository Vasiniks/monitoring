"""Claude Code: ``<config>/projects/<project>/<session>.jsonl`` (+ ``<session>/subagents/*.jsonl``).

Each assistant record carries ``message.usage`` and ``message.model``. Streaming
writes one record per content block with identical usage, so we de-duplicate on
``message.id:requestId`` (globally, which also covers resumed/forked sessions
that copy earlier history). ``session-owner`` records name the account uuid.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .. import paths, pricing
from ..store import Store
from .base import Collector, Progress, clip, file_sig, loads, parse_ts, pid_alive, read_new_lines

H = "claude"

_SKIP_PROMPT_PREFIXES = (
    "<command-", "<local-command", "Caveat:", "<system-reminder>", "[Request interrupted",
    "<bash-", "<user-memory", "This session is being continued",
)


def _text_of(content) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "tool_result":
                    return None
                if block.get("type") == "text" and block.get("text"):
                    parts.append(block["text"])
        return "\n".join(parts) if parts else None
    return None


class ClaudeCollector(Collector):
    harness = H
    label = "Claude Code"

    def __init__(self, extra_dirs: list[Path] | None = None, dirs: list[Path] | None = None) -> None:
        self.dirs = dirs if dirs is not None else paths.claude_dirs()
        for d in extra_dirs or []:
            if d.is_dir() and d not in self.dirs:
                self.dirs.append(d)

    def available(self) -> bool:
        return any((d / "projects").is_dir() for d in self.dirs)

    # ---- accounts ---------------------------------------------------------
    def _scan_accounts(self, store: Store, cfg_dir: Path) -> str | None:
        """Register every account we can identify; return the active one's uuid."""
        active = None
        for f in paths.claude_account_files(cfg_dir):
            try:
                data = json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            oa = data.get("oauthAccount") if isinstance(data, dict) else None
            if not isinstance(oa, dict) or not oa.get("accountUuid"):
                continue
            plan = oa.get("planDisplayName") or {
                "claude_max": "Max", "claude_pro": "Pro", "claude_team": "Team", "claude_enterprise": "Enterprise",
            }.get(oa.get("organizationType") or "", oa.get("organizationType"))
            store.upsert_account(
                H, oa["accountUuid"], email=oa.get("emailAddress"), plan=plan, org=oa.get("organizationName"),
            )
            if f.name == ".claude.json":
                active = oa["accountUuid"]
        return active

    # ---- scan -------------------------------------------------------------
    def scan(self, store: Store, progress: Progress) -> set[str]:
        touched: set[str] = set()
        for cfg_dir in self.dirs:
            self._scan_accounts(store, cfg_dir)
            proj = cfg_dir / "projects"
            if not proj.is_dir():
                continue
            files = sorted(proj.glob("*/*.jsonl")) + sorted(proj.glob("*/*/subagents/*.jsonl"))
            total = len(files)
            for i, f in enumerate(files):
                sig = file_sig(f)
                if sig is None:
                    continue
                prev = store.file_state(str(f))
                if prev and prev["size"] == sig[0] and prev["mtime"] == sig[1]:
                    continue
                offset = prev["offset"] if prev and prev["offset"] <= sig[0] else 0
                state = json.loads(prev["state"]) if prev and prev["state"] and offset else {}
                progress(f"Claude Code  {i + 1}/{total}  {f.parent.name[-28:]}")
                uid, new_offset, state = self._scan_file(store, f, offset, state, cfg_dir)
                store.set_file_state(str(f), sig[0], sig[1], new_offset, state)
                if uid:
                    touched.add(uid)
                if i % 20 == 0:
                    store.commit()
        store.recompute_sessions(touched)
        store.commit()
        return touched

    def _scan_file(self, store: Store, f: Path, offset: int, state: dict, cfg_dir: Path):
        is_sub = f.parent.name == "subagents"
        sid = f.parent.parent.name if is_sub else f.stem
        uid = f"{H}:{sid}"
        account = state.get("account")
        existing = store.get_session(uid)
        if not account and existing is not None and existing["account"]:
            account = existing["account"].split(":", 1)[1]

        pending: list[tuple] = []  # usage rows waiting for an account
        meta: dict = {}
        started = updated = None
        prompts = 0
        lines, end = read_new_lines(f, offset)
        for line in lines:
            if b'"type":"assistant"' in line or b'"type": "assistant"' in line:
                try:
                    d = loads(line)
                except ValueError:
                    continue
                msg = d.get("message") or {}
                usage = msg.get("usage")
                model = msg.get("model") or ""
                ts = parse_ts(d.get("timestamp"))
                if ts:
                    started = ts if started is None else min(started, ts)
                    updated = ts if updated is None else max(updated, ts)
                if d.get("cwd") and not meta.get("project"):
                    meta["project"] = d["cwd"]
                if d.get("gitBranch") and d["gitBranch"] != "HEAD":
                    meta["branch"] = d["gitBranch"]
                if d.get("version"):
                    meta["version"] = d["version"]
                if not usage or not ts or model == "<synthetic>":
                    continue
                key = f"c:{msg.get('id')}:{d.get('requestId')}"
                if msg.get("id") is None or not store.seen_add(key):
                    continue
                cc = usage.get("cache_creation") or {}
                cw_total = int(usage.get("cache_creation_input_tokens") or 0)
                cw_1h = int(cc.get("ephemeral_1h_input_tokens") or 0)
                cw_5m = int(cc.get("ephemeral_5m_input_tokens") or 0)
                if cw_1h + cw_5m == 0:
                    cw_5m = cw_total
                inp = int(usage.get("input_tokens") or 0)
                out = int(usage.get("output_tokens") or 0)
                cr = int(usage.get("cache_read_input_tokens") or 0)
                reasoning = int((usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
                c = d.get("costUSD")
                if c is None:
                    c = pricing.cost(
                        model, input=inp, output=out, cache_read=cr, cache_write_5m=cw_5m,
                        cache_write_1h=cw_1h, fast=usage.get("speed") == "fast",
                    ) or 0.0
                row_acct = d.get("accountUuid") or account
                pending.append((row_acct, model, ts, inp, out, cr, cw_total, reasoning, float(c)))
            elif b'"accountUuid"' in line:
                try:
                    d = loads(line)
                except ValueError:
                    continue
                if d.get("accountUuid"):
                    account = d["accountUuid"]
                    # rows seen before the first owner record belong to this account too
                    pending = [(r[0] or account,) + r[1:] for r in pending]
            elif (b'"type":"user"' in line or b'"type": "user"' in line) and not is_sub and b'"tool_use_id"' not in line:
                try:
                    d = loads(line)
                except ValueError:
                    continue
                if d.get("isMeta") or d.get("isSidechain"):
                    continue
                text = _text_of((d.get("message") or {}).get("content"))
                if not text or text.startswith(_SKIP_PROMPT_PREFIXES):
                    continue
                prompts += 1
                ts = parse_ts(d.get("timestamp"))
                if ts:
                    started = ts if started is None else min(started, ts)
                    updated = ts if updated is None else max(updated, ts)
                if not state.get("has_prompt"):
                    meta["first_prompt"] = clip(text, 600)
                    state["has_prompt"] = True
                if d.get("cwd") and not meta.get("project"):
                    meta["project"] = d["cwd"]
            elif b'"ai-title"' in line or b'"custom-title"' in line or b'"summary"' in line:
                try:
                    d = loads(line)
                except ValueError:
                    continue
                t = d.get("customTitle") or d.get("aiTitle") or d.get("summary")
                if t:
                    if d.get("type") == "custom-title":
                        state["custom_title"] = True
                        meta["title"] = t
                    elif not state.get("custom_title"):
                        meta["title"] = t

        if account:
            state["account"] = account
        acct_key = lambda a: f"{H}:{a or 'unknown'}"  # noqa: E731
        for (a, model, ts, inp, out, cr, cw, rs, c) in pending:
            store.add_usage(
                uid, H, acct_key(a or account), model, ts, input=inp, output=out, cache_read=cr,
                cache_write=cw, reasoning=rs, cost=c,
            )
        fields = dict(
            harness=H, sid=sid, account=acct_key(account) if account else None, provider="anthropic",
            started=started, updated=updated, cost_source="estimated",
            resume=f"claude --resume {sid}",
        )
        if not is_sub:
            fields["path"] = str(f)
            fields.update({k: v for k, v in meta.items() if k in ("project", "branch", "title", "first_prompt")})
            if prompts:
                prev_prompts = existing["prompts"] if existing is not None and offset else 0
                fields["prompts"] = (prev_prompts or 0) + prompts
            if meta.get("version"):
                fields["extra"] = {"version": meta["version"], "config_dir": paths.pretty_path(cfg_dir)}
        elif existing is None:
            fields["project"] = meta.get("project")
        if existing is None and not fields.get("account"):
            fields["account"] = acct_key(None)
        store.upsert_session(uid, **fields)
        if is_sub:
            store.set_meta(f"claude:subagents:{uid}", "1")
        return uid, end(), state

    # ---- live -------------------------------------------------------------
    def live(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for cfg_dir in self.dirs:
            sess_dir = cfg_dir / "sessions"
            if not sess_dir.is_dir():
                continue
            for f in sess_dir.glob("*.json"):
                try:
                    d = json.loads(f.read_text("utf-8"))
                except (OSError, ValueError):
                    continue
                pid = int(d.get("pid") or 0)
                sid = d.get("sessionId")
                if not sid or not pid_alive(pid):
                    continue
                out[f"{H}:{sid}"] = {
                    "pid": pid,
                    "name": d.get("name"),
                    "cwd": d.get("cwd"),
                    "since": parse_ts(d.get("startedAt")) or time.time(),
                    "kind": d.get("kind"),
                }
        return out
