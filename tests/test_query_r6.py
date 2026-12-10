import json
import sqlite3
import time
from datetime import date, datetime, time as dtime, timedelta

import pytest

from agentmon.demo import build_demo_store
from agentmon.query import Filters, Query
from agentmon.store import Store
from agentmon.tui.model import LiveTracker


def noon(days_ago: int) -> float:
    d = date.today() - timedelta(days=days_ago)
    return datetime.combine(d, dtime(12, 0)).timestamp()


NOW = noon(0)
# (harness, model, days_ago, tokens as input)
ROWS = [
    ("claude", "m-big", 0, 1000), ("claude", "m-big", 1, 500), ("claude", "m-mid", 2, 300),
    ("opencode", "m-small", 0, 100), ("opencode", "m-small", 2, 50),
]
TOTAL_ALL = sum(r[3] for r in ROWS)


def _fill(store):
    for i, (h, m, d, t) in enumerate(ROWS):
        store.add_usage(f"{h}:u{i}", h, f"{h}:a", m, noon(d), input=t, cost=t / 1000)
        store.upsert_session(f"{h}:u{i}", harness=h, sid=str(i), started=noon(d), updated=noon(d))
    store.commit()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.sqlite", device_id="me")
    _fill(s)
    return s


@pytest.fixture
def q(store):
    return Query(store.reader())


@pytest.fixture
def empty_q(tmp_path):
    return Query(Store(tmp_path / "e.sqlite", device_id="me").reader())


@pytest.fixture
def now():
    return NOW


@pytest.fixture
def q_with_peer(store):
    store.apply_peer("dev2", {
        "sessions": [{"uid": "p1", "harness": "claude", "sid": "p1"}],
        "usage": [{"uid": "p1", "model": "m-big", "hour": int(noon(1)) // 3600 * 3600, "harness": "claude",
                   "account": "claude:a", "input": 700}],
    }, cursor=3, epoch="e1")
    return Query(store.reader())


def test_daily_fills_missing_days_and_ends_today(q, now):
    rows = q.daily(Filters.for_range("30d"), days=7, now=now)
    assert len(rows) == 7 and rows[-1][0] == datetime.fromtimestamp(now).date()
    assert [v for _, v in rows].count(0) >= 4
    assert rows[-1][1] == 1100 and rows[-3][1] == 350


def test_daily_metric_and_harness(q, now):
    f = Filters.for_range("30d").only("harnesses", "opencode")
    assert q.daily(f, days=3, now=now)[-1][1] == 100
    import dataclasses
    fs = dataclasses.replace(Filters(), metric="sessions")
    assert q.daily(fs, days=3, now=now)[-1][1] == 2


def test_alltime_ignores_range_respects_harness(q):
    a = q.alltime(Filters.for_range("24h"))
    assert a["tokens"] == TOTAL_ALL and set(a["by_harness"]) == {"claude", "opencode"}
    assert a["first"] is not None
    assert q.alltime(Filters.for_range("24h").only("harnesses", "claude"))["by_harness"].keys() == {"claude"}


def test_model_series_shapes(q, now):
    ms = q.model_series(Filters.for_range("7d"), "daily", now=now)
    assert len(ms["bins"]) == 7 and all(len(r["series"]) == 7 for r in ms["rows"])
    assert ms["rows"][0]["tokens"] >= ms["rows"][-1]["tokens"]
    assert abs(sum(r["share"] for r in ms["rows"]) - 1) < 1e-9
    assert [r["model"] for r in ms["rows"]] == ["m-big", "m-mid", "m-small"]
    assert ms["rows"][0]["peak"] == 1000 and ms["rows"][0]["harness"] == "claude"


def test_model_series_views_and_metric(q, now):
    import dataclasses
    assert len(q.model_series(Filters.for_range("24h"), "daily", now=now)["bins"]) == 24
    assert len(q.model_series(Filters.for_range("90d"), "hourly", now=now)["bins"]) == 45 * 24
    assert len(q.model_series(Filters.for_range("all"), "daily", now=now)["bins"]) == 3
    fc = dataclasses.replace(Filters.for_range("7d"), metric="sessions")
    ms = q.model_series(fc, "daily", now=now)
    assert ms["rows"][0]["model"] in ("m-big", "m-small") and sum(ms["rows"][0]["series"]) == 2


