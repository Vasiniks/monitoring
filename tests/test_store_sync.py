import pytest

from agentmon import store as store_mod
from agentmon.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "a.sqlite", device_id="deva")


@pytest.fixture
def payload_from_other_store(tmp_path):
    b = Store(tmp_path / "b.sqlite", device_id="devb")
    for sid in ("s1", "s2"):
        uid = f"claude:{sid}"
        b.upsert_session(uid, harness="claude", sid=sid, account="claude:x", project="/home/u/proj",
                         title="t", first_prompt="secret", path="/p", resume="r")
        b.add_usage(uid, "claude", "claude:x", "m", 1e9, input=5, output=2, cost=0.5)
        b.recompute_sessions([uid])
    b.upsert_account("claude", "x", email="b@example.com", plan="max")
    b.commit()
    return b.export_since(0, 1000)


def count(store, table, where="1=1"):
    return store.conn.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]


def test_local_writes_get_rising_revs(store):
    store.add_usage("claude:a", "claude", "claude:x", "m", 1e9, input=5); store.commit()
    r1 = store.export_since(0, 100)["rev"]
    store.add_usage("claude:a", "claude", "claude:x", "m", 1e9, input=5); store.commit()
    assert store.export_since(r1, 100)["usage"] and store.export_since(r1, 100)["rev"] > r1


def test_export_strips_private_fields(store):
    store.upsert_session("claude:a", harness="claude", sid="a", first_prompt="secret", path="/p", resume="r",
                         project="/home/me/code/proj", extra={"k": 1}, parent="/x")
    store.upsert_account("claude", "x", email="me@example.com"); store.commit()
    out = store.export_since(0, 100)
    s = out["sessions"][0]
    for k in ("first_prompt", "path", "resume", "extra", "parent"):
        assert k not in s
    assert s["project"] == "proj"
    assert "email" not in out["accounts"][0] and "org" not in out["accounts"][0]


def test_apply_peer_is_idempotent_and_prefixed(store, payload_from_other_store):
    n = store.apply_peer("devb", payload_from_other_store)
    store.apply_peer("devb", payload_from_other_store)
    uids = [r[0] for r in store.conn.execute("SELECT uid FROM usage WHERE device='devb'")]
    assert n > 0 and all(u.startswith("devb/") for u in uids)
    assert count(store, "usage", "device='devb'") == len(set(uids)) == 2
    assert count(store, "sessions", "device='devb' AND uid LIKE 'devb/%'") == 2
    assert store.conn.execute("SELECT input FROM usage WHERE device='devb' LIMIT 1").fetchone()[0] == 5  # replaced, not added


def test_apply_peer_bad_payload_commits_nothing(store):
    with pytest.raises(ValueError):
        store.apply_peer("dev2", {"device_id": "dev2", "rev": 3, "usage": [{"uid": 1}], "sessions": [], "accounts": []})
    assert count(store, "usage", "device='dev2'") == 0


def test_bad_row_after_good_rows_rolls_back_all(store, payload_from_other_store):
    payload_from_other_store["usage"].append({"uid": "x"})
    with pytest.raises(ValueError):
        store.apply_peer("devb", payload_from_other_store)
    assert count(store, "sessions", "device='devb'") == 0 and count(store, "usage", "device='devb'") == 0


def test_peer_rows_not_reexported(store, payload_from_other_store):
    store.apply_peer("devb", payload_from_other_store)
    out = store.export_since(0, 10_000)
    assert out["usage"] == [] and out["sessions"] == [] and out["accounts"] == []


def test_recompute_leaves_peer_sessions(store, payload_from_other_store):
    store.apply_peer("devb", payload_from_other_store)
    store.conn.execute("UPDATE sessions SET input=777 WHERE device='devb'")
    store.recompute_sessions([r[0] for r in store.conn.execute("SELECT uid FROM sessions")])
    assert {r[0] for r in store.conn.execute("SELECT input FROM sessions WHERE device='devb'")} == {777}


