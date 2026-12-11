import gzip
import io
import json
import socket
import threading
import time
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
        self.status, self._io, self.headers = status, io.BytesIO(body), headers or {}

    def read(self, n=-1):
        return self._io.read(n)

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
    ts = lambda: [{"name": "a", "dns": "a.ts.net", "ip": "127.0.0.1", "os": "linux", "online": True, "user": 1, "sharee": False},  # noqa: E731
                  {"name": "off", "dns": "", "ip": "100.64.0.9", "os": "windows", "online": False, "user": 1, "sharee": False}]
    link = LinkConfig(key=KEY)
    # the fake peer answers hello on its own port
    found = discover(link, KEY, peers=ts, store=b, allow=ok, port=peer["port"], self_user=lambda: 1)
    assert [d["id"] for d in found] == ["deva"] and "deva" in link.peers
    assert "KEY" not in json.dumps(link.peers)
    out = pull_all(b, link, KEY, peers=ts, allow=ok, port=peer["port"], self_user=lambda: 1)
    assert out["deva"] > 0 and tokens(b) == tokens(a)


def _ts(user=1, sharee=False, ip="127.0.0.1"):
    return lambda: [{"name": "a", "dns": "", "ip": ip, "os": "linux", "online": True, "user": user, "sharee": sharee}]


def test_discover_skips_other_users_and_sharees_and_unknown_self(two_served_stores):
    a, b, peer = two_served_stores
    kw = dict(store=b, allow=ok, port=peer["port"])
    assert discover(LinkConfig(key=KEY), KEY, peers=_ts(user=2), self_user=lambda: 1, **kw) == []
    assert discover(LinkConfig(key=KEY), KEY, peers=_ts(sharee=True), self_user=lambda: 1, **kw) == []
    assert discover(LinkConfig(key=KEY), KEY, peers=_ts(), self_user=lambda: None, **kw) == []
    assert len(discover(LinkConfig(key=KEY), KEY, peers=_ts(), self_user=lambda: 1, **kw)) == 1


def test_ignored_devices_are_not_rediscovered(two_served_stores):
    a, b, peer = two_served_stores
    link = LinkConfig(key=KEY, ignored=["deva"])
    kw = dict(store=b, allow=ok, port=peer["port"], self_user=lambda: 1)
    assert discover(link, KEY, peers=_ts(), **kw) == [] and link.peers == {}
    assert pull_all(b, link, KEY, peers=_ts(), allow=ok, port=peer["port"], self_user=lambda: 1) == {}


def test_peer_ip_is_not_stored(two_served_stores):
    a, b, peer = two_served_stores
    pull(b, peer, KEY)
    assert b.conn.execute("SELECT ip FROM devices WHERE id='deva'").fetchone()[0] is None


def test_scope_ids_and_noncanonical_addresses_are_not_tailnet():
    assert not is_tailnet("fd7a:115c:a1e0::1%eth0") and not is_tailnet("fd7a:115c:a1e0:0:0:0:0:1")
    assert not is_tailnet("100.064.0.1") and not is_tailnet(None) and not is_tailnet(5)


def test_live_rows_are_cleaned():
    from agentmon.sync.puller import _clean_live
    rows = _clean_live([{"uid": "a\x1b[31mb", "harness": "cl\naude", "since": 1.0},
                        {"uid": "x", "harness": "claude", "since": float("nan")},
                        {"uid": "y" * 500, "harness": "h" * 99, "since": None}, {"uid": 1, "harness": "c"}, "junk"])
    assert rows[0] == {"uid": "a[31mb", "harness": "claude", "since": 1.0}
    assert len(rows) == 2 and len(rows[1]["uid"]) == 200 and len(rows[1]["harness"]) == 32


