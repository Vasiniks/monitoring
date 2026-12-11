"""r7: the device-first parts of the view model, and the pull log."""
import re
import time
from collections import deque
from dataclasses import dataclass

from conftest import demo_store, pinned_now

from agentmon.query import Filters, Query
from agentmon.store import Store, hour_of
from agentmon.tui.model import PULL_LOG_MAX, _window_seconds, LiveTracker, PullEvent, build_view_model, pull_log, record_pulls, _state_text
from agentmon.tui.app import Pulled, _device_tokens

NOW = time.time()
DAY = 86400


@dataclass
class St:
    view: str = "daily"
    device: str = "all"
    search: str = ""
    metric: str = "tokens"

    def filters(self, now=None):
        return Filters.for_range("30d", now)


def usage(store, uid, account, tokens, hour):
    harness = account.split(":")[0]
    store.upsert_session(uid, harness=harness, sid=uid.split(":")[-1], account=account, project="/p")
    store.add_usage(uid, harness, account, "m", hour, input=tokens)
    store.recompute_sessions([uid])


def pulled_store(tmp_path):
    a = Store(tmp_path / "a.sqlite", device_id="devmini")
    usage(a, "claude:a1", "claude:work", 100, hour_of(time.time()))
    a.upsert_account("claude", "work", quota={"buckets": [
        {"name": "5h window", "remaining": 0.4, "resets_at": NOW + 3600},
        {"name": "weekly", "remaining": 0.5, "resets_at": NOW + DAY},
        {"name": "mystery", "remaining": 0.5}]})
    b = Store(tmp_path / "b.sqlite", device_id="devwin")
    usage(b, "claude:b1", "claude:work", 300, hour_of(time.time()))
    b.commit()
    page = b.export_since(0, 1000)
    a.apply_peer("devwin", page, cursor=page["rev"], epoch=page["epoch"])
    a.conn.execute("UPDATE devices SET name='win-desk', state='synced', last_pull=? WHERE id='devwin'", (time.time() - 30,))
    a.commit()
    return a


def vm_of(store, **kw):
    return build_view_model(Query(store.reader()), St(), {}, LiveTracker(), False, **kw)


def test_devices_carry_totals_share_accounts_and_a_state(tmp_path):
    vm = vm_of(pulled_store(tmp_path))
    me, win = vm.devices
    assert (me["is_self"], me["state_text"], me["id"]) == (True, "this machine", "")
    assert (win["is_self"], win["name"]) == (False, "win-desk") and re.fullmatch(r"pulled \d+s ago", win["state_text"])
    assert me["totals"] == {"today": 100, "range": 100, "all": 100} and win["totals"] == {"today": 300, "range": 300, "all": 300}
    assert (me["share"], win["share"]) == (0.25, 0.75)
    assert win["accounts"] == [{"key": "claude:work", "harness": "claude", "label": "account work", "tokens": 300,
                                "estimated": 0}]
    assert me["estimates"] == win["estimates"] == {"today": 0, "range": 0, "all": 0}     # nothing here is imported
    assert [(m.device_id, m.tokens) for m in vm.matrix] == [("", 100), ("devwin", 300)] and vm.matrix[0].device_name == me["name"]
    assert {d: sum(v.values()) for d, v in vm.device_daily.items()} == {max(vm.device_daily): 400}
    assert vm.pull_log == []


def test_device_states_in_words():
    d = {"id": "x", "state": "synced", "last_pull": NOW - 45}
    assert _state_text(d, NOW) == "pulled 45s ago"
    assert _state_text({**d, "last_pull": NOW - 400}, NOW) == "pulled 6m ago"
    assert _state_text({**d, "state": "asleep", "last_pull": NOW - 2 * 3600}, NOW) == "asleep · 2h ago"
    assert _state_text({**d, "state": "unreachable", "last_pull": NOW - 20}, NOW) == "asleep · 0m ago"
    assert _state_text({"id": "x", "state": "asleep"}, NOW) == "asleep"
    assert _state_text({"id": ""}, NOW) == "this machine"