def test_apply_peer_preserves_pending_local_writes_on_error(store):
    store.upsert_session("claude:a", harness="claude", sid="a")  # uncommitted
    with pytest.raises(ValueError):
        store.apply_peer("devb", {"usage": [{"uid": 1}]})
    assert store.get_session("claude:a") is not None


def test_apply_peer_rejects_own_id_and_bad_ids(store):
    for bad in ("deva", "", "a/b", "x" * 80):
        with pytest.raises(ValueError):
            store.apply_peer(bad, {})


# ---- R4 paging ----------------------------------------------------------
def fill(store, n):
    for i in range(n):
        store.upsert_session(f"claude:s{i}", harness="claude", sid=f"s{i}")
        store.add_usage(f"claude:s{i}", "claude", "claude:x", "m", 1e9 + i * 3600, input=1)
    store.commit()


def key_rows(out):
    return ([("s", r["uid"]) for r in out["sessions"]] + [("u", r["uid"], r["hour"]) for r in out["usage"]]
            + [("a", r["key"]) for r in out["accounts"]])


def test_cursor_walk_reaches_every_row_exactly_once(store):
    fill(store, 7)
    store.upsert_account("claude", "x", plan="pro"); store.commit()
    seen, cur, pages = [], 0, 0
    while True:
        out = store.export_since(cur, 4)
        seen += key_rows(out)
        pages += 1
        assert out["rev"] >= cur
        if not out["more"]:
            break
        assert out["rev"] > cur
        cur = out["rev"]
    assert len(seen) == len(set(seen)) == 7 + 7 + 1 and pages > 1


def test_paging_never_splits_a_rev(store):
    store.upsert_session("claude:a", harness="claude", sid="a"); store.commit()
    # one rev shared by many rows: recompute stamps per row, so force it directly
    for i in range(5):
        store.add_usage("claude:a", "claude", "claude:x", "m", 1e9 + i * 3600, input=1)
    store.conn.execute("UPDATE usage SET rev=100"); store.conn.execute("UPDATE sessions SET rev=100")
    store.upsert_account("claude", "x"); store.conn.execute("UPDATE accounts SET rev=101"); store.commit()
    out = store.export_since(0, 2)  # rev 100 has 6 rows > limit: whole rev included
    assert out["rev"] == 100 and len(out["usage"]) == 5 and len(out["sessions"]) == 1 and out["more"] is True
    out2 = store.export_since(100, 2)
    assert len(out2["accounts"]) == 1 and out2["more"] is False


def test_straddling_rev_is_deferred_when_earlier_revs_fit(store):
    store.upsert_session("claude:a", harness="claude", sid="a")  # rev 1
    for i in range(3):
        store.add_usage("claude:a", "claude", "claude:x", "m", 1e9 + i * 3600, input=1)
    store.conn.execute("UPDATE usage SET rev=50"); store.commit()
    out = store.export_since(0, 2)
    assert out["rev"] == 1 and len(out["sessions"]) == 1 and out["usage"] == [] and out["more"] is True


def test_empty_export_keeps_since(store):
    out = store.export_since(9, 10)
    assert out["rev"] == 9 and out["more"] is False and out["sessions"] == []


# ---- R15 device id --------------------------------------------------------
def test_device_id_stable_across_rebuild(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path / "cfg"))
    p = tmp_path / "x.sqlite"
    a = Store(p).device_id
    assert len(a) == 32 and Store(p).device_id == a
    c = Store(p); c.conn.execute("PRAGMA user_version=1"); c.conn.commit(); c.conn.close()
    assert Store(p).device_id == a  # schema rebuild dropped every table
    assert Store(tmp_path / "other.sqlite").device_id == a
    assert Store(tmp_path / "y.sqlite", device_id="zzz").device_id == "zzz"


