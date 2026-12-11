"""r7: the device x account matrix, the daily split by device, and the quota split."""
import time
from datetime import datetime

import pytest

from agentmon.query import Filters, Query, device_account_matrix, device_daily, quota_split
from agentmon.store import Store, hour_of

NOW = time.time()
DAY = 86400


def usage(store, uid, account, tokens, hour):
    harness = account.split(":")[0]
    store.upsert_session(uid, harness=harness, sid=uid.split(":")[-1], account=account, project="/p")
    store.add_usage(uid, harness, account, "m", hour, input=tokens)
    store.recompute_sessions([uid])


def peer(tmp_path, name, device_id, rows):
    b = Store(tmp_path / f"{device_id}.sqlite", device_id=device_id)
    for i, (account, tokens, hour) in enumerate(rows):
        usage(b, f"{account.split(':')[0]}:s{i}", account, tokens, hour)
    b.commit()
    return b


@pytest.fixture
def linked(tmp_path):
    """mac-mini (this machine) plus win-desk and laptop, as pulled."""
    a = Store(tmp_path / "a.sqlite", device_id="devmini")
    h0 = hour_of(NOW - 3600)
    usage(a, "claude:a1", "claude:work", 100, h0)
    usage(a, "claude:a2", "claude:personal", 40, h0 - 2 * DAY)
    usage(a, "codex:a3", "codex:plus", 7, h0 - 40 * DAY)
    for dev, rows in (("devwin", [("claude:work", 30, h0), ("claude:team", 5, h0 - DAY)]),
                      ("devlap", [("claude:work", 9, h0 - 2 * DAY)])):
        b = peer(tmp_path, dev, dev, rows)
        page = b.export_since(0, 1000)
        a.apply_peer(dev, page, cursor=page["rev"], epoch=page["epoch"])
    a.conn.execute("UPDATE devices SET name='win-desk' WHERE id='devwin'")
    a.conn.execute("INSERT OR REPLACE INTO devices(id,name) VALUES('devlap','laptop')")
    a.commit()
    return a


def total(store, f):
    return Query(store.reader()).kpis(f)["tokens"]


def test_matrix_sums_to_the_existing_totals(linked):
    f = Filters.for_range("30d")
    rows = device_account_matrix(linked, f.since, f.until, this_name="mac-mini")
    assert sum(r.tokens for r in rows) == total(linked, f) == 100 + 40 + 30 + 5 + 9
    everything = device_account_matrix(linked, None, None)
    assert sum(r.tokens for r in everything) == total(linked, Filters.for_range("all")) == 191
    assert {(r.device_name, r.account, r.tokens) for r in rows} >= {("win-desk", "claude:team", 5), ("mac-mini", "claude:work", 100)}


def test_this_machine_comes_first_and_the_harness_narrows(linked):
    rows = device_account_matrix(linked, None, None, this_name="mac-mini")
    assert [r.is_self for r in rows[:3]] == [True] * 3 and not any(r.is_self for r in rows[3:])
    assert rows[0].device_id == "" and rows[0].device_name == "mac-mini"
    assert [r.device_name for r in rows[3:]] == ["laptop", "win-desk", "win-desk"]       # the others by name
    assert [r.tokens for r in rows[:3]] == [100, 40, 7]                                  # then the biggest first
    only = device_account_matrix(linked, None, None, harness="codex")
    assert [(r.harness, r.account, r.tokens) for r in only] == [("codex", "codex:plus", 7)]
    r = rows[0]
    assert (r.device_id, r.device_name, r.is_self, r.harness, r.account, r.tokens) == ("", "mac-mini", True, "claude", "claude:work", 100)


def test_device_daily_matches_the_per_day_totals(linked):
    f = Filters.for_range("30d")
    by_dev = device_daily(linked, f.since, f.until, by="device")
    per_day = dict(Query(linked.reader()).daily(f, 30, NOW))
    assert {d: sum(v.values()) for d, v in by_dev.items()} == {d: n for d, n in per_day.items() if n}
    today = datetime.fromtimestamp(hour_of(NOW - 3600)).date()
    assert by_dev[today] == {"": 100, "devwin": 30}
    by_acct = device_daily(linked, f.since, f.until, by="account")
    assert by_acct[today] == {"claude:work": 130}
    assert device_daily(linked, f.since, f.until, device="devlap") == {
        datetime.fromtimestamp(hour_of(NOW - 3600) - 2 * DAY).date(): {"devlap": 9}}
    with pytest.raises(ValueError):
        device_daily(linked, None, None, by="harness")


def test_quota_split_counts_this_machine_against_every_device(linked):
    h0 = hour_of(NOW - 3600)
    assert quota_split(linked, "claude:work", NOW - 5 * 3600, NOW, "") == (100, 130)
    assert quota_split(linked, "claude:work", NOW - 5 * 3600, NOW, "devmini") == (100, 130)   # its own id is this machine
    assert quota_split(linked, "claude:work", h0 - 3 * DAY, NOW, "devwin") == (30, 139)
    assert quota_split(Query(linked.reader()), "claude:work", NOW - 5 * 3600, NOW, "") == (100, 130)


def test_no_local_tokens_gives_zero_here(linked):
    assert quota_split(linked, "claude:team", NOW - 7 * DAY, NOW, "") == (0, 5)
    assert quota_split(linked, "claude:nobody", NOW - 7 * DAY, NOW, "") == (0, 0)


def test_one_device_has_nothing_elsewhere(tmp_path):
    a = Store(tmp_path / "solo.sqlite", device_id="devmini")
    usage(a, "claude:a1", "claude:work", 100, hour_of(NOW - 3600))
    a.commit()
    rows = device_account_matrix(a, None, None)
    assert {r.device_id for r in rows} == {""} and all(r.is_self for r in rows)
    assert quota_split(a, "claude:work", NOW - DAY, NOW, "") == (100, 100)