def test_redirects_are_not_followed_and_proxies_ignored(monkeypatch):
    from agentmon.sync import puller as pl
    seen = []

    class Target(threading.Thread):
        pass

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        c, _ = srv.accept()
        seen.append(c.recv(4096))
        c.sendall(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:1/x\r\nContent-Length: 0\r\n\r\n")
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    with pytest.raises(Exception):
        pl._get_json(f"http://127.0.0.1:{srv.getsockname()[1]}/v1/hello", KEY, 2, pl._open)
    assert seen and seen[0].startswith(b"GET /v1/hello")     # reached the target directly, not the proxy
    srv.close()


def test_slow_drip_hits_the_deadline(two_served_stores, monkeypatch):
    a, b, peer = two_served_stores
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            try:
                for _ in range(200):
                    c.sendall(b"x")
                    time.sleep(0.1)
            except OSError:
                pass

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr("agentmon.sync.puller.PULL_TIMEOUT", 1.0)
    t = time.monotonic()
    assert pull(b, dict(peer, port=srv.getsockname()[1]), KEY) == 0
    assert time.monotonic() - t < 4
    assert state(b, "deva")[0] == "unreachable"
    srv.close()


def _drip_server(payload, delay=0.1, n=400):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            try:
                c.recv(4096)
                for i in range(n):
                    c.sendall(payload[i:i + 1] if i < len(payload) else b"x")   # status line, then header bytes
                    time.sleep(delay)
            except OSError:
                pass

    threading.Thread(target=serve, daemon=True).start()
    return srv


def test_header_drip_hits_the_deadline():
    from agentmon.sync import puller as pl
    srv = _drip_server(b"HTTP/1.1 200 OK\r\nX-Slow: " + b"a" * 5000)
    t = time.monotonic()
    with pytest.raises(Exception):
        pl._get_json(f"http://127.0.0.1:{srv.getsockname()[1]}/v1/hello", KEY, 1.0, pl._open)
    assert time.monotonic() - t < 3
    srv.close()


def test_discover_is_bounded_by_a_dripping_hello(two_served_stores, monkeypatch):
    a, b, peer = two_served_stores
    srv = _drip_server(b"HTTP/1.1 200 OK\r\n")
    monkeypatch.setattr("agentmon.sync.puller.HELLO_TIMEOUT", 1.0)
    t = time.monotonic()
    assert discover(LinkConfig(key=KEY), KEY, peers=_ts(), store=b, allow=ok, port=srv.getsockname()[1],
                    self_user=lambda: 1) == []
    assert time.monotonic() - t < 5
    srv.close()


def test_stale_link_entry_now_owned_by_another_user_gets_no_key(two_served_stores):
    a, b, peer = two_served_stores
    calls = []
    link = LinkConfig(key=KEY, peers={"deva": {"name": "a", "ip": "127.0.0.1"}})
    b.set_meta("discovered", time.time())
    for kw in (dict(user=2), dict(sharee=True)):
        out = pull_all(b, link, KEY, peers=_ts(**kw), opener=fake_opener(200, b"{}", calls=calls), allow=ok,
                       port=peer["port"], self_user=lambda: 1)
        assert out == {"deva": 0} and calls == []
        assert state(b, "deva")[0] == "unreachable"
    # unknown IP, unknown Self.UserID or an unqueryable Tailscale: nobody is pulled either
    for peers, su in ((lambda: [], lambda: 1), (_ts(), lambda: None)):
        pull_all(b, link, KEY, peers=peers, opener=fake_opener(200, b"{}", calls=calls), allow=ok,
                 port=peer["port"], self_user=su)
        assert calls == []
    assert pull_all(b, link, KEY, peers=_ts(), allow=ok, port=peer["port"], self_user=lambda: 1)["deva"] > 0


# ── the live part alone, and this device's own serve ──

TS_IP = "100.64.0.2"


def _live_page(live, device_id="deva"):
    return json.dumps({"device_id": device_id, "epoch": "e1", "rev": 2**62, "more": False, "sessions": [], "usage": [],
                       "accounts": [], "live": live}).encode()


def test_fetch_peer_live_is_the_live_part_only_and_cleaned():
    from agentmon.sync.puller import fetch_peer_live, peer_live
    link = LinkConfig(key=KEY, peers={"deva": {"name": "a", "ip": TS_IP}, "devb": {"name": "b", "ip": "100.64.0.3"}})
    calls = []
    live = [{"uid": "claude:s1", "harness": "claude", "since": 1.5, "path": "/home/u/secret", "first_prompt": "p"},
            {"uid": "x\x1b[31m", "harness": "codex", "since": float("inf")}, "junk", {"uid": 7, "harness": "h"}]
    out = fetch_peer_live(link, KEY, peers=_ts(ip=TS_IP), opener=fake_opener(200, _live_page(live), calls=calls),
                          self_user=lambda: 1, device_id="devb0")
    assert out == {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.5}], "devb": []}   # R58; devb is not on the tailnet now
    assert peer_live()["deva"] == out["deva"] and peer_live()["devb"] == []
    req, = calls
    assert req.full_url == f"http://{TS_IP}:47100/v1/pull?since={2**62}&limit=1"                    # past every rev: no rows
    assert req.get_header("Authorization") == f"Bearer {KEY}" and KEY not in req.full_url
    # a peer that answers as another device, an error status and garbage are all nobody at work
    for opener in (fake_opener(200, _live_page(live, "devx")), fake_opener(401, b""), fake_opener(200, b"[1]")):
        assert fetch_peer_live(link, KEY, peers=_ts(ip=TS_IP), opener=opener, self_user=lambda: 1, device_id="devb0")["deva"] == []
    assert peer_live()["deva"] == []


