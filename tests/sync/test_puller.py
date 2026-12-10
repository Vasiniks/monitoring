import gzip
import io
import json
import threading
from functools import partial

import pytest

from agentmon.query import Filters, Query
from agentmon.store import _DEVICE_ID_RE, Store, valid_device_id
from agentmon.sync import LinkConfig
from agentmon.sync.puller import discover, is_tailnet, pull_all, pull_peer
from agentmon.sync.server import make_server

KEY = "k-test-key-0123456789"
ok = lambda ip: True  # noqa: E731 - 127.0.0.1 is not a tailnet address
pull = partial(pull_peer, allow=ok)


def fill(s, n=3):
    for i in range(n):
        uid = f"claude:s{i}"
        s.upsert_session(uid, harness="claude", sid=f"s{i}", account="claude:x", project="/home/u/proj", title="t")
        s.add_usage(uid, "claude", "claude:x", "m", 1e9 + i * 7200, input=5 + i, output=2, cost=0.5)
        s.recompute_sessions([uid])
    s.commit()


def tokens(s):
    return Query(s.reader()).kpis(Filters.for_range("all"))["tokens"]


def state(b, pid):
    return b.conn.execute("SELECT state, cursor FROM devices WHERE id=?", (pid,)).fetchone()


class Resp:
    def __init__(self, status, body, headers=None):
        self.status, self._body, self.headers = status, body, headers or {}

    def read(self, n=-1):
        return self._body if n is None or n < 0 else self._body[:n]

    def close(self):
        pass


def fake_opener(status, body, headers=None, calls=None):
    def opener(req, timeout=None):
        if calls is not None:
            calls.append(req)
        return Resp(status, body, headers)
    return opener


@pytest.fixture
def two_served_stores(tmp_path):
    a = Store(tmp_path / "a.sqlite", device_id="deva")
    fill(a)
    srv = make_server(a.path, KEY, "127.0.0.1", 0, lambda: [{"uid": "claude:s1", "harness": "claude", "since": 1.5}],
                      store=a, name="a")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = Store(tmp_path / "b.sqlite", device_id="devb")
    peer = {"id": "deva", "name": "a", "os": "linux", "ip": "127.0.0.1", "port": srv.server_address[1]}
    yield a, b, peer
    srv.shutdown()
    srv.server_close()


def test_pull_between_two_stores(two_served_stores):
    a, b, peer = two_served_stores
    assert pull(b, peer, KEY) > 0
    assert tokens(b) == tokens(a)
    assert pull(b, peer, KEY) == 0
    assert state(b, "deva")[0] == "synced"


def test_pull_incremental(two_served_stores):
    a, b, peer = two_served_stores
    pull(b, peer, KEY)
    a.add_usage("claude:z", "claude", "claude:x", "m", 2e9, input=7)
    a.commit()
    assert pull(b, peer, KEY) == 1


def test_pull_timeout_keeps_data(two_served_stores):
    a, b, peer = two_served_stores
    pull(b, peer, KEY)
    before = tokens(b)

    def opener(*a, **k):
        raise TimeoutError

    assert pull(b, peer, KEY, opener=opener) == 0
    assert tokens(b) == before
    assert state(b, "deva")[0] == "unreachable"


def test_pull_bad_payload_rolls_back(two_served_stores):
    a, b, peer = two_served_stores
    body = b'{"device_id": "x", "rev": 9, "more": false, "usage": [{"uid": 1}], "sessions": [], "accounts": []}'
    pull(b, peer, KEY, opener=fake_opener(200, body))
    assert b.conn.execute("SELECT count(*) FROM usage WHERE device=?", (peer["id"],)).fetchone()[0] == 0
    assert b.conn.execute("SELECT cursor FROM devices WHERE id=?", (peer["id"],)).fetchone()[0] == 0


def test_bad_row_with_right_device_id_rolls_back(two_served_stores):
    a, b, peer = two_served_stores
    body = json.dumps({"device_id": "deva", "epoch": "e", "rev": 9, "more": False, "sessions": [], "accounts": [],
                       "usage": [{"uid": 1}]}).encode()
    assert pull(b, peer, KEY, opener=fake_opener(200, body)) == 0
    assert state(b, "deva")[1] == 0


