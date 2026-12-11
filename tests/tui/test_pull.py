"""Pulling from the linked devices in the app: every 30 s and on ``p``, and their live sessions.

Nothing here reaches a network or the Tailscale CLI: the puller's opener is a fake that refuses
every connection unless a test gives it answers, and ``conftest`` stubs Tailscale and keeps the
config and the index in a temporary folder.
"""

from __future__ import annotations

import io
import json
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest

import agentmon.sync.puller as pl
import agentmon.sync.tailscale as ts
import agentmon.tui.app as appmod
from conftest import demo_app

from agentmon.query import Filters, Query
from agentmon.store import Store
from agentmon.sync import LinkConfig
from agentmon.tui.app import AgentMon, Pulled, pull_linked
from agentmon.tui.canvas import Canvas
from agentmon.tui.cells import Buffer
from agentmon.tui.model import PRIVATE_FIELDS, LiveTracker, build_view_model, peer_live_map
from agentmon.tui.palette import C
from agentmon.tui.side import draw_live
from agentmon.tui.state import UiState

KEY = "k-test-key-0123456789"
ME, PEER = "100.64.0.1", "100.64.0.2"        # Tailscale addresses, made up
NOW = time.time()


# ── helpers ──

class Resp:
    def __init__(self, status: int, body: bytes):
        self.status, self._io, self.headers = status, io.BytesIO(body), {}

    def read(self, n=-1):
        return self._io.read(n)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def wire(monkeypatch):
    """Every request the puller would make, and no network: a connection is refused unless a test answers it."""
    calls: list = []

    def refuse(req, timeout=None):
        calls.append(req)
        raise ConnectionRefusedError

    monkeypatch.setattr(pl, "_open", refuse)
    monkeypatch.setattr(pl, "_live", {})
    return calls


def link(peers: dict | None = None) -> None:
    LinkConfig(key=KEY, peers=peers or {}).save()


def tailnet(monkeypatch, opener=None, peers=(), me=ME) -> None:
    """Tailscale is up: this device is ``me`` and ``peers`` are the others, all of user 7."""
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: me)
    monkeypatch.setattr(ts, "tailscale_self_user", lambda *a, **k: 7)
    monkeypatch.setattr(ts, "tailscale_peers", lambda *a, **k: [dict(p) for p in peers])
    monkeypatch.setattr(pl, "tailscale_peers", ts.tailscale_peers)
    if opener is not None:
        monkeypatch.setattr(pl, "_open", opener)


TS_PEER = {"name": "win-desk", "dns": "win-desk.ts.net", "ip": PEER, "os": "windows", "online": True, "user": 7,
           "sharee": False}


def served(device_id, live, reqs: list):
    """An opener for a tailnet where this device's ``mntr serve`` answers as ``device_id()`` and
    the device ``deva`` at ``PEER`` says ``live()`` is at work there."""
    def opener(req, timeout=None):
        reqs.append(req)
        u = urlsplit(req.full_url)
        if (u.hostname, u.path) == (ME, "/v1/hello"):
            return Resp(200, json.dumps({"device_id": device_id(), "name": "me", "os": "darwin"}).encode())
        assert (u.hostname, u.port, u.path) == (PEER, 47100, "/v1/pull")
        since = int(parse_qs(u.query)["since"][0])
        page = {"device_id": "deva", "epoch": "e1", "rev": since, "more": False, "sessions": [], "usage": [],
                "accounts": [], "live": live()}
        return Resp(200, json.dumps(page).encode())
    return opener


def peer_store(tmp_path, *, tokens: int = 900) -> Store:
    """Another device's index, with one session at work."""
    a = Store(tmp_path / "a.sqlite", device_id="deva")
    a.upsert_session("claude:s1", harness="claude", sid="s1", account="claude:x", project="/home/someone/src/payments",
                     title="Peer at work", first_prompt="a prompt that stays there", started=NOW - 600, updated=NOW - 30)
    a.add_usage("claude:s1", "claude", "claude:x", "claude-opus-5-5", NOW - 30, input=tokens)
    a.recompute_sessions(["claude:s1"])
    a.commit()
    return a


