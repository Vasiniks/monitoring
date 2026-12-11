"""Claude tokens on every line, history that survives, and days imported from stats-cache.json (demo data only)."""

import json
import os
import sqlite3
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

import pytest

from agentmon import paths
from agentmon.collectors.claude import ClaudeCollector
from agentmon.query import Filters, Query
from agentmon.store import SCHEMA_VERSION, Store, hour_of

NOW = time.time()
MODEL = "claude-opus-5-5"


def iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(ts))


def write(path: Path, records: list[dict], mode: str = "w") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode) as fh:
        for r in records:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")


def line(sid, mid, req, ts, kind="text", model=MODEL, inp=10, out=100, cr=1000, cw=0):
    return {"type": "assistant", "sessionId": sid, "timestamp": iso(ts), "requestId": req, "cwd": "/work/demo",
            "message": {"id": mid, "model": model, "content": [{"type": kind}], "usage": {
                "input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
                "cache_creation_input_tokens": cw}}}


def scan(store, cfg):
    return ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)


def totals(store, where="1"):
    r = store.conn.execute(
        f"SELECT sum(input+output+cache_read+cache_write), sum(cost), sum(requests) FROM usage WHERE {where}").fetchone()
    return tuple(x or 0 for x in r)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "idx.sqlite")


@pytest.fixture
def cfg(tmp_path):
    d = tmp_path / ".claude"
    (d / "projects").mkdir(parents=True)
    return d


def local_noon_hour(d: date) -> int:
    return hour_of(datetime.combine(d, dtime(12)).timestamp())


# ---- A: every line counts for tokens, once per reply for cost and requests ----

def test_reply_split_in_three_lines_counts_tokens_3x_and_cost_requests_1x(cfg, store):
    f = cfg / "projects" / "p" / "s1.jsonl"
    t = NOW - 7200
    write(f, [line("s1", "m1", "r1", t, "thinking"), line("s1", "m1", "r1", t + 1, "tool_use"),
              line("s1", "m1", "r1", t + 2, "tool_use")])
    scan(store, cfg)
    tokens, cost, reqs = totals(store)
    assert tokens == 3 * (10 + 100 + 1000)
    assert reqs == 1
    # the cost of one line alone, in a store of its own
    other = Store(cfg.parent / "one.sqlite")
    g = cfg / "projects" / "q" / "s2.jsonl"
    write(g, [line("s2", "m9", "r9", t)])
    ClaudeCollector(dirs=[cfg]).scan(other, lambda m: None)
    one = totals(other, "uid='claude:s2'")
    assert one[0] == 1110 and one[2] == 1 and cost == pytest.approx(one[1]) and cost > 0
    # a rescan, an unchanged file, and a restart add nothing
    before = totals(store, "uid='claude:s1'")
    scan(store, cfg)
    scan(Store(store.path), cfg)
    assert totals(store, "uid='claude:s1'") == before


def test_incremental_append_counts_only_new_lines_and_a_shorter_file_is_not_reread(cfg, store):
    f = cfg / "projects" / "p" / "s1.jsonl"
    t = NOW - 3600
    write(f, [line("s1", "m1", "r1", t), line("s1", "m1", "r1", t + 1)])
    scan(store, cfg)
    write(f, [line("s1", "m1", "r1", t + 2), line("s1", "m2", "r2", t + 3)], "a")
    scan(store, cfg)
    tokens, _, reqs = totals(store)
    assert tokens == 4 * 1110 and reqs == 2
    write(f, [line("s1", "m1", "r1", t)])          # rewritten shorter: must not be counted again
    scan(store, cfg)
    assert totals(store)[0] == 4 * 1110


def test_workflow_subagent_transcripts_are_scanned_into_the_session(cfg, store):
    t = NOW - 3600
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", t)])
    write(cfg / "projects" / "p" / "s1" / "subagents" / "workflows" / "wf_1" / "agent-a.jsonl",
          [line("s1", "w1", "q1", t + 5, inp=1, out=1, cr=1)])
    write(cfg / "projects" / "p" / "s1" / "subagents" / "agent-b.jsonl", [line("s1", "w2", "q2", t + 6, inp=2, out=2, cr=2)])
    write(cfg / "projects" / "p" / "notes" / "loose" / "x.jsonl", [line("zz", "w3", "q3", t + 7)])   # not a transcript
    scan(store, cfg)
    assert totals(store, "uid='claude:s1'")[0] == 1110 + 3 + 6
    assert store.conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1


# ---- B: history survives ----