def test_top_honours_metric(q):
    import dataclasses
    f = dataclasses.replace(Filters.for_range("all"), metric="sessions")
    assert q.top(f, "harness")[0]["key"] == "claude"


def test_empty_store_is_safe(empty_q, now):
    assert empty_q.alltime(Filters())["tokens"] == 0
    assert empty_q.alltime(Filters())["first"] is None
    assert empty_q.model_series(Filters.for_range("30d"), "daily", now=now)["rows"] == []
    assert len(empty_q.model_series(Filters.for_range("all"), "daily", now=now)["bins"]) == 1
    assert len(empty_q.daily(Filters(), days=5, now=now)) == 5


def test_device_filter_and_devices(q_with_peer):
    assert q_with_peer.kpis(Filters.for_range("all").only("devices", ""))["tokens"] < q_with_peer.kpis(Filters.for_range("all"))["tokens"]
    assert q_with_peer.kpis(Filters.for_range("all").only("devices", "dev2"))["tokens"] == 700
    ds = q_with_peer.devices(Filters.for_range("30d"))
    assert ds[0]["id"] == "" and {d["id"] for d in ds} == {"", "dev2"}
    d2 = ds[1]
    assert d2["tokens"] == 700 and len(d2["daily"]) == 30 and d2["daily"][-2] == 700
    assert ds[0]["tokens"] == TOTAL_ALL
    assert q_with_peer.devices(Filters(), this_name="box", this_os="macOS")[0]["name"] == "box"
    assert len(q_with_peer.sessions(Filters.for_range("all").only("devices", "dev2"))) == 1


def test_account_quota_not_dict_tolerated(store):
    store.conn.execute("INSERT INTO accounts(key,harness,account,quota,device) VALUES('x:a','x','a','[1,2]','')")
    store.conn.execute("INSERT INTO accounts(key,harness,account,quota,device) VALUES('x:b','x','b','\"s\"','')")
    store.commit()
    accts = Query(store.reader()).accounts(Filters())
    assert {a["key"]: a["quota"] for a in accts if a["harness"] == "x"} == {"x:a": None, "x:b": None}


def test_peer_account_quota_must_be_object(store):
    def acct(quota):
        return {"accounts": [{"key": "claude:z", "harness": "claude", "plan": None, "quota": quota, "updated": 1.0}]}
    for bad in ("[1]", '"s"', "5", "null"):
        with pytest.raises(ValueError):
            store.apply_peer("dev2", acct(bad))
    assert store.apply_peer("dev2", acct(json.dumps({"buckets": []}))) == 1


def test_live_tracker():
    t = LiveTracker(); assert t.update({"a": 100}, 0.0) == {}
    assert t.update({"a": 700, "b": 50}, 30.0) == {"a": 600}       # b is new: its total is a baseline, not a batch
    assert t.update({"a": 700, "b": 80}, 60.0) == {"b": 30}
    assert t.per_min > 0
    assert t.update({"a": 700}, 40.0) == {}


def test_demo_has_year_and_three_live():
    t0 = time.time()
    store, live = build_demo_store()
    assert time.time() - t0 < 3
    assert len(live) == 3
    q = Query(store.reader())
    days = q.daily(Filters(), days=385)
    assert sum(1 for _, v in days if v) > 300
    assert len(days) == 385


def test_demo_devices_quota_and_keys():
    store, live = build_demo_store()
    q = Query(store.reader())
    ds = q.devices(Filters.for_range("all"))
    by = {d["id"]: d for d in ds}
    assert set(by) == {"", "win-desk", "win-laptop"}
    assert by["win-desk"]["os"] == "Windows" and by["win-desk"]["tokens"] > 0
    assert {by["win-desk"]["state"], by["win-laptop"]["state"]} == {"synced", "asleep"}
    assert not any(u in live for u in [r[0] for r in store.conn.execute("SELECT uid FROM sessions WHERE device!=''")])
    assert all(r[0].startswith(r[1] + "/") for r in store.conn.execute("SELECT uid, device FROM usage WHERE device!=''"))
    share = by["win-desk"]["tokens"] + by["win-laptop"]["tokens"]
    assert 0.1 < share / sum(d["tokens"] for d in ds) < 0.5