def take(store: Store, a: Store, name: str = "win-desk") -> int:
    """What a pull of ``a`` leaves in ``store``: its rows, and the device as synced under ``name``."""
    page = a.export_since(0, 5000)
    n = store.apply_peer(a.device_id, page, cursor=page["rev"], epoch=page["epoch"])
    pl._set_device(store, a.device_id, name=name, os="windows", state="synced", last_seen=time.time())
    return n


class Pulls:
    """Stands in for ``puller.pull_all``: notes each call and does what the test says a pull does."""

    def __init__(self, monkeypatch, then=lambda store: {}, live=None):
        self.calls: list[tuple] = []
        self.then, self.live = then, live or {}
        self.hold: threading.Event | None = None
        monkeypatch.setattr(pl, "pull_all", self)
        monkeypatch.setattr(pl, "peer_live", lambda: {k: list(v) for k, v in self.live.items()})

    def __call__(self, store, link, key):
        self.calls.append((store, link, key, threading.current_thread()))
        if self.hold is not None:
            assert self.hold.wait(10)
        return self.then(store)


async def settle(app, pilot) -> None:
    await app.workers.wait_for_complete()
    await pilot.pause()


def new_app(tmp_path) -> AgentMon:
    return AgentMon(store=Store(tmp_path / "e.sqlite"), collectors=[])


def text(buf: Buffer, y: int) -> str:
    return "".join(buf.get(x, y).ch for x in range(buf.cols))


def total(store: Store) -> int:
    return Query(store.reader()).kpis(Filters.for_range("all"))["tokens"]


# ── what a pull came to, in words ──

def test_the_toast_says_what_a_pull_came_to():
    assert Pulled("unlinked").words() == "not linked · run mntr link"
    assert Pulled("serve").words() == "mntr serve is already pulling"
    assert Pulled("failed").words() == "pull failed"
    assert Pulled("pulled").words() == "no linked devices found"
    assert Pulled("pulled", 2, 0).words() == "no linked device answered"
    assert Pulled("pulled", 1, 1, 40).words() == "pulled 1 device"
    assert Pulled("pulled", 2, 2).words() == "pulled 2 devices"
    assert Pulled("pulled", 3, 1).words() == "pulled 1 of 3 devices"
    assert KEY not in repr(LinkConfig(key=KEY))


# ── one pull, off the app ──

def test_unlinked_asks_nobody(tmp_path, monkeypatch, wire):
    asked = []
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: asked.append("ip") or ME)
    pulls = Pulls(monkeypatch)
    stores = []
    assert pull_linked(lambda: stores.append(1), "dev0") == Pulled("unlinked")
    assert not asked and not wire and not pulls.calls and not stores       # no Tailscale, no network, no Store