def _downgrade_to_4(path: Path) -> None:
    c = sqlite3.connect(path)
    c.execute("DROP INDEX IF EXISTS usage_est")
    c.execute("ALTER TABLE usage DROP COLUMN est")
    c.execute("PRAGMA user_version=4")
    c.commit()
    c.close()


def test_schema_4_store_opens_at_5_with_its_rows(tmp_path):
    p = tmp_path / "old.sqlite"
    s = Store(p)
    s.upsert_session("claude:gone", harness="claude", sid="gone", account="claude:a", started=1.0, updated=2.0)
    s.add_usage("claude:gone", "claude", "claude:a", MODEL, 1_700_000_000, input=1, output=2, cache_read=3, cost=0.5)
    s.commit()
    epoch = s.epoch
    s.conn.close()
    _downgrade_to_4(p)
    n = Store(p)
    assert n.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 5
    assert totals(n) == (6, 0.5, 1)
    assert n.get_session("claude:gone") is not None
    assert n.conn.execute("SELECT est FROM usage").fetchone()[0] == 0
    assert n.epoch == epoch


def test_schema_4_claude_tokens_are_recounted_per_line_but_cost_and_requests_stay(cfg, tmp_path):
    p = tmp_path / "old.sqlite"
    s = Store(p)
    f = cfg / "projects" / "p" / "s1.jsonl"
    t = NOW - 7200
    write(f, [line("s1", "m1", "r1", t), line("s1", "m1", "r1", t + 1)])
    scan(s, cfg)
    cost, reqs = totals(s)[1], totals(s)[2]
    s.conn.execute("UPDATE usage SET input=10,output=100,cache_read=1000")     # what version 4 would have counted
    s.conn.execute("UPDATE files SET path=?", (str(f),))                         # and it keyed files by path
    s.commit()
    s.conn.close()
    _downgrade_to_4(p)
    n = Store(p)
    assert totals(n)[0] == 0 and n.file_state(str(f)) is None
    scan(n, cfg)
    assert totals(n) == (2 * 1110, pytest.approx(cost), reqs)


def test_a_deleted_transcript_leaves_its_rows(cfg, store):
    f = cfg / "projects" / "p" / "s1.jsonl"
    write(f, [line("s1", "m1", "r1", NOW - 3600)])
    scan(store, cfg)
    before = totals(store)
    f.unlink()
    scan(store, cfg)
    scan(Store(store.path), cfg)
    assert totals(store) == before and before[0] > 0
    assert store.get_session("claude:s1") is not None


# ---- C: days from stats-cache.json ----

def day_ago(n: int) -> date:
    return (datetime.fromtimestamp(NOW) - timedelta(days=n)).date()


def stats_file(cfg: Path, days: dict, last: date | None = None):
    """``days``: {date: {model: tokens}}."""
    body = {"version": 3, "lastComputedDate": (last or max(days)).isoformat(),
            "dailyModelTokens": [{"date": d.isoformat(), "tokensByModel": m} for d, m in sorted(days.items())],
            "modelUsage": {"ignored": {"inputTokens": 1}}}
    (cfg / "stats-cache.json").write_text(json.dumps(body))


def est_rows(store):
    return {(r["uid"].rsplit(":", 1)[1], r["model"]): r for r in store.conn.execute(
        "SELECT * FROM usage WHERE est=1 AND cache_read>0")}


def at_local_noon(d: date) -> float:
    return datetime.combine(d, dtime(12)).timestamp()


def test_a_day_with_no_transcripts_is_imported_in_full_and_marked(cfg, store):
    d = day_ago(40)
    stats_file(cfg, {d: {MODEL: 5_000, "other-model": 70}})
    scan(store, cfg)
    rows = est_rows(store)
    assert set(rows) == {(d.isoformat(), MODEL), (d.isoformat(), "other-model")}
    r = rows[(d.isoformat(), MODEL)]
    assert r["cache_read"] == 5_000 and r["input"] == r["output"] == r["cache_write"] == 0
    assert r["cost"] == 0 and r["requests"] == 0 and r["est"] == 1 and r["device"] == ""
    assert r["hour"] == local_noon_hour(d) and r["account"] == "claude:unknown"
    assert r["uid"].startswith("cc-stats:") and str(cfg) not in r["uid"]