# ---- R16 epoch -------------------------------------------------------------
def test_epoch_changes_on_reset_and_rebuild(store, tmp_path):
    e = store.epoch
    assert e and store.export_since(0, 10)["epoch"] == e
    store.upsert_session("claude:a", harness="claude", sid="a"); store.commit()
    store.reset()
    assert store.epoch and store.epoch != e
    assert store.export_since(0, 10)["epoch"] == store.epoch
    store.upsert_session("claude:a", harness="claude", sid="a"); store.commit()
    assert store.export_since(0, 10)["rev"] == 1  # revs restart
    e2 = store.epoch
    store.conn.execute("PRAGMA user_version=1"); store.conn.commit()
    assert Store(tmp_path / "a.sqlite", device_id="deva").epoch != e2


def test_revs_persist_and_two_writers_do_not_collide(tmp_path):
    p = tmp_path / "w.sqlite"
    a, b = Store(p, device_id="d"), Store(p, device_id="d")
    a.upsert_session("claude:1", harness="claude", sid="1"); a.commit()
    b.upsert_session("claude:2", harness="claude", sid="2"); b.commit()
    revs = [r[0] for r in a.conn.execute("SELECT rev FROM sessions")]
    assert len(set(revs)) == 2


# ---- R17 accounts -----------------------------------------------------------
def test_peer_account_newer_wins_and_keeps_email(store):
    store.upsert_account("claude", "x", email="me@example.com", plan="pro"); store.commit()
    old = store.conn.execute("SELECT updated FROM accounts WHERE key='claude:x'").fetchone()[0]
    acc = {"key": "claude:x", "harness": "claude", "plan": "max", "quota": '{"a": 1}', "updated": old + 10}
    assert store.apply_peer("devb", {"accounts": [acc]}) == 1
    r = store.conn.execute("SELECT * FROM accounts WHERE key='claude:x'").fetchone()
    assert (r["plan"], r["email"], r["device"], r["account"]) == ("max", "me@example.com", "devb", "x")
    assert store.export_since(0, 100)["accounts"] == []  # not re-exported
    # older peer row is ignored
    assert store.apply_peer("devb", {"accounts": [dict(acc, plan="old", updated=old)]}) == 0
    assert store.conn.execute("SELECT plan FROM accounts WHERE key='claude:x'").fetchone()[0] == "max"
    # a later local upsert takes the row back with a new rev
    store.upsert_account("claude", "x", plan="team"); store.commit()
    out = store.export_since(0, 100)["accounts"]
    assert out and out[0]["plan"] == "team"
    assert store.conn.execute("SELECT device FROM accounts WHERE key='claude:x'").fetchone()[0] == ""


def test_peer_account_key_must_match_harness(store):
    with pytest.raises(ValueError):
        store.apply_peer("devb", {"accounts": [{"key": "codex:x", "harness": "claude", "updated": 1.0}]})


# ---- allowlist ----------------------------------------------------------------
def test_extra_and_injection_keys_are_never_written(store, payload_from_other_store):
    evil = "x) VALUES(1); DROP TABLE sessions; --"
    for r in payload_from_other_store["sessions"] + payload_from_other_store["usage"]:
        r["evil"] = 1
        r[evil] = 2
        r["first_prompt"] = "leak"; r["path"] = "/leak"; r["device"] = ""; r["rev"] = 99
    payload_from_other_store["accounts"][0]["email"] = "leak@example.com"
    store.apply_peer("devb", payload_from_other_store)
    cols = {r[1] for r in store.conn.execute("PRAGMA table_info(sessions)")}
    assert "evil" not in cols
    r = store.conn.execute("SELECT * FROM sessions WHERE device='devb' LIMIT 1").fetchone()
    assert r["first_prompt"] is None and r["path"] is None and r["rev"] == 0 and r["device"] == "devb"
    assert store.conn.execute("SELECT email FROM accounts WHERE key='claude:x'").fetchone()[0] is None
    assert store.conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2