def test_demo_accounts_and_quota_windows_are_the_mockups():
    from agentmon.demo import LABELS, next_monday
    store, _ = build_demo_store()
    now = time.time()
    accounts = {a["label"]: a for a in Query(store.reader(), dict(LABELS)).accounts(Filters.for_range("all"))}
    assert {k: (a["key"], a["harness"], a["plan"]) for k, a in accounts.items()} == {
        "alex@ (personal)": ("claude:alex", "claude", "Max"), "work@acme": ("claude:work", "claude", "Team"),
        "opencode zen": ("opencode:zen", "opencode", "API"), "muse dev": ("muse:dev", "muse", "Pro"),
        "codex plus": ("codex:plus", "codex", "Plus"), "gemini free": ("gemini:free", "gemini", "Free")}
    assert all(a["tokens"] > 0 and not a["email"] for a in accounts.values())
    assert {r[0] for r in store.conn.execute("SELECT DISTINCT account FROM usage")} == set(LABELS)
    assert {r[0] for r in store.conn.execute("SELECT DISTINCT account FROM sessions")} == set(LABELS)
    alex, work = accounts["alex@ (personal)"]["tokens"], accounts["work@acme"]["tokens"]
    assert 0.5 < alex / (alex + work) < 0.66                            # the mockup's 22.6B to 16.3B is 58%

    def windows(label):
        return [(b["name"], round((1 - b["remaining"]) * 100), round((b["resets_at"] - now) / 60))
                for b in (accounts[label]["quota"] or {}).get("buckets", [])]

    monday = round((next_monday(now) - now) / 60)
    assert windows("alex@ (personal)") == [("5h window", 18, 3 * 60 + 41), ("weekly", 59, monday)]
    assert windows("work@acme") == [("5h window", 82, 60 + 12), ("weekly", 88, monday)]
    assert windows("codex plus") == [("5h window", 75, 2 * 60 + 3)] and windows("gemini free") == [("daily", 22, 9 * 60 + 5)]
    assert windows("opencode zen") == windows("muse dev") == []


def test_next_monday_is_the_coming_one_at_nine():
    from agentmon.demo import next_monday
    for day, hour, ahead in ((7, 12, 7), (9, 18, 5), (13, 23, 1), (14, 8, 0), (14, 9, 7), (14, 10, 7)):
        now = datetime(2026, 12, day, hour, 30 if hour != 9 else 0).timestamp()     # 7 and 14 Dec 2026 are Mondays
        at = datetime.fromtimestamp(next_monday(now))
        assert (at.weekday(), at.hour, at.minute) == (0, 9, 0) and now < at.timestamp() <= now + 7 * 86400 + 3600
        assert (at.date() - datetime.fromtimestamp(now).date()).days == ahead


def test_demo_harness_mix_near_weights():
    from agentmon.demo import HARNESS_WEIGHT
    store, _ = build_demo_store()
    rows = dict(store.conn.execute("SELECT harness, count(*) FROM sessions GROUP BY harness").fetchall())
    total = sum(rows.values())
    for h, w in HARNESS_WEIGHT.items():
        assert abs(rows.get(h, 0) / total - w) < 0.06, (h, rows)
    assert abs(HARNESS_WEIGHT["claude"] - 0.62) < 1e-9


def test_demo_has_no_real_paths_and_one_project_key():
    import getpass
    from pathlib import Path
    store, _ = build_demo_store()
    q = Query(store.reader())
    home, user = str(Path.home()), getpass.getuser()
    projects = [r[0] for r in store.conn.execute("SELECT DISTINCT project FROM sessions")]
    assert projects and all(p.startswith("~/") for p in projects)
    for v in projects + [t["key"] for t in q.top(Filters.for_range("all"), "project")]:
        assert home not in v and (len(user) < 4 or user not in v)
    from agentmon.demo import PROJECTS
    assert set(projects) <= set(PROJECTS)