def test_a_day_fully_in_transcripts_adds_nothing_and_a_partial_day_adds_the_difference(cfg, store):
    full, part = day_ago(3), day_ago(4)
    write(cfg / "projects" / "p" / "s1.jsonl", [
        line("s1", "m1", "r1", at_local_noon(full) + 5, inp=0, out=0, cr=2_000),
        line("s1", "m2", "r2", at_local_noon(part) + 5, inp=0, out=0, cr=300)])
    stats_file(cfg, {full: {MODEL: 2_000}, part: {MODEL: 1_000}}, last=day_ago(1))
    scan(store, cfg)
    rows = est_rows(store)
    assert set(rows) == {(part.isoformat(), MODEL)} and rows[(part.isoformat(), MODEL)]["cache_read"] == 700
    # stats lower than what we have: nothing, never negative
    stats_file(cfg, {full: {MODEL: 10}, part: {MODEL: 1_000}}, last=day_ago(1))
    scan(store, cfg)
    assert set(est_rows(store)) == {(part.isoformat(), MODEL)}


def test_the_estimate_shrinks_as_transcripts_arrive_and_the_total_stays_at_stats(cfg, store):
    d = day_ago(5)
    f = cfg / "projects" / "p" / "s1.jsonl"
    write(f, [line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=400)])
    stats_file(cfg, {d: {MODEL: 1_000}}, last=day_ago(1))

    def day_total():
        return store.conn.execute("SELECT sum(input+output+cache_read+cache_write) FROM usage").fetchone()[0]

    scan(store, cfg)
    assert est_rows(store)[(d.isoformat(), MODEL)]["cache_read"] == 600 and day_total() == 1_000
    write(f, [line("s1", "m2", "r2", at_local_noon(d) + 60, inp=0, out=0, cr=250)], "a")
    scan(store, cfg)
    assert est_rows(store)[(d.isoformat(), MODEL)]["cache_read"] == 350 and day_total() == 1_000
    scan(store, cfg)
    scan(Store(store.path), cfg)
    assert day_total() == 1_000
    write(f, [line("s1", "m3", "r3", at_local_noon(d) + 120, inp=0, out=0, cr=900)], "a")
    scan(store, cfg)
    assert (d.isoformat(), MODEL) not in est_rows(store)        # now more than stats: estimate is 0, not negative
    assert store.conn.execute("SELECT count(*) FROM usage WHERE est=1 AND cache_read<0").fetchone()[0] == 0


def test_days_after_last_computed_date_are_not_imported(cfg, store):
    stats_file(cfg, {day_ago(9): {MODEL: 10}, day_ago(2): {MODEL: 99}}, last=day_ago(8))
    scan(store, cfg)
    assert set(est_rows(store)) == {(day_ago(9).isoformat(), MODEL)}


def test_the_estimate_goes_under_the_dirs_account(cfg, store):
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-Z", "emailAddress": "demo@example.com"}}))
    stats_file(cfg, {day_ago(30): {MODEL: 11}})
    scan(store, cfg)
    assert [r["account"] for r in est_rows(store).values()] == ["claude:acct-Z"]


def test_malformed_stats_files_and_entries_are_skipped(cfg, store):
    ok = day_ago(20)
    (cfg / "stats-cache.json").write_text(json.dumps({
        "lastComputedDate": day_ago(1).isoformat(),
        "dailyModelTokens": [
            "junk", None, {"date": 5, "tokensByModel": {MODEL: 1}}, {"date": "2026-13-45", "tokensByModel": {MODEL: 1}},
            {"date": ok.isoformat(), "tokensByModel": "no"},
            {"date": ok.isoformat(), "tokensByModel": {MODEL: 7, "bad": -3, "float": 1.5, "str": "9", "": 4, "b": True,
                                                          "huge": 2 ** 70, "null": None, "ok2": 8}},
        ]}))
    scan(store, cfg)
    assert {(k[1], v["cache_read"]) for k, v in est_rows(store).items()} == {(MODEL, 7), ("ok2", 8), ("huge", 10 ** 12)}
    for bad in ("not json", "[]", "null", json.dumps({"dailyModelTokens": [], "lastComputedDate": 3}),
                json.dumps({"lastComputedDate": "2026-01-01", "dailyModelTokens": {"a": 1}}), "{" * 50000):
        (cfg / "stats-cache.json").write_text(bad)
        scan(store, cfg)                                   # no error
    assert set(est_rows(store)) == {(ok.isoformat(), m) for m in (MODEL, "ok2", "huge")}   # the imported days stay


def test_a_missing_stats_file_is_a_no_op(cfg, store):
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    scan(store, cfg)
    assert store.conn.execute("SELECT count(*) FROM usage WHERE est=1").fetchone()[0] == 0