def test_wrong_types_rejected(store):
    base = {"uid": "s", "harness": "claude", "sid": "s"}
    for bad in (dict(base, input="5"), dict(base, started=True), dict(base, cost=float("nan")), dict(base, title=3),
                {"harness": "claude", "sid": "s"}):
        with pytest.raises(ValueError):
            store.apply_peer("devb", {"sessions": [bad]})
    for bad in ({"sessions": {}}, {"usage": [3]}, [], {"device_id": "other"}, {"rev": "3"}):
        with pytest.raises(ValueError):
            store.apply_peer("devb", bad)


def test_forget_device(store, payload_from_other_store):
    store.apply_peer("devb", payload_from_other_store)
    store.conn.execute("INSERT INTO devices(id,name) VALUES('devb','b')"); store.commit()
    store.upsert_session("claude:mine", harness="claude", sid="mine"); store.commit()
    store.forget_device("devb")
    assert count(store, "sessions", "device='devb'") == count(store, "usage", "device='devb'") == count(store, "devices") == 0
    assert count(store, "accounts", "device='devb'") == 0 and count(store, "sessions") == 1


# ---- fix round 1 ------------------------------------------------------------
def test_two_writers_interleaved_every_row_pulled_exactly_once(tmp_path):
    import threading, time
    p = tmp_path / "w.sqlite"
    a, b, puller = (Store(p, device_id="d") for _ in range(3))
    for i in range(5):
        a.upsert_session(f"claude:a{i}", harness="claude", sid=f"a{i}")
    go = threading.Event()

    def writer_b():
        b.upsert_session("claude:b0", harness="claude", sid="b0")  # waits for A's write lock
        go.wait()
        b.commit()
    t = threading.Thread(target=writer_b); t.start()
    time.sleep(0.3)
    a.commit()
    time.sleep(0.3)
    seen = []
    page = puller.export_since(0, 5000)
    cursor = page["rev"]
    seen += [s["uid"] for s in page["sessions"]]
    go.set(); t.join()
    a.upsert_session("claude:a_new", harness="claude", sid="anew"); a.commit()
    while True:
        page = puller.export_since(cursor, 5000)
        seen += [s["uid"] for s in page["sessions"]]
        cursor = page["rev"]
        if not page["more"]:
            break
    assert sorted(seen) == sorted(["claude:a0", "claude:a1", "claude:a2", "claude:a3", "claude:a4", "claude:b0", "claude:a_new"])
    revs = [r[0] for r in puller.conn.execute("SELECT rev FROM sessions")]
    assert len(set(revs)) == len(revs) and int(puller.get_meta("rev")) == max(revs)


def test_export_sees_only_committed_rows(store):
    store.upsert_session("claude:a", harness="claude", sid="a")
    assert store.export_since(0, 10)["sessions"] == []
    store.commit()
    assert len(store.export_since(0, 10)["sessions"]) == 1


def test_email_account_keys_are_never_exported(store):
    store.upsert_account("antigravity", "me@example.com", email="me@example.com", plan="x")
    store.upsert_account("antigravity", "abc123", email="me@example.com", plan="x"); store.commit()
    keys = [a["key"] for a in store.export_since(0, 10)["accounts"]]
    assert keys == ["antigravity:abc123"]


def test_antigravity_account_id_is_a_hash_not_the_email(tmp_path):
    import hashlib, json
    from agentmon.collectors.antigravity import AntigravityCollector
    home = tmp_path / "ag"
    (home / "accounts").mkdir(parents=True)
    (home / "accounts" / "1.json").write_text(json.dumps({"email": " Me@Example.com ", "quota": {"subscription_tier": "Pro"}}))
    s = Store(tmp_path / "i.sqlite", device_id="deva")
    AntigravityCollector(home).scan(s, lambda *_: None)
    want = hashlib.sha256(b"me@example.com").hexdigest()[:12]
    r = s.conn.execute("SELECT key, account, email FROM accounts").fetchone()
    assert r["key"] == f"antigravity:{want}" and "@" not in r["key"] and r["email"].strip() == "Me@Example.com"
    out = s.export_since(0, 100)
    assert "example.com" not in json.dumps(out)