def test_non_tailnet_address_is_skipped_without_a_request(two_served_stores):
    a, b, peer = two_served_stores
    calls = []
    assert pull_peer(b, peer, KEY, opener=fake_opener(200, b"{}", calls=calls)) == 0   # default allow
    assert calls == []
    assert state(b, "deva")[0] == "unreachable"
    assert not is_tailnet("127.0.0.1") and not is_tailnet("192.168.1.2") and not is_tailnet("junk")
    assert is_tailnet("100.64.0.1") and is_tailnet("100.127.255.254") and is_tailnet("fd7a:115c:a1e0::1")
    assert not is_tailnet("100.128.0.1") and not is_tailnet("fd7a:115c:a1e1::1")


def test_epoch_change_restarts_from_zero(two_served_stores):
    a, b, peer = two_served_stores
    pull(b, peer, KEY)
    assert state(b, "deva")[1] > 0
    a.reset()                                   # peer rebuilt its index: new epoch, revs restart
    a.add_usage("claude:n", "claude", "claude:x", "m", 3e9, input=11)
    a.commit()
    assert pull(b, peer, KEY) == 1
    assert tokens(b) == tokens(a)               # old-epoch rows were forgotten, not double counted
    assert b.conn.execute("SELECT epoch FROM devices WHERE id='deva'").fetchone()[0] == a.epoch


def test_mismatched_device_id_is_rejected(two_served_stores):
    a, b, peer = two_served_stores
    body = json.dumps({"device_id": "evil", "epoch": "e", "rev": 3, "more": False, "sessions": [], "accounts": [],
                       "usage": []}).encode()
    pull(b, peer, KEY, opener=fake_opener(200, body))
    assert b.conn.execute("SELECT count(*) FROM devices WHERE id='evil'").fetchone()[0] == 0
    assert state(b, "deva")[1] == 0 and state(b, "deva")[0] == "unreachable"


def test_bad_peer_id_is_never_pulled(two_served_stores):
    a, b, peer = two_served_stores
    calls = []
    for bad in ("", "abc\n", None, 5, "../x", "devb"):
        assert pull(b, dict(peer, id=bad), KEY, opener=fake_opener(200, b"{}", calls=calls)) == 0
    assert calls == []


def test_device_id_regex_is_strict():
    assert _DEVICE_ID_RE.match("abc\n") is None
    assert not valid_device_id("abc\n")
    assert not valid_device_id(5) and not valid_device_id(None) and not valid_device_id("")
    assert valid_device_id("win-desk.1_x")
    with pytest.raises(ValueError):
        Store.forget_device(Store.__new__(Store), "abc\n")


def test_gzip_bomb_is_capped(two_served_stores, monkeypatch):
    a, b, peer = two_served_stores
    monkeypatch.setattr("agentmon.sync.puller.MAX_BODY", 1000)
    bomb = gzip.compress(b" " * 5000)
    assert len(bomb) < 1000
    assert pull(b, peer, KEY, opener=fake_opener(200, bomb, {"Content-Encoding": "gzip"})) == 0
    assert state(b, "deva")[0] == "unreachable"
    big = b" " * 2000     # raw cap
    assert pull(b, peer, KEY, opener=fake_opener(200, big)) == 0


def test_key_goes_in_the_header_only(two_served_stores):
    a, b, peer = two_served_stores
    calls = []
    body = json.dumps({"device_id": "deva", "epoch": "e", "rev": 0, "more": False, "sessions": [], "accounts": [],
                       "usage": []}).encode()
    pull(b, peer, KEY, opener=fake_opener(200, body, calls=calls))
    assert calls and all(KEY not in r.full_url for r in calls)
    assert calls[0].get_header("Authorization") == f"Bearer {KEY}"


def test_live_sessions_of_peers(two_served_stores):
    from agentmon.sync.puller import peer_live
    a, b, peer = two_served_stores
    pull(b, peer, KEY)
    assert peer_live()["deva"] == [{"uid": "claude:s1", "harness": "claude", "since": 1.5}]


def test_discover_and_pull_all(two_served_stores):
    a, b, peer = two_served_stores
    ts = lambda: [{"name": "a", "dns": "a.ts.net", "ip": "127.0.0.1", "os": "linux", "online": True},  # noqa: E731
                  {"name": "off", "dns": "", "ip": "100.64.0.9", "os": "windows", "online": False}]
    link = LinkConfig(key=KEY)
    # the fake peer answers hello on its own port
    found = discover(link, KEY, peers=ts, store=b, allow=ok, port=peer["port"])
    assert [d["id"] for d in found] == ["deva"] and "deva" in link.peers
    assert "KEY" not in json.dumps(link.peers)
    out = pull_all(b, link, KEY, peers=ts, allow=ok, port=peer["port"])
    assert out["deva"] > 0 and tokens(b) == tokens(a)