def test_unchanged_estimate_does_not_get_a_new_rev(cfg, store):
    stats_file(cfg, {day_ago(30): {MODEL: 11}})
    scan(store, cfg)
    rev = store.conn.execute("SELECT rev FROM usage WHERE est=1").fetchone()[0]
    (cfg / "stats-cache.json").touch()
    scan(store, cfg)
    assert store.conn.execute("SELECT rev FROM usage WHERE est=1").fetchone()[0] == rev


def test_a_day_in_a_zone_with_a_half_hour_offset_is_still_a_day(cfg, store):
    # local noon is hour-aligned even when the offset is not: the row lands on that local day
    d = day_ago(12)
    stats_file(cfg, {d: {MODEL: 5}})
    scan(store, cfg)
    h = store.conn.execute("SELECT hour FROM usage WHERE est=1").fetchone()[0]
    assert datetime.fromtimestamp(h).date() == d and h % 3600 == 0


# ---- sync keeps the flag (no socket) ----

def test_the_estimated_flag_travels_with_the_row_and_nothing_private_does(cfg, tmp_path, store):
    stats_file(cfg, {day_ago(30): {MODEL: 123}})
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    scan(store, cfg)
    payload = store.export_since(0, 1000)
    est = [u for u in payload["usage"] if u["est"]]
    assert len(est) == 1 and est[0]["cache_read"] == 123
    assert [u["est"] for u in payload["usage"] if not u["est"]] == [0]
    assert str(cfg) not in json.dumps(payload) and "/work/demo" not in json.dumps(payload)
    peer = Store(tmp_path / "peer.sqlite", device_id="peer-1")
    peer.apply_peer(store.device_id, json.loads(json.dumps(payload)))
    rows = peer.conn.execute("SELECT uid, est, device, cache_read FROM usage ORDER BY est").fetchall()
    assert [(r["est"], r["device"]) for r in rows] == [(0, store.device_id), (1, store.device_id)]
    assert rows[1]["uid"].startswith(f"{store.device_id}/cc-stats:") and rows[1]["cache_read"] == 123
    # a shrink on the origin reaches the peer, and the flag stays
    write(cfg / "projects" / "p" / "s2.jsonl", [line("s2", "m2", "r2", at_local_noon(day_ago(30)), inp=0, out=0, cr=23)])
    scan(store, cfg)
    peer.apply_peer(store.device_id, store.export_since(payload["rev"], 1000))
    assert peer.conn.execute("SELECT est, cache_read FROM usage WHERE est=1").fetchone()[:] == (1, 100)


def test_a_peer_from_before_the_flag_sends_none_and_its_rows_are_not_estimated(tmp_path):
    peer = Store(tmp_path / "peer.sqlite", device_id="peer-1")
    row = {"uid": "claude:x", "model": MODEL, "hour": 3600, "harness": "claude", "account": "claude:a", "input": 1,
           "output": 1, "cache_read": 1, "cache_write": 0, "reasoning": 0, "requests": 1, "cost": 0.0}
    peer.apply_peer("other-1", {"usage": [row]})
    assert peer.conn.execute("SELECT est FROM usage").fetchone()[0] == 0
    with pytest.raises(ValueError):
        peer.apply_peer("other-1", {"usage": [{**row, "est": "yes"}]})


# ---- the query layer says how much is estimated ----

def test_queries_expose_the_estimated_part(cfg, store):
    d = day_ago(30)
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600, inp=0, out=0, cr=1_000)])
    stats_file(cfg, {d: {MODEL: 5_000}})
    scan(store, cfg)
    q = Query(store.conn)
    f = Filters(range="all")
    assert q.alltime(f)["tokens"] == 6_000 and q.alltime(f)["estimated"] == 5_000
    assert q.kpis(f)["estimated"] == 5_000
    assert q.kpis(Filters.for_range("7d", NOW))["estimated"] == 0
    assert q.account_estimated(f) == {"claude:unknown": 5_000}
    assert q.estimated_days(f, 60, NOW) == {d: 5_000}
    assert q.devices(f)[0]["estimated"] == 5_000
    assert [a["estimated"] for a in q.accounts(f, NOW)] == [5_000]


# ---- fix round 1 ----

def test_a_projects_folder_shared_by_two_config_dirs_counts_once(tmp_path, cfg, store):
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    other = tmp_path / ".claude-b"
    other.mkdir()
    (other / "projects").symlink_to(cfg / "projects")
    ClaudeCollector(dirs=[cfg, other]).scan(store, lambda m: None)
    ClaudeCollector(dirs=[other, cfg]).scan(store, lambda m: None)
    assert totals(store)[0] == 1110