def test_quota_here_frac_is_this_machines_share_of_the_window(tmp_path):
    vm = vm_of(pulled_store(tmp_path))
    by = {q["window"]: q["here_frac"] for q in vm.quotas}
    assert by["5h window"] == 0.25 and by["weekly"] == 0.25 and by["mystery"] is None


def test_a_quota_with_no_local_tokens_is_all_elsewhere(tmp_path):
    a = Store(tmp_path / "a.sqlite", device_id="devmini")
    a.upsert_account("claude", "team", quota={"buckets": [{"name": "weekly", "remaining": 0.5, "resets_at": NOW + DAY}]})
    a.commit()
    assert [q["here_frac"] for q in vm_of(a).quotas] == [0.0]


def test_one_device_is_one_entry_with_nothing_elsewhere(tmp_path):
    a = Store(tmp_path / "solo.sqlite", device_id="devmini")
    usage(a, "claude:a1", "claude:work", 100, hour_of(time.time()))
    a.upsert_account("claude", "work", quota={"buckets": [{"name": "weekly", "remaining": 0.5, "resets_at": NOW + DAY}]})
    a.commit()
    vm = vm_of(a)
    assert len(vm.devices) == 1 and vm.devices[0]["share"] == 1.0 and vm.devices[0]["is_self"]
    assert {m.device_id for m in vm.matrix} == {""} and vm.quotas[0]["here_frac"] == 1.0


def test_demo_matrix_sums_to_the_range_total():
    store, live = demo_store()
    q = Query(store.reader())
    vm = build_view_model(q, St(), live, LiveTracker(), True, now=pinned_now())
    assert sum(m.tokens for m in vm.matrix) == q.kpis(St().filters(pinned_now()))["tokens"] == sum(d["totals"]["range"] for d in vm.devices)
    assert vm.matrix[0].is_self and vm.devices[0]["is_self"] and vm.devices[0]["name"] == "macbook"
    assert all(0 <= q["here_frac"] <= 1 for q in vm.quotas)


def test_a_pull_event_is_the_tokens_newly_inserted(tmp_path):
    a = pulled_store(tmp_path)
    before = _device_tokens(a)
    b = Store(tmp_path / "b.sqlite", device_id="devwin")
    usage(b, "claude:b2", "claude:work", 55, hour_of(NOW - 7200))
    b.commit()
    page = b.export_since(0, 1000)
    a.apply_peer("devwin", page, cursor=page["rev"], epoch=page["epoch"])
    delta = _device_tokens(a)["devwin"] - before["devwin"]
    assert delta == 55
    log = pull_log()
    assert record_pulls(log, {"devwin": delta}, 12.0) == [PullEvent("devwin", 12.0, 55)]
    assert [vm_of(a, pulls=log).pull_log] == [[PullEvent("devwin", 12.0, 55)]]


def test_the_log_keeps_the_last_twenty():
    log = pull_log()
    assert isinstance(log, deque) and log.maxlen == PULL_LOG_MAX == 20
    for i in range(25):
        record_pulls(log, {"deva": i}, float(i))
    assert [e.token_delta for e in log] == list(range(5, 25))
    assert Pulled("pulled").tokens == {}


def test_today_starts_at_midnight(tmp_path):
    from datetime import datetime
    mid = datetime.combine(datetime.fromtimestamp(time.time()).date(), datetime.min.time()).timestamp()
    a = Store(tmp_path / "t.sqlite", device_id="devmini")
    usage(a, "claude:y", "claude:work", 7, hour_of(mid - 1800) if hour_of(mid - 1800) < mid else mid - 1800)
    usage(a, "claude:t", "claude:work", 100, mid + 1800)
    a.commit()
    vm = vm_of(a)
    assert vm.devices[0]["totals"]["today"] == 100 and vm.devices[0]["totals"]["all"] == 107


def test_window_names_are_not_matched_by_substring():
    assert [_window_seconds(n) for n in ("5h window", "weekly", "seven_day", "daily", "day", "monthly")] == [
        5 * 3600, 7 * 86400, 7 * 86400, 86400, 86400, 30 * 86400]
    assert _window_seconds("birthday") is None and _window_seconds("mystery") is None and _window_seconds("") is None