def test_own_serve_answering_leaves_the_rows_and_asks_for_live(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    reqs = []
    live = [{"uid": "claude:s1", "harness": "claude", "since": 1.0}]
    tailnet(monkeypatch, served(lambda: "dev0", lambda: live, reqs), peers=[TS_PEER])
    pulls = Pulls(monkeypatch)
    stores = []
    assert pull_linked(lambda: stores.append(1), "dev0") == Pulled("serve", live={"deva": live})
    assert not pulls.calls and not stores                                   # no pull of rows, no Store opened
    hello, ask = reqs
    assert hello.full_url == f"http://{ME}:47100/v1/hello" and ask.full_url.startswith(f"http://{PEER}:47100/v1/pull?since=")
    assert all(r.get_header("Authorization") == f"Bearer {KEY}" and KEY not in r.full_url for r in reqs)

    reqs.clear()                                                            # a server of another index is not ours
    tailnet(monkeypatch, served(lambda: "dev1", lambda: live, reqs), peers=[TS_PEER])
    assert pull_linked(lambda: Store(tmp_path / "b.sqlite", device_id="dev0"), "dev0").status == "pulled"
    assert len(pulls.calls) == 1


def test_a_pull_counts_devices_rows_and_live(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}, "devb": {"name": "mini", "ip": "100.64.0.3"}})
    a, b = peer_store(tmp_path), Store(tmp_path / "b.sqlite", device_id="dev0")

    def then(store):
        return {"deva": take(store, a), "devb": 0}

    live = {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.0}], "devb": [], "gone": [{"uid": "x", "harness": "y", "since": 1}]}
    pulls = Pulls(monkeypatch, then, live)
    got = pull_linked(lambda: b, "dev0")                                    # nothing answers a hello here: no serve
    assert got == Pulled("pulled", 2, 1, 2, {"deva": live["deva"]}, {"deva": 900})         # a device that was not pulled has no live
    assert pulls.calls[0][0] is b and pulls.calls[0][2] == KEY


# ── the view model and the panel ──

def test_peer_live_map_keys_sessions_as_they_are_stored():
    peers = {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.5}], "devb": []}
    assert peer_live_map(peers) == {"deva/claude:s1": {"harness": "claude", "since": 1.5, "device": "deva"}}
    assert peer_live_map({}) == {}


def test_view_model_names_the_device_of_a_peers_live_session(tmp_path):
    b = Store(tmp_path / "b.sqlite", device_id="dev0")
    take(b, peer_store(tmp_path))
    b.upsert_session("codex:mine", harness="codex", sid="mine", account="codex:x", project="/home/me/own", title="Mine",
                     first_prompt="my own prompt", updated=NOW - 5)
    b.commit()
    live = {"codex:mine": {"harness": "codex", "pid": 3},
            **peer_live_map({"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.0},
                                      {"uid": "codex:new", "harness": "codex", "since": 2.0}],
                             "gone": [{"uid": "claude:z", "harness": "claude", "since": 3.0}]})}
    vm = build_view_model(Query(b.reader()), UiState(), live, LiveTracker(), False)
    by = {s["uid"]: s for s in vm.live}
    assert set(by) == {"codex:mine", "deva/claude:s1", "deva/codex:new"}    # an unlinked device's is left out
    mine, known, new = by["codex:mine"], by["deva/claude:s1"], by["deva/codex:new"]
    assert not mine.get("device") and "device_name" not in mine and mine["first_prompt"] == "my own prompt"
    assert (known["device"], known["device_name"], known["title"], known["project"]) == ("deva", "win-desk", "Peer at work", "payments")
    assert known["tokens"] == 900 and all(known[k] is None for k in PRIVATE_FIELDS)
    assert (new["device"], new["device_name"], new["harness"], new["tokens"]) == ("deva", "win-desk", "codex", 0)
    assert all(new.get(k) is None for k in PRIVATE_FIELDS)                  # not in the index yet: harness and device