def test_a_renamed_config_dir_does_not_count_again_tokens_or_estimates(tmp_path, cfg, store):
    d = day_ago(40)
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    stats_file(cfg, {d: {MODEL: 5_000}})
    scan(store, cfg)
    total = store.conn.execute("SELECT sum(input+output+cache_read+cache_write) FROM usage").fetchone()[0]
    assert total == 1110 + 5000
    new = tmp_path / ".claude-renamed"
    cfg.rename(new)
    scan(store, new)
    scan(store, new)
    assert store.conn.execute("SELECT sum(input+output+cache_read+cache_write) FROM usage").fetchone()[0] == total
    assert store.get_session("claude:s1")["path"].startswith(str(new))
    # and what is appended afterwards is read from where it stopped
    write(new / "projects" / "p" / "s1.jsonl", [line("s1", "m2", "r2", NOW - 60)], "a")
    scan(store, new)
    assert totals(store, "est=0")[0] == 2220


def test_a_stats_file_that_goes_missing_or_breaks_keeps_the_imported_days(cfg, store):
    d = day_ago(30)
    stats_file(cfg, {d: {MODEL: 500}})
    scan(store, cfg)
    want = {(d.isoformat(), MODEL)}
    f = cfg / "stats-cache.json"
    good = f.read_text()
    f.unlink()
    scan(store, cfg)
    assert set(est_rows(store)) == want
    f.write_text(good[: len(good) // 2])                              # a truncated write
    scan(store, cfg)
    assert set(est_rows(store)) == want
    f.write_text(json.dumps({"dailyModelTokens": [{"date": day_ago(29).isoformat(), "tokensByModel": {MODEL: 9}}]}))
    scan(store, cfg)                                                  # no lastComputedDate: still read, nothing zeroed
    assert set(est_rows(store)) == want | {(day_ago(29).isoformat(), MODEL)}
    f.write_text(json.dumps({"lastComputedDate": day_ago(1).isoformat(), "dailyModelTokens": [
        {"date": day_ago(2).isoformat(), "tokensByModel": {MODEL: 4}}]}))   # rebuilt with recent days only
    scan(store, cfg)
    assert est_rows(store)[(d.isoformat(), MODEL)]["cache_read"] == 500
    assert not store.conn.execute("SELECT 1 FROM usage WHERE est=1 AND cache_read=0 AND hour=?",
                                  (local_noon_hour(d),)).fetchone()


def test_a_listed_day_still_shrinks_as_transcripts_cover_it_and_the_account_can_change(cfg, store):
    d = day_ago(6)
    stats_file(cfg, {d: {MODEL: 1_000}}, last=day_ago(1))
    scan(store, cfg)
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-Q"}}))
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=300)])
    scan(store, cfg)
    assert [(r["account"], r["cache_read"]) for r in est_rows(store).values()] == [("claude:acct-Q", 700)]
    assert store.conn.execute("SELECT sum(cache_read) FROM usage WHERE est=1").fetchone()[0] == 700


def test_a_scan_that_dies_before_the_stats_import_is_repaired_by_the_next(cfg, store, monkeypatch):
    d = day_ago(5)
    f = cfg / "projects" / "p" / "s1.jsonl"
    write(f, [line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=400)])
    stats_file(cfg, {d: {MODEL: 1_000}}, last=day_ago(1))
    scan(store, cfg)
    write(f, [line("s1", "m2", "r2", at_local_noon(d) + 9, inp=0, out=0, cr=600)], "a")

    def boom(*a, **k):
        raise RuntimeError("killed")

    with monkeypatch.context() as m:
        m.setattr(ClaudeCollector, "_import_stats", boom)
        with pytest.raises(RuntimeError):
            scan(store, cfg)
    scan(Store(store.path), cfg)                                      # nothing changed on disk since
    assert Store(store.path).conn.execute("SELECT sum(input+output+cache_read+cache_write) FROM usage").fetchone()[0] == 1_000


