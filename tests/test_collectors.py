import json
import sqlite3
import time
from pathlib import Path

import pytest

from agentmon.collectors.claude import ClaudeCollector
from agentmon.collectors.codex import CodexCollector
from agentmon.collectors.opencode import OpenCodeCollector
from agentmon.query import Filters, Query
from agentmon.store import Store

NOW = time.time()


def iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(ts))


def write_jsonl(path: Path, records: list[dict], mode: str = "w") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode) as fh:
        for r in records:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")


def assistant(sid, mid, req, ts, model="claude-opus-5-5", inp=10, out=100, cr=1000, cw=0, **extra):
    return {
        "type": "assistant", "sessionId": sid, "timestamp": iso(ts), "requestId": req, "cwd": "/work/proj",
        "gitBranch": "main", "version": "9.9.9",
        "message": {"id": mid, "model": model, "usage": {
            "input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
            "cache_creation_input_tokens": cw}},
        **extra,
    }


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "idx.sqlite")


def test_claude_counts_every_line_once_per_reply_for_requests_and_attributes_accounts(tmp_path, store):
    cfg = tmp_path / ".claude"
    sid = "s1"
    f = cfg / "projects" / "-work-proj" / f"{sid}.jsonl"
    t = NOW - 7200
    write_jsonl(f, [
        {"type": "user", "sessionId": sid, "timestamp": iso(t), "cwd": "/work/proj",
         "message": {"role": "user", "content": "build the monitor"}},
        assistant(sid, "m1", "r1", t + 1),
        assistant(sid, "m1", "r1", t + 2),  # same message streamed as a second content block
        {"type": "session-owner", "accountUuid": "acct-A", "sessionId": sid},
        assistant(sid, "m2", "r2", t + 60, inp=5, out=50, cr=500),
        {"type": "session-owner", "accountUuid": "acct-B", "sessionId": sid},  # /login switch mid-session
        assistant(sid, "m3", "r3", t + 120, inp=1, out=1, cr=1),
        {"type": "ai-title", "aiTitle": "Monitor TUI", "sessionId": sid},
    ])
    ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)
    s = store.get_session(f"claude:{sid}")
    assert s["title"] == "Monitor TUI"
    assert s["first_prompt"] == "build the monitor"
    assert s["requests"] == 3  # m1 counted once
    assert s["output"] == 100 + 100 + 50 + 1  # tokens on every line
    assert s["project"] == "/work/proj"
    by_acct = dict(store.conn.execute("SELECT account, sum(output) FROM usage GROUP BY account").fetchall())
    # rows before the first owner record belong to the first owner
    assert by_acct == {"claude:acct-A": 250, "claude:acct-B": 1}
    assert s["cost"] > 0 and s["cost_source"] == "estimated"


def test_claude_incremental_append_and_subagents(tmp_path, store):
    cfg = tmp_path / ".claude"
    sid = "s2"
    f = cfg / "projects" / "p" / f"{sid}.jsonl"
    t = NOW - 3600
    write_jsonl(f, [{"type": "session-owner", "accountUuid": "acct-A", "sessionId": sid}, assistant(sid, "a", "1", t)])
    col = ClaudeCollector(dirs=[cfg])
    col.scan(store, lambda m: None)
    assert store.get_session(f"claude:{sid}")["requests"] == 1
    # append more + a subagent transcript
    write_jsonl(f, [assistant(sid, "b", "2", t + 10)], mode="a")
    write_jsonl(cfg / "projects" / "p" / sid / "subagents" / "agent-x.jsonl",
                [assistant(sid, "c", "3", t + 20, model="claude-haiku-5-5", isSidechain=True)])
    col.scan(store, lambda m: None)
    s = store.get_session(f"claude:{sid}")
    assert s["requests"] == 3
    models = {r[0] for r in store.conn.execute("SELECT model FROM usage WHERE uid=?", (f"claude:{sid}",))}
    assert models == {"claude-opus-5-5", "claude-haiku-5-5"}
    # rescanning unchanged files is a no-op
    col.scan(store, lambda m: None)
    assert store.get_session(f"claude:{sid}")["requests"] == 3
    # subagent usage inherits the parent's account
    accts = {r[0] for r in store.conn.execute("SELECT account FROM usage")}
    assert accts == {"claude:acct-A"}


def test_claude_partial_last_line_is_retried(tmp_path, store):
    cfg = tmp_path / ".claude"
    f = cfg / "projects" / "p" / "s3.jsonl"
    f.parent.mkdir(parents=True)
    line = json.dumps(assistant("s3", "z", "9", NOW - 100))
    f.write_text(line[:40])  # writer is mid-line
    col = ClaudeCollector(dirs=[cfg])
    col.scan(store, lambda m: None)
    assert store.conn.execute("SELECT count(*) FROM usage").fetchone()[0] == 0
    f.write_text(line + "\n")
    col.scan(store, lambda m: None)
    assert store.get_session("claude:s3")["requests"] == 1