def test_oversized_and_hostile_peer_input_raises_valueerror(store):
    base = {"uid": "s", "harness": "claude", "sid": "s"}
    acc = {"key": "claude:x", "harness": "claude", "updated": 1.0}
    cases = [
        {"sessions": [dict(base, input=2**70)]},
        {"sessions": [dict(base, started=10**400)]},
        {"usage": [{"uid": "s", "model": "m", "hour": 2**64, "harness": "c", "account": "a"}]},
        {"accounts": [dict(acc, quota="[" * 100000)]},
        {"accounts": [dict(acc, quota='"' + "x" * 20000 + '"')]},
        {"sessions": [dict(base, title="bad\ud800")]},
        {"rev": 2**70},
    ]
    for c in cases:
        with pytest.raises(ValueError):
            store.apply_peer("devb", c)
    assert count(store, "sessions") == count(store, "accounts") == count(store, "usage") == 0


def test_noop_account_upsert_does_not_take_over_peer_row(tmp_path):
    A = Store(tmp_path / "a.sqlite", device_id="deva")
    B = Store(tmp_path / "b.sqlite", device_id="devb")
    A.upsert_account("codex", "default", plan="plus", quota={"q": 1}); A.commit()
    B.apply_peer("deva", A.export_since(0, 100))
    B.upsert_account("codex", "default"); B.commit()
    assert B.conn.execute("SELECT device FROM accounts").fetchone()[0] == "deva"
    A.upsert_account("codex", "default", quota={"q": 2}); A.commit()
    B.upsert_account("codex", "default"); B.commit()
    B.apply_peer("deva", A.export_since(0, 100))
    assert '"q": 2' in B.conn.execute("SELECT quota FROM accounts").fetchone()[0]
    assert B.export_since(0, 100)["accounts"] == []
    A.apply_peer("devb", B.export_since(0, 100))
    assert '"q": 2' in A.conn.execute("SELECT quota FROM accounts").fetchone()[0]
    assert A.conn.execute("SELECT device FROM accounts").fetchone()[0] == ""


def test_real_account_change_takes_row_back_but_email_change_does_not(store):
    store.apply_peer("devb", {"accounts": [{"key": "claude:x", "harness": "claude", "plan": "p", "updated": 5.0}]})
    store.upsert_account("claude", "x", email="me@example.com"); store.commit()
    r = store.conn.execute("SELECT device, email FROM accounts").fetchone()
    assert (r["device"], r["email"]) == ("devb", "me@example.com")
    store.upsert_account("claude", "x", plan="q"); store.commit()
    assert store.conn.execute("SELECT device FROM accounts").fetchone()[0] == ""


def test_forget_device_and_store_reject_bad_ids(store, tmp_path):
    for bad in ("", "deva", "a/b", "../x"):
        with pytest.raises(ValueError):
            store.forget_device(bad)
    with pytest.raises(ValueError):
        Store(tmp_path / "z.sqlite", device_id="../evil")


def test_apply_peer_records_cursor_and_epoch_atomically(store, payload_from_other_store):
    store.apply_peer("devb", payload_from_other_store, cursor=7, epoch="e1")
    r = store.conn.execute("SELECT cursor, epoch, last_pull FROM devices WHERE id='devb'").fetchone()
    assert (r["cursor"], r["epoch"]) == (7, "e1") and r["last_pull"]
    store.apply_peer("devb", {}, cursor=9)
    assert store.conn.execute("SELECT cursor, epoch FROM devices WHERE id='devb'").fetchone()[:] == (9, "e1")
    with pytest.raises(ValueError):
        store.apply_peer("devb", {"usage": [{"uid": 1}]}, cursor=50, epoch="e2")
    assert store.conn.execute("SELECT cursor FROM devices WHERE id='devb'").fetchone()[0] == 9