def test_untrusted_stats_entries_are_skipped_one_by_one_and_capped(cfg, store):
    good = day_ago(10)
    entries = [
        {"date": "0001-01-01", "tokensByModel": {MODEL: 5}},
        {"date": "9999-12-31", "tokensByModel": {MODEL: 10 ** 15}},
        {"date": "2019-12-31", "tokensByModel": {MODEL: 5}},
        {"date": (date.today() + timedelta(days=1)).isoformat(), "tokensByModel": {MODEL: 5}},
        {"date": good.isoformat(), "tokensByModel": {MODEL: 2 ** 53 - 1, "second": 7}},
    ] + [{"date": (date(2021, 1, 1) + timedelta(days=i)).isoformat(), "tokensByModel": {MODEL: 2 ** 53 - 1}}
         for i in range(1100)]
    (cfg / "stats-cache.json").write_text(json.dumps({"lastComputedDate": "9999-12-31", "dailyModelTokens": entries}))
    scan(store, cfg)
    rows = est_rows(store)
    assert ("9999-12-31", MODEL) not in rows and ("0001-01-01", MODEL) not in rows and ("2019-12-31", MODEL) not in rows
    assert rows[(good.isoformat(), MODEL)]["cache_read"] == 10 ** 12 and rows[(good.isoformat(), "second")]["cache_read"] == 7
    q = Query(store.conn)
    assert q.alltime(Filters(range="all"))["tokens"] == 1101 * 10 ** 12 + 7
    assert q.kpis(Filters(range="all"))["estimated"] == 1101 * 10 ** 12 + 7


def test_a_peers_estimated_row_is_capped_too(tmp_path):
    peer = Store(tmp_path / "peer.sqlite", device_id="peer-1")
    row = {"uid": "cc-stats:x:2024-01-01", "model": MODEL, "hour": 3600, "harness": "claude", "account": "claude:a",
           "input": 0, "output": 0, "cache_read": 2 ** 62, "cache_write": 0, "reasoning": 0, "requests": 0, "cost": 0.0,
           "est": 1}
    peer.apply_peer("other-1", {"usage": [row, {**row, "hour": 7200}, {**row, "hour": 10800}]})
    assert Query(peer.conn).alltime(Filters(range="all"))["tokens"] == 3 * 10 ** 12


def test_estimated_days_are_not_sessions_and_zeroed_ones_do_not_move_first(cfg, store):
    d = day_ago(30)
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    stats_file(cfg, {d: {MODEL: 5_000}})
    scan(store, cfg)
    q, f = Query(store.conn), Filters(range="all")
    assert q.kpis(f)["sessions"] == 1
    assert [a["sessions"] for a in q.accounts(f, NOW)] == [1]
    assert q.alltime(f)["first"] == local_noon_hour(d)
    assert all(r["sessions"] == 1 for r in q.top(f, "account"))
    # the estimate goes to 0 (transcripts now cover the day): the day no longer starts the history
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m2", "r2", at_local_noon(d), inp=0, out=0, cr=9_000)], "a")
    scan(store, cfg)
    assert q.alltime(f)["first"] == local_noon_hour(d)          # real transcript tokens are there now
    assert q.kpis(f)["sessions"] == 1
    # a zeroed estimate row alone is not a first day
    store.conn.execute("DELETE FROM usage WHERE est=0")
    store.conn.execute("UPDATE usage SET cache_read=0")
    assert q.alltime(f)["first"] is None and q.kpis(f)["sessions"] == 0


def test_the_v4_index_is_copied_before_the_upgrade(tmp_path):
    p = tmp_path / "old.sqlite"
    s = Store(p)
    s.add_usage("claude:x", "claude", "claude:a", MODEL, 1_700_000_000, input=1)
    s.commit()
    s.conn.close()
    _downgrade_to_4(p)
    Store(p)
    bak = tmp_path / "old.sqlite.v4.bak"
    assert bak.is_file()
    assert sqlite3.connect(bak).execute("PRAGMA user_version").fetchone()[0] == 4


# ---- fix round 2 ----

def all_tokens(store, where="1"):
    return store.conn.execute(
        f"SELECT coalesce(sum(input+output+cache_read+cache_write),0) FROM usage WHERE {where}").fetchone()[0]


def test_a_time_zone_change_does_not_double_the_estimates(cfg, store, monkeypatch):
    d = day_ago(30)
    stats_file(cfg, {d: {MODEL: 5_000}})
    old = os.environ.get("TZ")
    try:
        for tz in ("Pacific/Auckland", "America/Los_Angeles"):
            monkeypatch.setenv("TZ", tz)
            time.tzset()
            (cfg / "stats-cache.json").touch()
            os.utime(cfg / "stats-cache.json", (NOW + len(tz), NOW + len(tz)))
            scan(store, cfg)
            assert all_tokens(store, "est=1") == 5_000
    finally:
        if old is None:
            monkeypatch.delenv("TZ")
        else:
            monkeypatch.setenv("TZ", old)
        time.tzset()