def make_opencode_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE project(id text primary key, worktree text, name text);
    CREATE TABLE session_v2(id text primary key, project_id text, parent_id text, directory text, title text,
      model text, cost real, agent text, summary_additions int, summary_deletions int, summary_files int,
      time_archived int, time_created int, time_updated int);
    CREATE TABLE session_message(id text primary key, session_id text, type text, seq int, time_created int,
      time_updated int, data text);
    """)
    ms = int((NOW - 5000) * 1000)
    conn.execute("INSERT INTO project VALUES('p1','/repo','repo')")
    conn.execute("INSERT INTO session_v2 VALUES('root','p1',NULL,'/repo','Fix bug',?,0,'build',3,1,2,NULL,?,?)",
                 (json.dumps({"id": "big-model", "providerID": "meta"}), ms, ms + 1000))
    conn.execute("INSERT INTO session_v2 VALUES('child','p1','root','/repo','subagent',NULL,0,'explore',0,0,0,NULL,?,?)",
                 (ms + 10, ms + 2000))
    for i, (sid, cost) in enumerate([("root", 0.5), ("child", 0.25)]):
        conn.execute("INSERT INTO session_message VALUES(?,?,?,?,?,?,?)", (
            f"m{i}", sid, "assistant", i, ms + i, ms + i,
            json.dumps({"model": {"id": "big-model", "providerID": "meta"}, "cost": cost,
                        "tokens": {"input": 10, "output": 20, "reasoning": 5, "cache": {"read": 100, "write": 0}},
                        "content": [{"type": "text", "text": "x" * 50}]})))
    conn.execute("INSERT INTO session_message VALUES('u0','root','user',-1,?,?,?)",
                 (ms, ms, json.dumps({"text": "please fix the bug"})))
    conn.commit()
    conn.close()


def test_opencode_rolls_subagents_into_root(tmp_path, store):
    db = tmp_path / "opencode.db"
    make_opencode_db(db)
    OpenCodeCollector(dbs=[db]).scan(store, lambda m: None)
    s = store.get_session("opencode:root")
    assert store.get_session("opencode:child") is None
    assert s["account"] == "opencode:meta"
    assert s["output"] == 40 and s["cache_read"] == 200
    assert abs(s["cost"] - 0.75) < 1e-9 and s["cost_source"] == "reported"
    assert s["first_prompt"] == "please fix the bug"
    assert json.loads(s["extra"])["subagents"] == 1
    # second scan with nothing changed adds nothing
    OpenCodeCollector(dbs=[db]).scan(store, lambda m: None)
    assert store.get_session("opencode:root")["output"] == 40


def test_codex_token_deltas_and_rate_limits(tmp_path, store):
    home = tmp_path / ".codex"
    f = home / "sessions" / "2026" / "01" / "01" / "rollout-2026-01-01T00-00-00-abc.jsonl"
    t = NOW - 4000
    tc = lambda ts, i, c, o: {"timestamp": iso(ts), "type": "event_msg", "payload": {  # noqa: E731
        "type": "token_count",
        "info": {"total_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o,
                                       "reasoning_output_tokens": 0}},
        "rate_limits": {"plan_type": "plus", "primary": {"used_percent": 25.0, "window_minutes": 300,
                                                         "resets_at": int(NOW + 3600)}}}}
    write_jsonl(f, [
        {"timestamp": iso(t), "type": "session_meta", "payload": {"id": "abc", "cwd": "/repo", "cli_version": "1"}},
        {"timestamp": iso(t), "type": "turn_context", "payload": {"model": "gpt-5.5"}},
        {"timestamp": iso(t + 1), "type": "event_msg", "payload": {"type": "user_message", "message": "hello"}},
        tc(t + 2, 1000, 800, 50),
        tc(t + 3, 1000, 800, 50),  # duplicate cumulative event -> no new usage
        tc(t + 4, 3000, 2500, 80),
    ])
    CodexCollector(home=home).scan(store, lambda m: None)
    s = store.get_session("codex:abc")
    assert s["cache_read"] == 2500 and s["input"] == 500 and s["output"] == 80
    assert s["first_prompt"] == "hello"
    acct = store.conn.execute("SELECT plan, quota FROM accounts WHERE key='codex:default'").fetchone()
    assert acct["plan"] == "plus"
    assert json.loads(acct["quota"])["buckets"][0]["remaining"] == pytest.approx(0.75)


def test_query_filters(tmp_path, store):
    for i, (h, a, m) in enumerate([("claude", "claude:a", "opus"), ("claude", "claude:b", "sonnet"),
                                   ("opencode", "opencode:meta", "muse")]):
        uid = f"{h}:s{i}"
        store.upsert_session(uid, harness=h, sid=f"s{i}", account=a, project=f"/p{i}", title=f"t{i}",
                             started=NOW - 100, updated=NOW - 50)
        store.add_usage(uid, h, a, m, NOW - 100, input=1, output=10 * (i + 1))
    store.recompute_sessions([f"claude:s0", "claude:s1", "opencode:s2"])
    store.commit()
    q = Query(store.reader())
    f = Filters.for_range("24h")
    assert q.kpis(f)["sessions"] == 3
    assert q.kpis(f.only("harnesses", "claude"))["output"] == 30
    assert q.kpis(f.only("accounts", "claude:b"))["output"] == 20
    assert [s["sid"] for s in q.sessions(f.only("models", "muse"))] == ["s2"]
    assert [s["sid"] for s in q.sessions(Filters.for_range("24h", search="t1"))] == ["s1"]
    assert q.kpis(Filters(range="x", since=NOW - 10 * 86400, until=NOW - 9 * 86400))["sessions"] == 0
    assert {t["key"] for t in q.top(f, "project")} == {"/p0", "/p1", "/p2"}
    # toggling the same value twice clears the filter
    assert f.only("models", "x").only("models", "x").models is None
