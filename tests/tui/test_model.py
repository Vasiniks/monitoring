import time
from dataclasses import dataclass

from conftest import demo_store, pinned_now

from agentmon.demo import LABELS
from agentmon.query import Filters, Query
from agentmon.store import Store
from agentmon.tui.model import LiveTracker, ViewModel, build_view_model, quota_names


@dataclass
class St:
    view: str = "daily"
    device: str = "all"
    search: str = ""
    metric: str = "tokens"

    def filters(self, now=None):
        return Filters.for_range("30d", now)


def test_demo_view_model():
    store, live = demo_store()
    q = Query(store.reader())
    vm = build_view_model(q, St(), live, LiveTracker(), True, now=pinned_now())
    assert isinstance(vm, ViewModel) and vm.demo
    assert vm.alltime["tokens"] > 0 and len(vm.daily) == 385
    assert vm.ring_items and vm.ring_items[0][1] >= vm.ring_items[-1][1]
    assert len(vm.live) == 3 and vm.models["rows"] and vm.sessions and vm.projects and vm.accounts
    hot = max(vm.quotas, key=lambda x: x["used_pct"])                    # the mockup's windows
    assert (hot["used_pct"], hot["window"]) == (88, "weekly") and len(vm.quotas) == 6
    assert {"account", "window", "used_pct", "resets_at"} <= set(vm.quotas[0])
    me = vm.devices[0]
    assert me["name"] == "macbook" and me["os"] == "macOS" and me["state"] == "this device" and me["ago"] == "now"
    assert {d["os"] for d in vm.devices[1:]} == {"Windows"}
    assert {d["state"] for d in vm.devices[1:]} == {"synced", "asleep"}
    assert vm.tokens_per_min == 0
    assert vm.harnesses == ["claude", "opencode", "codex", "muse", "gemini"]        # the palette's order


def test_quota_rows_name_an_account_without_its_note():
    def names(*labels):
        return list(quota_names([{"key": f"k{i}", "label": label} for i, label in enumerate(labels)]).values())

    assert names("alex@ (personal)", "work@acme", "codex plus") == ["alex@", "work@acme", "codex plus"]
    assert names("alex@ (personal)", "alex@ (work)") == ["alex@ (personal)", "alex@ (work)"]    # they would be one name
    assert names("alex@ (personal)", "alex@") == ["alex@ (personal)", "alex@"]
    assert names("(personal)", "a (b) c", "a  (b (c))", "", None) == ["(personal)", "a (b) c", "a  (b (c))", "", ""]
    assert quota_names([]) == {}
    store, live = demo_store()
    vm = build_view_model(Query(store.reader(), dict(LABELS)), St(), live, LiveTracker(), True, now=pinned_now())
    assert [(x["account"], x["window"], x["used_pct"]) for x in sorted(vm.quotas, key=lambda x: -x["used_pct"])] == [
        ("work@acme", "weekly", 88), ("work@acme", "5h window", 82), ("codex plus", "5h window", 75),
        ("alex@", "weekly", 59), ("gemini free", "daily", 22), ("alex@", "5h window", 18)]
    assert {a["label"] for a in vm.accounts} == set(LABELS.values())    # the accounts keep their whole names


def test_harnesses_ignore_the_filters(tmp_path):
    store, live = demo_store()
    q = Query(store.reader())

    @dataclass
    class OnlyCodex(St):
        def filters(self, now=None):
            return Filters.for_range("24h", now, harnesses=frozenset({"codex"}))

    vm = build_view_model(q, OnlyCodex(), live, LiveTracker(), True, now=pinned_now())
    assert set(vm.alltime["by_harness"]) == {"codex"} and len(vm.harnesses) == 5
    st = Store(tmp_path / "t.sqlite", device_id="me")
    st.add_usage("qwen:1", "qwen", "qwen:default", "qwen3-coder", time.time(), input=5)
    st.add_usage("codex:1", "codex", "codex:default", "gpt-5.5", time.time(), input=5)
    st.add_usage("aider:1", "aider", "aider:default", "gpt-5.5", time.time(), input=5)
    st.commit()
    assert build_view_model(Query(st.reader()), St(), {}, LiveTracker(), False).harnesses == ["codex", "aider", "qwen"]
    empty = Store(tmp_path / "e.sqlite", device_id="me")
    assert build_view_model(Query(empty.reader()), St(), {}, LiveTracker(), False).harnesses == []


def test_device_filter_search_metric(tmp_path):
    store, live = demo_store()
    q = Query(store.reader())
    a = build_view_model(q, St(), live, LiveTracker(), True, now=pinned_now())
    b = build_view_model(q, St(device="win-desk"), live, LiveTracker(), True, now=pinned_now())
    assert 0 < sum(r["tokens"] for r in b.models["rows"]) < sum(r["tokens"] for r in a.models["rows"])
    c = build_view_model(q, St(metric="sessions"), live, LiveTracker(), True, now=pinned_now())
    assert c.models["rows"][0]["peak"] >= 1
    s = build_view_model(q, St(search="zzz-no-match"), live, LiveTracker(), True, now=pinned_now())
    assert s.sessions == []


def test_device_ago_and_states(tmp_path):
    st = Store(tmp_path / "t.sqlite", device_id="me")
    now = time.time()
    rows = [("a", "synced", now - 120), ("b", "synced", now - 3 * 3600), ("c", "asleep", now - 2 * 86400),
            ("d", "unreachable", None), ("e", "synced", now - 5 * 86400)]
    for i, s, lp in rows:
        st.conn.execute("INSERT INTO devices(id,name,os,state,last_pull) VALUES(?,?,?,?,?)",
                        (i, i, {"a": "darwin", "b": "windows", "c": "linux"}.get(i, "Linux"), s, lp))
    st.commit()
    vm = build_view_model(Query(st.reader()), St(), {}, LiveTracker(), False)
    by = {d["id"]: d for d in vm.devices}
    assert by[""]["state"] == "this device" and by[""]["ago"] == "now" and not vm.demo
    assert (by["a"]["state"], by["a"]["ago"], by["a"]["os"]) == ("synced", "2m ago", "macOS")
    assert (by["b"]["state"], by["b"]["ago"], by["b"]["os"]) == ("unreachable", "3h ago", "Windows")
    assert (by["c"]["state"], by["c"]["ago"]) == ("asleep", "2d ago")
    assert (by["d"]["state"], by["d"]["ago"]) == ("unreachable", "–")
    assert by["e"]["state"] == "unreachable" and by["e"]["ago"] == "5d ago"


def test_tracker_ema_decays():
    t = LiveTracker()
    t.update({"a": 0}, 0.0)
    t.update({"a": 6000}, 10.0)
    hi = t.per_min
    t.update({"a": 6000}, 130.0)
    assert 0 < t.per_min < hi