def test_live_panel_writes_the_device_before_the_harness():
    row = {"uid": "deva/claude:s1", "harness": "claude", "project": "payments", "title": "Peer at work", "tokens": 900,
           "updated": NOW - 30, "device": "deva", "device_name": "win-desk", "live": {"harness": "claude", "device": "deva"}}
    b = Buffer(46, 6)
    draw_live(b, 0, 0, 46, [row], now=NOW)
    assert text(b, 2) == "█ payments" + " " * 19 + "win-desk · claude"
    assert b.get(29, 2).fg == C["fg1"] and b.get(38, 2).fg == C["fg2"] and b.get(40, 2).fg == C["fg2"]
    assert text(b, 3).rstrip() == "  Peer at work"

    b = Buffer(46, 6)                                                       # this device's own: as before
    draw_live(b, 0, 0, 46, [{**row, "device": "", "device_name": "this one"}], now=NOW)
    assert text(b, 2) == "█ payments" + " " * 30 + "claude"

    b = Buffer(46, 6)                                                       # long names: each keeps a share
    long = {**row, "device_name": "a-device-with-a-long-name", "project": "a-project-with-a-very-long-name", "harness": "opencode"}
    draw_live(b, 0, 0, 46, [long], now=NOW)
    assert text(b, 2) == "█ a-project-with-a-ve… a-device-wi… · opencode"

    for w in range(1, 40):                                                  # any width draws, inside its column
        b = Buffer(60, 6)
        draw_live(b, 5, 0, w, [long], now=NOW)
        assert text(b, 2)[:5].strip() == "" and text(b, 2)[5 + w:].strip() == ""
    b = Buffer(24, 6)
    draw_live(b, 0, 0, 24, [long], now=NOW)
    assert "·" not in text(b, 2) and text(b, 2).rstrip().endswith("opencode")   # no room: the project and the harness


# ── the app ──

async def test_unlinked_app_never_pulls(tmp_path, monkeypatch, wire):
    asked = []
    monkeypatch.setattr(ts, "tailscale_ip", lambda *a, **k: asked.append("ip") or ME)
    pulls = Pulls(monkeypatch)
    app = new_app(tmp_path)
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        await pilot.press("p")
        await settle(app, pilot)
        assert app.toast == "not linked · run mntr link" and not app.pulling
        assert "not linked" in app.query_one(Canvas).text_dump()
    assert not pulls.calls and not asked and not wire and app._pull_store is None