def test_a_renamed_dir_keeps_the_days_whose_transcripts_are_gone_once(tmp_path, cfg, store):
    d = day_ago(20)
    f = cfg / "projects" / "p" / "s1.jsonl"
    write(f, [line("s1", "m1", "r1", at_local_noon(d))])
    stats_file(cfg, {d: {MODEL: 7_110}}, last=day_ago(1))
    scan(store, cfg)
    assert all_tokens(store) == 7_110
    f.unlink()                                     # Claude Code deleted the transcript; the rows stay
    new = tmp_path / ".claude-moved"
    cfg.rename(new)
    scan(store, new)
    scan(store, new)
    assert all_tokens(store) == 7_110


def test_a_new_session_does_not_inherit_the_state_of_a_file_that_had_its_inode(cfg, store):
    t = NOW - 3600
    a = cfg / "projects" / "p" / "old.jsonl"
    write(a, [line("old", "m1", "r1", t)])
    scan(store, cfg)
    b = cfg / "projects" / "p" / "new.jsonl"
    write(b, [line("new", "m2", "r2", t), line("new", "m3", "r3", t)])
    st = os.stat(b)
    row = store.conn.execute("SELECT * FROM files").fetchone()          # the old file's state, as if on this inode
    store.conn.execute("UPDATE files SET path=?, offset=? WHERE path=?", (f"id:{st.st_dev}:{st.st_ino}", 10 ** 6, row["path"]))
    a.unlink()
    scan(store, cfg)
    assert all_tokens(store, "uid='claude:new'") == 2 * 1110


def test_a_rewrite_by_temp_file_and_rename_is_not_read_again(cfg, store):
    f = cfg / "projects" / "p" / "s1.jsonl"
    t = NOW - 3600
    first = [line("s1", "m1", "r1", t), line("s1", "m2", "r2", t + 1)]
    write(f, first)
    scan(store, cfg)
    tmp = f.with_name("s1.tmp")
    write(tmp, first + [line("s1", "m3", "r3", t + 2)])
    os.replace(tmp, f)
    scan(store, cfg)
    assert all_tokens(store) == 3 * 1110