def test_fetch_peer_live_sends_the_key_only_where_pull_all_would():
    """R57: a linked, not ignored device that Tailscale now says is online, this user's and not shared in."""
    from agentmon.sync.puller import fetch_peer_live
    calls = []
    opener = fake_opener(200, _live_page([{"uid": "claude:s1", "harness": "claude", "since": 1.5}]), calls=calls)
    link = LinkConfig(key=KEY, peers={"deva": {"name": "a", "ip": TS_IP}})
    fetch = partial(fetch_peer_live, link, KEY, opener=opener, device_id="devb0")
    off = lambda: [{"name": "a", "dns": "", "ip": TS_IP, "os": "linux", "online": False, "user": 1, "sharee": False}]  # noqa: E731
    for kw in (dict(peers=_ts(user=2, ip=TS_IP), self_user=lambda: 1),          # the address is another user's node now
               dict(peers=_ts(sharee=True, ip=TS_IP), self_user=lambda: 1),      # shared in from another tailnet
               dict(peers=lambda: [], self_user=lambda: 1),                      # Tailscale cannot be asked
               dict(peers=_ts(ip="100.64.0.9"), self_user=lambda: 1),            # not at that address any more
               dict(peers=_ts(ip=TS_IP), self_user=lambda: None),                # no Self.UserID
               dict(peers=off, self_user=lambda: 1)):                            # asleep
        assert fetch(**kw) == {"deva": []} and calls == []
    # a stored address that is not a Tailscale one never gets the key, whatever Tailscale is said to say
    lan = LinkConfig(key=KEY, peers={"deva": {"name": "a", "ip": "192.168.1.9"}})
    assert fetch_peer_live(lan, KEY, peers=_ts(ip="192.168.1.9"), opener=opener, self_user=lambda: 1,
                           device_id="devb0") == {"deva": []} and calls == []
    # an unlinked (ignored) device, this device itself and a bad id are not asked and not listed
    odd = LinkConfig(key=KEY, peers={"deva": {"ip": TS_IP}, "devb0": {"ip": TS_IP}, "bad id": {"ip": TS_IP}}, ignored=["deva"])
    assert fetch_peer_live(odd, KEY, peers=_ts(ip=TS_IP), opener=opener, self_user=lambda: 1, device_id="devb0") == {}
    assert calls == []
    assert fetch(peers=_ts(ip=TS_IP), self_user=lambda: 1) == {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.5}]}
    assert len(calls) == 1


def test_fetch_peer_live_writes_nothing_and_one_slow_peer_does_not_hold_the_rest(tmp_path, monkeypatch):
    import agentmon.sync.puller as pl
    monkeypatch.setattr(pl, "LIVE_TIMEOUT", 0.3)
    link = LinkConfig(key=KEY, peers={"deva": {"ip": TS_IP}, "devc": {"ip": "100.64.0.4"}})
    two = lambda: _ts(ip=TS_IP)() + _ts(ip="100.64.0.4")()  # noqa: E731

    def opener(req, timeout=None):
        if "100.64.0.4" in req.full_url:
            time.sleep(5)
        return Resp(200, _live_page([{"uid": "claude:s1", "harness": "claude", "since": 1.5}]))

    t0 = time.monotonic()
    out = pl.fetch_peer_live(link, KEY, peers=two, opener=opener, self_user=lambda: 1, device_id="devb0")
    assert time.monotonic() - t0 < 4 and out == {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.5}], "devc": []}
    assert link.peers == {"deva": {"ip": TS_IP}, "devc": {"ip": "100.64.0.4"}}      # no discovery, nothing saved


def test_local_serve_running_is_a_hello_to_this_devices_tailscale_address(monkeypatch):
    import agentmon.sync.tailscale as ts
    from agentmon.sync.puller import HELLO_TIMEOUT, local_serve_running
    calls = []
    hello = lambda did, status=200: lambda req, timeout=None: calls.append((req, timeout)) or Resp(  # noqa: E731
        status, json.dumps({"device_id": did}).encode())
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: "100.64.0.1")
    assert local_serve_running(KEY, "dev0", hello("dev0"))
    (req, timeout), = calls
    assert req.full_url == "http://100.64.0.1:47100/v1/hello" and timeout == HELLO_TIMEOUT
    assert req.get_header("Authorization") == f"Bearer {KEY}" and KEY not in req.full_url
    assert not local_serve_running(KEY, "dev1", hello("dev0"))                  # another index's server
    assert not local_serve_running(KEY, "dev0", hello("dev0", 401))
    assert not local_serve_running(KEY, "dev0", fake_opener(200, b"not json"))
    assert local_serve_running(KEY, "dev0", hello("dev0"), port=5)
    assert calls[-1][0].full_url == "http://100.64.0.1:5/v1/hello"
    calls.clear()
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: "192.168.1.20")     # the key leaves for the tailnet only
    assert not local_serve_running(KEY, "dev0", hello("dev0")) and not calls
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: None)               # Tailscale is off
    assert not local_serve_running(KEY, "dev0", hello("dev0")) and not calls


def test_fetch_peer_live_from_a_real_server_brings_no_rows(two_served_stores):
    from agentmon.sync.puller import fetch_peer_live
    a, b, peer = two_served_stores
    link = LinkConfig(key=KEY, peers={"deva": {"name": "a", "ip": "127.0.0.1"}})
    out = fetch_peer_live(link, KEY, peers=_ts(), allow=ok, port=peer["port"], self_user=lambda: 1, device_id="devb")
    assert out == {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.5}]}
    assert tokens(b) == 0 and state(b, "deva") is None                          # the index is as it was
    assert fetch_peer_live(link, "wrong-key", peers=_ts(), allow=ok, port=peer["port"], self_user=lambda: 1,
                           device_id="devb") == {"deva": []}