async def test_with_its_own_serve_running_the_app_pulls_no_rows_and_still_shows_who_is_live(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    pulls = Pulls(monkeypatch)
    app = new_app(tmp_path)
    a = peer_store(tmp_path)
    take(Store(app.store.path, device_id=app.store.device_id), a)           # what mntr serve pulled into the index
    reqs: list = []
    there = [{"uid": "claude:s1", "harness": "claude", "since": 1.0}, {"uid": "codex:new", "harness": "codex", "since": 2.0}]
    tailnet(monkeypatch, served(lambda: app.store.device_id, lambda: there, reqs), peers=[TS_PEER])
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        canvas = app.query_one(Canvas)
        rows = canvas.text_dump().split("\n")
        assert not pulls.calls and app._pull_store is None                  # the rows are serve's to pull
        assert [urlsplit(r.full_url).path for r in reqs] == ["/v1/hello", "/v1/pull"]
        side = [r[136:178].rstrip() for r in rows]                          # r7: under their device's line
        assert "2 live" in rows[0] and any(r.startswith("win-desk · ") and r.endswith("2 running") for r in side)
        assert any(r.endswith(" claude") for r in side) and any(r.endswith(" codex") for r in side)
        assert "Peer at work" in canvas.text_dump()
        assert {f.uid for f in app.world.fish if f.live} == {"deva/claude:s1", "deva/codex:new"}   # and they are fish

        there = there[:1]                                                   # one ended there
        await pilot.press("p")
        await settle(app, pilot)
        assert app.toast == "mntr serve is already pulling" and not pulls.calls and app._pull_store is None
        assert [s["uid"] for s in app.vm.live] == ["deva/claude:s1"] and "1 live" in canvas.text_dump().split("\n")[0]
        assert {f.uid for f in app.world.fish if f.live} == {"deva/claude:s1"}
        assert KEY not in canvas.text_dump() and PEER not in canvas.text_dump()
    assert all(r.get_header("Authorization") == f"Bearer {KEY}" and KEY not in r.full_url for r in reqs)
    assert total(app.store) == 900                                          # nothing was written from here


async def test_the_app_pulls_at_the_start_every_interval_and_on_p(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    monkeypatch.setattr(appmod, "PULL_SECONDS", 0.05)
    pulls = Pulls(monkeypatch)
    app = new_app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)
        assert len(pulls.calls) >= 1 and app.toast == ""                    # at the start, and it says nothing
        for _ in range(100):
            if len(pulls.calls) >= 3:
                break
            await pilot.pause(0.05)
        assert len(pulls.calls) >= 3                                        # and again, by the timer
        store, _link, key, thread = pulls.calls[0]
        assert key == KEY and thread is not threading.main_thread()         # never on the UI thread
        assert store is app._pull_store and store is not app.store and store is not app._writer
        assert store.path == app.store.path and store.device_id == app.store.device_id
        assert all(c[0] is store for c in pulls.calls)                      # one connection of its own, kept


async def test_p_pulls_now_and_says_what_came(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    a = peer_store(tmp_path)
    pulls = Pulls(monkeypatch, lambda store: {"deva": take(store, a)})
    app = new_app(tmp_path)
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        n = len(pulls.calls)
        assert n == 1 and total(app.store) == 900
        canvas = app.query_one(Canvas)
        assert "no usage yet" not in canvas.text_dump() and "win-desk" in canvas.text_dump()   # the data was read again
        a.add_usage("claude:s1", "claude", "claude:x", "claude-opus-5-5", time.time(), input=100)
        a.recompute_sessions(["claude:s1"])
        a.commit()
        pulls.hold = threading.Event()                                      # a pull that takes its time
        await pilot.press("p")
        await pilot.pause()
        assert app.pulling and app.toast == "pulling…" and "pulling…" in canvas.text_dump()
        await pilot.press("p", "p")                                         # asked again meanwhile: still one pull
        await pilot.pause()
        assert len(pulls.calls) == n + 1 and app.is_running                 # and the UI went on
        pulls.hold.set()
        await settle(app, pilot)
        assert app.toast == "pulled 1 device" and not app.pulling and len(pulls.calls) == n + 1
        assert total(app.store) == 1000 and app.vm.alltime["tokens"] == 1000


async def test_peers_live_sessions_are_in_the_panel_and_in_the_water(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    a = peer_store(tmp_path)
    live = {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.0},
                     {"uid": "codex:new", "harness": "codex", "since": 2.0}]}
    pulls = Pulls(monkeypatch, lambda store: {"deva": take(store, a)}, live)
    app = new_app(tmp_path)
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        canvas = app.query_one(Canvas)
        rows = canvas.text_dump().split("\n")
        side = [r[136:178].rstrip() for r in rows]                          # r7: under their device's line, which says
        assert "2 live" in rows[0] and any(r.startswith("win-desk · pulled ") for r in side)   # what the pull brought
        assert any("payments" in r and r.endswith(" claude") for r in side)
        assert any(r.endswith(" codex") for r in side) and "Peer at work" in canvas.text_dump()
        assert {s["uid"]: s["device_name"] for s in app.vm.live} == {"deva/claude:s1": "win-desk", "deva/codex:new": "win-desk"}
        assert all(s[k] is None for s in app.vm.live if s["uid"] == "deva/claude:s1" for k in PRIVATE_FIELDS)
        assert "a prompt that stays there" not in canvas.text_dump() and "/home/someone" not in canvas.text_dump()
        assert {f.uid for f in app.world.fish if f.live} == {"deva/claude:s1", "deva/codex:new"}   # each one a fish
        await pilot.press("3")
        assert "linked · 2 running" in canvas.text_dump()                   # the devices tab knows where they run

        a.add_usage("claude:s1", "claude", "claude:x", "claude-opus-5-5", time.time(), input=50_000)
        a.recompute_sessions(["claude:s1"])
        a.commit()
        await pilot.press("p")                                              # new tokens there: a batch for its fish
        await settle(app, pilot)
        assert app.tracker.per_min > 0
        assert next(f.tokens for f in app.world.fish if f.uid == "deva/claude:s1") == 50_900

        pulls.live = {"deva": []}                                           # they ended there
        await pilot.press("1", "p")
        await settle(app, pilot)
        assert app.vm.live == [] and "0 live" in canvas.text_dump().split("\n")[0]
        assert not [f for f in app.world.fish if f.live]                    # the fish swim out


async def test_a_pull_that_fails_leaves_the_app_running(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    a = peer_store(tmp_path)
    live = {"deva": [{"uid": "claude:s1", "harness": "claude", "since": 1.0}]}
    pulls = Pulls(monkeypatch, lambda store: {"deva": take(store, a)}, live)
    app = new_app(tmp_path)
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        assert len(app.vm.live) == 1

        def boom(store):
            raise RuntimeError(f"GET http://{PEER}:47100/v1/pull with Bearer {KEY} failed")

        pulls.then = boom
        await pilot.press("p")
        await settle(app, pilot)
        canvas = app.query_one(Canvas)
        assert app.is_running and not app.pulling and app.toast == "pull failed"
        assert KEY not in canvas.text_dump() and PEER not in canvas.text_dump()
        assert app.vm.live == [] and total(app.store) == 900                # who is live there is not known; the rows stay
        await pilot.press("2", "1")                                         # and the keys still work
        assert app.st.tab == 0

        pulls.then = lambda store: {"deva": take(store, a)}
        await pilot.press("p")
        await settle(app, pilot)
        assert app.toast == "pulled 1 device" and len(app.vm.live) == 1     # the next pull is a pull again
    assert app.return_code in (0, None)


async def test_the_demo_pulls_nothing(tmp_path, monkeypatch):
    link({"deva": {"name": "win-desk", "ip": PEER}})
    pulls = Pulls(monkeypatch)
    tailnet(monkeypatch)
    app = demo_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)
        await pilot.press("p")
        await settle(app, pilot)
        assert app.toast == "the demo has nothing to pull" and not app.pulling
    assert not pulls.calls


async def test_a_pull_from_a_device_end_to_end(tmp_path, monkeypatch):
    """The real ``pull_all`` against a made-up device: hello, pages and live come through a fake opener."""
    a = peer_store(tmp_path)
    reqs = []

    def opener(req, timeout=None):
        reqs.append(req)
        u = urlsplit(req.full_url)
        if u.hostname == ME:                                                # this device runs no mntr serve
            raise ConnectionRefusedError
        assert (u.hostname, u.port) == (PEER, 47100)
        if u.path == "/v1/hello":
            return Resp(200, json.dumps({"device_id": "deva", "name": "win-desk", "os": "windows"}).encode())
        assert u.path == "/v1/pull"
        page = a.export_since(int(parse_qs(u.query)["since"][0]), 5000)
        page["live"] = [{"uid": "claude:s1", "harness": "claude", "since": NOW - 600, "path": "/home/someone/secret"}]
        return Resp(200, json.dumps(page).encode())

    link()
    tailnet(monkeypatch, opener, peers=[{"name": "win-desk", "dns": "win-desk.ts.net", "ip": PEER, "os": "windows",
                                         "online": True, "user": 7, "sharee": False}])
    app = new_app(tmp_path)
    async with app.run_test(size=(180, 52)) as pilot:
        await settle(app, pilot)
        await pilot.press("p")
        await settle(app, pilot)
        text_ = app.query_one(Canvas).text_dump()
        assert app.toast == "pulled 1 device" and total(app.store) == 900
        assert "1 live" in text_.split("\n")[0] and "win-desk · " in text_ and "Peer at work" in text_
        assert [s["uid"] for s in app.vm.live] == ["deva/claude:s1"] and "secret" not in text_
        assert {f.uid for f in app.world.fish if f.live} == {"deva/claude:s1"}
    assert reqs and all(r.get_header("Authorization") == f"Bearer {KEY}" and KEY not in r.full_url for r in reqs)
    assert LinkConfig.load().peers["deva"]["name"] == "win-desk"