def test_a_config_dir_that_is_gone_keeps_its_imported_days(tmp_path, cfg, store):
    import shutil
    two = tmp_path / ".claude-two"
    (two / "projects").mkdir(parents=True)
    (two / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-two"}}))
    stats_file(cfg, {day_ago(30): {MODEL: 3_000}})
    stats_file(two, {day_ago(31): {MODEL: 4_000}})
    ClaudeCollector(dirs=[cfg, two]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000
    shutil.rmtree(two)
    ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000


def test_a_copied_config_dir_counts_once(tmp_path, cfg, store):
    import shutil
    d = day_ago(30)
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", NOW - 3600)])
    stats_file(cfg, {d: {MODEL: 5_000}})
    two = tmp_path / ".claude-copy"
    shutil.copytree(cfg, two)
    ClaudeCollector(dirs=[cfg, two]).scan(store, lambda m: None)
    ClaudeCollector(dirs=[cfg, two]).scan(store, lambda m: None)
    assert all_tokens(store, "est=0") == 1110 and all_tokens(store, "est=1") == 5_000


def test_one_estimate_per_day_on_the_account_with_the_most_and_it_moves_with_it(cfg, store):
    d = day_ago(8)
    write(cfg / "projects" / "p" / "s1.jsonl", [
        {"type": "session-owner", "accountUuid": "acct-old", "sessionId": "s1"},
        line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=400)])
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-now"}}))
    stats_file(cfg, {d: {MODEL: 1_000}}, last=day_ago(1))
    scan(store, cfg)
    rows = est_rows(store)
    assert [(r["uid"], r["account"], r["cache_read"]) for r in rows.values()] == [
        (f"cc-stats:{d.isoformat()}", "claude:acct-now", 600)]
    assert all_tokens(store) == 1_000                       # the 400 under the old account are not added again
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-next"}}))
    os.utime(cfg / "stats-cache.json", (NOW + 5, NOW + 5))
    scan(store, cfg)
    assert all_tokens(store) == 1_000 and [r["account"] for r in est_rows(store).values()] == ["claude:acct-next"]


def test_a_stale_copy_dir_does_not_make_the_total_grow(tmp_path, cfg, store):
    import shutil
    f = cfg / "projects" / "p" / "s1.jsonl"
    t = NOW - 3600
    write(f, [line("s1", "m1", "r1", t), line("s1", "m2", "r2", t + 1)])
    backup = tmp_path / ".claude-backup"
    shutil.copytree(cfg, backup)
    write(f, [line("s1", "m3", "r3", t + 2)], "a")             # the original goes on; the backup is stale
    write(f, [line("s1", "m4", "r4", t + 3)], "a")
    for _ in range(5):
        ClaudeCollector(dirs=[cfg, backup]).scan(store, lambda m: None)
        assert all_tokens(store) == 4 * 1110
    ClaudeCollector(dirs=[backup, cfg]).scan(store, lambda m: None)
    assert all_tokens(store) == 4 * 1110


def test_stale_copies_stats_are_not_added_and_the_cross_account_total_is_max_not_sum(tmp_path, cfg, store):
    import shutil
    d = day_ago(30)
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-a"}}))
    stats_file(cfg, {d: {MODEL: 5_000}})
    backup = tmp_path / ".claude-backup"
    shutil.copytree(cfg, backup)
    stats_file(backup, {d: {MODEL: 4_900}})                     # an older copy of the same account's stats
    for _ in range(2):
        ClaudeCollector(dirs=[cfg, backup]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 5_000
    # a dir on another account, whose transcripts belong to the first dir's account: still max(S, T)
    two = tmp_path / ".claude-two"
    (two / "projects").mkdir(parents=True)
    (two / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-b"}}))
    write(cfg / "projects" / "p" / "s1.jsonl", [
        {"type": "session-owner", "accountUuid": "acct-b", "sessionId": "s1"},
        line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=900)])
    ClaudeCollector(dirs=[cfg, two]).scan(store, lambda m: None)
    assert all_tokens(store) == 5_000


def test_two_accounts_in_two_dirs_total_is_max_of_stats_and_transcripts(tmp_path, cfg, store):
    d = day_ago(12)
    two = tmp_path / ".claude-two"
    (two / "projects").mkdir(parents=True)
    (cfg / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-a"}}))
    (two / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-b"}}))
    stats_file(cfg, {d: {MODEL: 1_000}})
    stats_file(two, {d: {MODEL: 500}})
    col = ClaudeCollector(dirs=[cfg, two])
    col.scan(store, lambda m: None)
    assert all_tokens(store) == 1_500
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m1", "r1", at_local_noon(d), inp=0, out=0, cr=700)])
    col.scan(store, lambda m: None)
    assert all_tokens(store) == 1_500
    write(cfg / "projects" / "p" / "s1.jsonl", [line("s1", "m2", "r2", at_local_noon(d) + 9, inp=0, out=0, cr=2_000)], "a")
    col.scan(store, lambda m: None)
    assert all_tokens(store) == 2_700 and all_tokens(store, "est=1") == 0


def test_a_deleted_dir_overlapping_another_dirs_days_and_a_deleted_stats_file_keep_the_figure(tmp_path, cfg, store):
    import shutil
    d1, d2 = day_ago(30), day_ago(31)
    two = tmp_path / ".claude-two"
    (two / "projects").mkdir(parents=True)
    (two / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-two"}}))
    stats_file(cfg, {d1: {MODEL: 3_000}})
    stats_file(two, {d1: {MODEL: 1_000}, d2: {MODEL: 3_000}})
    col = ClaudeCollector(dirs=[cfg, two])
    col.scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000
    shutil.rmtree(two)
    ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000
    (cfg / "stats-cache.json").unlink()
    ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000
    stats_file(cfg, {d1: {MODEL: 10}})                         # a rebuilt file with less: the mark stays
    ClaudeCollector(dirs=[cfg]).scan(store, lambda m: None)
    assert all_tokens(store, "est=1") == 7_000


def test_estimates_of_the_per_account_layout_are_folded_into_one_per_day(cfg, store):
    d = day_ago(25)
    store.conn.execute(
        "INSERT INTO usage(uid,model,hour,harness,account,cache_read,rev,est) VALUES(?,?,?,?,?,?,?,1)",
        (f"cc-stats:acct-a:{d.isoformat()}", MODEL, local_noon_hour(d), "claude", "claude:acct-a", 4_000, 1))
    store.commit()
    stats_file(cfg, {day_ago(3): {MODEL: 1}})
    scan(store, cfg)
    assert all_tokens(store, "est=1") == 4_001               # the 4000 kept, plus the new day's 1
    assert [r["uid"] for r in est_rows(store).values() if r["cache_read"] > 1] == [f"cc-stats:{d.isoformat()}"]
