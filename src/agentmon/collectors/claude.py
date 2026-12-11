"""Claude Code: ``<config>/projects/<project>/<session>.jsonl`` (+ ``<session>/subagents/*.jsonl``).

Each assistant record carries ``message.usage`` and ``message.model``. Streaming
writes one record per content block, each repeating the reply's full usage.
Tokens are counted on every such line, as Claude Code's own stats do. Cost and
the request count are counted once per reply: they are de-duplicated on
``message.id:requestId`` (globally, which also covers resumed/forked sessions
that copy earlier history). ``session-owner`` records name the account uuid.

Days whose transcripts Claude Code has deleted are imported from its
``stats-cache.json`` as estimated usage (see ``_import_stats``).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from datetime import date, datetime, time as dtime
from pathlib import Path

from .. import paths, pricing
from ..store import Store, hour_of
from .base import Collector, Progress, clip, file_sig, loads, parse_ts, pid_alive, read_new_lines

H = "claude"
STATS_FILE = "stats-cache.json"
STATS_MAX_BYTES = 32 * 1024 * 1024
STATS_PREFIX = "cc-stats:"
STATS_FIRST_DAY = date(2020, 1, 1)
STATS_MAX_TOKENS = 10**12       # one day of one model; more than that is not a real figure
STATS_MAX_DAYS = 5000
STATS_MAX_MODELS = 64

_SKIP_PROMPT_PREFIXES = (
    "<command-", "<local-command", "Caveat:", "<system-reminder>", "[Request interrupted",
    "<bash-", "<user-memory", "This session is being continued",
)


def _iso_day(v) -> date | None:
    """``2026-03-04`` as a date; anything else (a longer string, a number, a bad day) is None."""
    if not isinstance(v, str) or len(v) != 10:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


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
        # Two config dirs can share one ``projects`` folder (a symlink): it is scanned once.
        seen: set[str] = set()
        uniq: list[Path] = []
        for d in self.dirs:
            try:
                k = str((d / "projects").resolve())
            except OSError:
                k = str(d / "projects")
            if k not in seen:
                seen.add(k)
                uniq.append(d)
        self.dirs = uniq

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
        active: dict[Path, str | None] = {}
        for cfg_dir in self.dirs:
            active[cfg_dir] = self._scan_accounts(store, cfg_dir)
            proj = cfg_dir / "projects"
            if not proj.is_dir():
                continue
            files = sorted(f for f in proj.rglob("*.jsonl") if paths.claude_rel_sid(f.relative_to(proj).parts))
            total = len(files)
            for i, f in enumerate(files):
                try:
                    st = os.stat(f)
                except OSError:
                    continue
                sig = (st.st_size, st.st_mtime)
                key = self._file_key(f, st)
                prev = store.file_state(key)
                legacy = prev is None
                if legacy:                       # state of a version that keyed files by their path
                    prev = store.file_state(str(f))
                if prev and prev["size"] == sig[0] and prev["mtime"] == sig[1]:
                    pst = json.loads(prev["state"]) if prev["state"] else {}
                    if legacy or pst.get("path") != str(f):      # the same file under a new name or place
                        pst["path"] = str(f)
                        store.set_file_state(key, sig[0], sig[1], prev["offset"], pst)
                        if legacy:
                            store.conn.execute("DELETE FROM files WHERE path=?", (str(f),))
                        rel = f.relative_to(proj).parts
                        if len(rel) == 2:
                            store.upsert_session(f"{H}:{paths.claude_rel_sid(rel)}", path=str(f))
                        store.conn.execute("DELETE FROM meta WHERE key LIKE 'claude:stats:%'")
                    continue
                # A file that got shorter was rewritten: read on from its end, never from 0 again, or
                # every token it already gave would be counted twice.
                offset = min(prev["offset"], sig[0]) if prev else 0
                state = json.loads(prev["state"]) if prev and prev["state"] and offset else {}
                progress(f"Claude Code  {i + 1}/{total}  {f.parent.name[-28:]}")
                uid, new_offset, state = self._scan_file(store, f, offset, state, cfg_dir)
                state["path"] = str(f)
                store.set_file_state(key, sig[0], sig[1], new_offset, state)
                if legacy:
                    store.conn.execute("DELETE FROM files WHERE path=?", (str(f),))
                # Same transaction as the rows: if the scan dies before the stats import, the next one redoes it.
                store.conn.execute("DELETE FROM meta WHERE key LIKE 'claude:stats:%'")
                if uid:
                    touched.add(uid)
                if i % 20 == 0:
                    store.commit()
        store.recompute_sessions(touched)
        store.commit()
        for cfg_dir in self.dirs:
            try:
                self._import_stats(store, cfg_dir, active.get(cfg_dir))
            except (OSError, ValueError, TypeError, OverflowError, RecursionError):
                continue            # the stats file is only a help: whatever is wrong with it, skip it
        store.commit()
        return touched

    # ---- days Claude Code has no transcripts for: its stats file -------------
    @staticmethod
    def _file_key(f: Path, st: os.stat_result) -> str:
        """What names a transcript in the file table: its device and inode, so a rename or a symlink to the
        same file is the same file. Where there is no inode, its resolved path."""
        if st.st_ino:
            return f"id:{st.st_dev}:{st.st_ino}"
        try:
            return "path:" + str(f.resolve())
        except OSError:
            return "path:" + str(f)

    @staticmethod
    def dir_key(store: Store, cfg_dir: Path) -> str:
        """A short name for a config dir that does not show its path (it ends up in synced uids).
        Salted with a random value of this index, so a peer cannot guess the path from it."""
        salt = store.get_meta("claude:salt")
        if salt is None:
            salt = uuid.uuid4().hex
            store.set_meta("claude:salt", salt)
        try:
            base = str(cfg_dir.resolve())
        except OSError:
            base = str(cfg_dir)
        return hashlib.sha256(f"{salt}:{base}".encode("utf-8", "replace")).hexdigest()[:10]

    @staticmethod
    def read_stats(cfg_dir: Path) -> dict[tuple[date, str], int] | None:
        """``{(local day, model): tokens}`` from ``stats-cache.json``, or None if it cannot be read.

        Only ``dailyModelTokens`` and ``lastComputedDate`` are read, and the file is untrusted: an entry
        that is not what it should be is skipped on its own, days outside 2020-01-01..today are skipped
        (a missing or bad ``lastComputedDate`` means today), a value is held to STATS_MAX_TOKENS, and
        nothing from the file is ever logged.
        """
        f = cfg_dir / STATS_FILE
        try:
            if not f.is_file() or f.stat().st_size > STATS_MAX_BYTES:
                return None
            data = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("dailyModelTokens"), list):
            return None
        today = date.today()
        last = _iso_day(data.get("lastComputedDate"))
        last = min(last, today) if last is not None and last >= STATS_FIRST_DAY else today
        out: dict[tuple[date, str], int] = {}
        for entry in data["dailyModelTokens"][:STATS_MAX_DAYS]:
            if not isinstance(entry, dict):
                continue
            day, by = _iso_day(entry.get("date")), entry.get("tokensByModel")
            if day is None or not STATS_FIRST_DAY <= day <= last or not isinstance(by, dict):
                continue
            for model, n in list(by.items())[:STATS_MAX_MODELS]:
                if isinstance(model, str) and 0 < len(model) <= 200 and type(n) is int and n >= 0:
                    out[(day, model)] = min(n, STATS_MAX_TOKENS)
        return out

    def _import_stats(self, store: Store, cfg_dir: Path, account: str | None) -> None:
        """Store the tokens Claude Code counted for a day that mntr has not seen in transcripts, as estimated.

        For each local day D and model M that the stats file lists: estimate = max(0, stats - the tokens
        mntr counted itself for D and M under this config dir). It is recomputed on every scan, so it
        shrinks as more transcripts are read and the sum stays at the stats figure. A file that cannot be
        read, or that no longer lists a day, changes nothing: an imported day is kept. The whole amount
        goes in ``cache_read`` (the file has no split; that is most of what Claude Code counts), at local
        noon of D, under the dir's account or ``claude:unknown``, with ``est=1``.
        """
        f = cfg_dir / STATS_FILE
        try:
            st = f.stat()
            sig = f"{st.st_size}:{st.st_mtime}"
        except OSError:
            return
        key = self.dir_key(store, cfg_dir)
        meta_key = f"claude:stats:{key}"
        if store.get_meta(meta_key) == sig:
            return
        stats = self.read_stats(cfg_dir)
        prefix = f"{STATS_PREFIX}{key}:"
        if stats is not None:
            self._forget_moved_dirs(store, cfg_dir, key)
            acct = f"{H}:{account or 'unknown'}"
            ours = self._transcript_tokens(store, cfg_dir)
            desired: dict[tuple[str, str, int, str], int] = {}
            for (day, model), n in stats.items():
                hour = hour_of(datetime.combine(day, dtime(12)).timestamp())
                desired[(f"{prefix}{day.isoformat()}", model, hour, acct)] = max(0, n - ours.get((day, model), 0))
            store.replace_estimated(prefix, H, desired)
        store.set_meta(meta_key, sig)

    @staticmethod
    def _forget_moved_dirs(store: Store, cfg_dir: Path, key: str) -> None:
        """A config dir seen for the first time under this name replaces one that is gone from disk (it was
        renamed): the old name's estimates are set to 0, or they would be counted beside the new ones."""
        here = f"claude:dir:{key}"
        if store.get_meta(here) is not None:
            return
        for k, old in store.conn.execute("SELECT key, value FROM meta WHERE key LIKE 'claude:dir:%'").fetchall():
            if not os.path.isdir(old):
                store.replace_estimated(f"{STATS_PREFIX}{k[len('claude:dir:'):]}:", H, {}, zero_rest=True)
                store.conn.execute("DELETE FROM meta WHERE key=?", (k,))
        try:
            store.set_meta(here, str(cfg_dir.resolve()))
        except OSError:
            store.set_meta(here, str(cfg_dir))

    def _transcript_tokens(self, store: Store, cfg_dir: Path) -> dict[tuple[date, str], int]:
        """Tokens mntr read from this config dir's transcripts (this device), per local day and model."""
        prefix = str(cfg_dir / "projects") + os.sep
        like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        orphan = " OR s.path IS NULL" if len(self.dirs) == 1 else ""
        out: dict[tuple[date, str], int] = {}
        for hour, model, n in store.conn.execute(
            "SELECT u.hour, u.model, sum(u.input+u.output+u.cache_read+u.cache_write) FROM usage u "
            "JOIN sessions s ON s.uid=u.uid WHERE u.harness=? AND u.device='' AND u.est=0 AND s.device='' "
            f"AND (s.path LIKE ? ESCAPE '\\'{orphan}) GROUP BY 1,2", (H, like)):
            k = (datetime.fromtimestamp(hour).date(), model)
            out[k] = out.get(k, 0) + int(n or 0)
        return out

    def _scan_file(self, store: Store, f: Path, offset: int, state: dict, cfg_dir: Path):
        rel = f.relative_to(cfg_dir / "projects").parts
        sid = paths.claude_rel_sid(rel) or f.stem
        is_sub = len(rel) > 2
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
                # Tokens count on every line. Cost and the request count only on the first line of a reply.
                key = f"c:{msg.get('id')}:{d.get('requestId')}"
                first = msg.get("id") is not None and store.seen_add(key)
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
                c = d.get("costUSD") if first else 0.0
                if c is None:
                    c = pricing.cost(
                        model, input=inp, output=out, cache_read=cr, cache_write_5m=cw_5m,
                        cache_write_1h=cw_1h, fast=usage.get("speed") == "fast",
                    ) or 0.0
                row_acct = d.get("accountUuid") or account
                pending.append((row_acct, model, ts, inp, out, cr, cw_total, reasoning, float(c), 1 if first else 0))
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
        for (a, model, ts, inp, out, cr, cw, rs, c, req) in pending:
            store.add_usage(
                uid, H, acct_key(a or account), model, ts, input=inp, output=out, cache_read=cr,
                cache_write=cw, reasoning=rs, cost=c, requests=req,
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
