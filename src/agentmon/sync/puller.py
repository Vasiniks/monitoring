"""Pull linked devices' rows, like a ``git pull``.

Peer data is untrusted. The key is sent only to Tailscale addresses, only in the
``Authorization`` header, and never appears in a URL, a log line or an exception message.
Every response is size-capped and shape-checked; each page is applied in one transaction.
"""

from __future__ import annotations

import gzip
import http.client
import io
import ipaddress
import json
import math
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit
from typing import Callable

from .. import config
from ..store import Store, _load_device_id, valid_device_id
from . import tailscale as _ts
from .tailscale import tailscale_peers  # noqa: F401 - re-exported

PAGE_LIMIT = 5000
PULL_TIMEOUT = 10.0
HELLO_TIMEOUT = 1.5
LIVE_TIMEOUT = 3.0           # one peer's live sessions alone
PEER_BUDGET = 60.0           # overall seconds for one pull_peer
CHUNK = 64 * 1024
MAX_RAW = 32 * 1024 * 1024     # bytes on the wire
MAX_BODY = 64 * 1024 * 1024    # bytes after gunzip
MAX_PAGES = 1000
REDISCOVER_SECONDS = 600
_LIVE_MAX = 500
_NO_ROWS = 2**62             # a `since` past every rev: that page has the live list and no rows

_TAILNET_V4 = ipaddress.ip_network("100.64.0.0/10")
_TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
_UNSAFE = re.compile(r"[^\x20-\x7e]")


def is_tailnet(ip) -> bool:
    """True for 100.64.0.0/10 and fd7a:115c:a1e0::/48 only."""
    try:
        if not isinstance(ip, str) or "%" in ip:      # no scope ids
            return False
        a = ipaddress.ip_address(ip)
        if str(a) != ip:                              # canonical form only
            return False
    except (ValueError, TypeError):
        return False
    return a in (_TAILNET_V4 if a.version == 4 else _TAILNET_V6)


def _ts_peers():
    return tailscale_peers()    # looked up at call time, so a test can stub it


class _Response:
    """Wraps an http.client response so closing it also stops the deadline timer."""

    def __init__(self, resp, conn, timer):
        self._resp, self._conn, self._timer = resp, conn, timer
        self.status, self.headers = resp.status, resp.msg

    def read(self, n=-1):
        return self._resp.read(n)

    def read1(self, n=-1):
        return self._resp.read1(n)

    def close(self):
        self._timer.cancel()
        try:
            self._conn.close()
        except Exception:  # noqa: BLE001
            pass


def _open(req, timeout=None):
    """GET ``req`` with ONE monotonic deadline over connect, status line, headers and body.

    The socket timeout alone resets on every received byte, so a peer dripping its status line
    or headers could hold a request open for minutes. A timer therefore shuts the socket down at
    the deadline, which unblocks whatever read is in progress. Direct ``http.client``: no proxy
    (environment proxies are never consulted) and no redirect following (3xx is just a non-200)."""
    u = urlsplit(req.full_url)
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    lock = threading.Lock()
    expired = []

    def abort():
        with lock:
            expired.append(1)
            sock = conn.sock
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass

    timer = threading.Timer(timeout, abort)
    timer.daemon = True
    timer.start()
    try:
        conn.connect()                       # bounded by `timeout` on its own
        with lock:
            if expired:
                raise TimeoutError("deadline")
        conn.request("GET", path, headers=dict(req.header_items()))
        resp = conn.getresponse()
        return _Response(resp, conn, timer)
    except BaseException:
        timer.cancel()
        conn.close()
        raise


class PullError(Exception):
    """Carries a short, key-free reason."""


def _label(v, n=64) -> str:
    return _UNSAFE.sub("", str(v or ""))[:n].strip()


def _url(ip: str, port: int, path: str) -> str:
    host = f"[{ip}]" if ":" in ip else ip
    return f"http://{host}:{int(port)}{path}"


def _get_json(url: str, key: str, timeout: float, opener) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "Accept-Encoding": "gzip",
                                               "Accept": "application/json"})
    deadline = time.monotonic() + timeout     # the socket timeout is per operation; this is overall
    r = opener(req, timeout=timeout)
    try:
        status = getattr(r, "status", 200)
        if status != 200:
            raise PullError(f"http {status}")
        read = getattr(r, "read1", None) or r.read
        parts, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise PullError("too slow")
            chunk = read(CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RAW:
                raise PullError("response too large")
            parts.append(chunk)
        raw = b"".join(parts)
        enc = str(getattr(r, "headers", {}).get("Content-Encoding") or "").lower()
        if enc == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as g:
                raw = g.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise PullError("response too large")
        data = json.loads(raw.decode("utf-8"))
    finally:
        close = getattr(r, "close", None)
        if close:
            close()
    if not isinstance(data, dict):
        raise PullError("bad payload")
    return data


def _is_nonneg_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2**63


def _check_page(page: dict, peer_id: str) -> None:
    if page.get("device_id") != peer_id:
        raise PullError("device id mismatch")
    if not _is_nonneg_int(page.get("rev")):
        raise PullError("bad rev")
    if not isinstance(page.get("more"), bool):
        raise PullError("bad more")
    ep = page.get("epoch")
    if not (isinstance(ep, str) and 0 < len(ep) <= 64):
        raise PullError("bad epoch")
    for k in ("sessions", "usage", "accounts"):
        rows = page.get(k)
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise PullError("bad rows")


def _clean_live(v) -> list[dict]:
    out = []
    if isinstance(v, list):
        for r in v[:_LIVE_MAX]:
            if not isinstance(r, dict):
                continue
            uid, h, since = r.get("uid"), r.get("harness"), r.get("since")
            if isinstance(uid, str) and isinstance(h, str) and (since is None or (
                    isinstance(since, (int, float)) and not isinstance(since, bool) and math.isfinite(since))):
                uid, h = _UNSAFE.sub("", uid)[:200], _UNSAFE.sub("", h)[:32]
                if uid and h:
                    out.append({"uid": uid, "harness": h, "since": since})
    return out


_live: dict[str, list[dict]] = {}
_live_lock = threading.Lock()


def peer_live() -> dict[str, list[dict]]:
    """Peers' live sessions from their latest successful pull: ``{device_id: [{uid, harness, since}]}``."""
    with _live_lock:
        return {k: list(v) for k, v in _live.items()}


def _set_live(pid: str, rows: list[dict]) -> None:
    with _live_lock:
        _live[pid] = rows


def _set_device(store: Store, pid: str, **fields) -> None:
    cols = [c for c in ("name", "os", "last_seen", "state") if c in fields]
    with store._lock:
        store.commit()
        store.conn.execute(
            f"INSERT INTO devices(id,{','.join(cols)}) VALUES(?{',?' * len(cols)}) "
            f"ON CONFLICT(id) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in cols)}",
            [pid] + [fields[c] for c in cols])
        store.conn.commit()


def _stored(store: Store, pid: str):
    r = store.conn.execute("SELECT cursor, epoch FROM devices WHERE id=?", (pid,)).fetchone()
    return (int(r[0] or 0), r[1] or None) if r else (0, None)


def pull_peer(store: Store, peer: dict, key: str, opener=None, *, allow: Callable[[str], bool] = is_tailnet,
              port: int | None = None) -> int:
    """Pull every new page from ``peer`` and apply it; return the rows applied. Never raises
    for a peer fault: the peer is marked ``unreachable`` (or ``asleep``) and 0 is returned."""
    opener = opener or _open
    pid = peer.get("id") if isinstance(peer, dict) else None
    if not valid_device_id(pid) or pid == store.device_id:
        return 0
    ip = peer.get("ip")
    meta = {"name": _label(peer.get("name")), "os": _label(peer.get("os"), 32)}
    _set_device(store, pid, **meta)
    if peer.get("online") is False:
        _set_device(store, pid, state="asleep")
        _set_live(pid, [])
        return 0
    if not (isinstance(ip, str) and allow(ip)):    # the key never leaves for a non-tailnet address
        _set_device(store, pid, state="unreachable")
        _set_live(pid, [])
        return 0
    base_port = peer.get("port") or port or config.load().sync_port
    t_end = time.monotonic() + PEER_BUDGET
    cursor, epoch = _stored(store, pid)
    applied, reset, live = 0, False, None
    try:
        for _ in range(MAX_PAGES):
            left = t_end - time.monotonic()
            if left <= 0:
                raise PullError("peer budget spent")
            page = _get_json(_url(ip, base_port, f"/v1/pull?since={cursor}&limit={PAGE_LIMIT}"), key,
                             min(PULL_TIMEOUT, left), opener)
            _check_page(page, pid)
            if epoch is not None and page["epoch"] != epoch:
                if reset:
                    raise PullError("epoch keeps changing")
                # The peer rebuilt its index: its revs restarted, so our cursor and the rows
                # from the old epoch no longer match anything. Forget them and start over.
                store.forget_device(pid)
                _set_device(store, pid, **meta)
                cursor, epoch, reset = 0, None, True
                continue
            if page["more"] and page["rev"] <= cursor:
                raise PullError("no progress")
            try:
                applied += store.apply_peer(pid, page, cursor=page["rev"], epoch=page["epoch"])
            except ValueError as e:
                raise PullError("rejected") from e
            cursor, epoch = page["rev"], page["epoch"]
            live = page.get("live")
            if not page["more"]:
                break
        else:
            raise PullError("too many pages")
    except Exception:   # noqa: BLE001 - a peer's fault never reaches the caller; no detail is kept
        _set_device(store, pid, state="unreachable")
        _set_live(pid, [])
        return applied
    _set_device(store, pid, state="synced", last_seen=time.time())
    _set_live(pid, _clean_live(live))
    return applied


def _hello(peer: dict, key: str, opener, allow, port: int) -> dict | None:
    ip = peer.get("ip")
    if not (isinstance(ip, str) and allow(ip)):
        return None
    try:
        h = _get_json(_url(ip, port, "/v1/hello"), key, HELLO_TIMEOUT, opener)
    except Exception:   # noqa: BLE001
        return None
    did = h.get("device_id")
    if not valid_device_id(did):
        return None
    return {"id": did, "name": _label(h.get("name")) or _label(peer.get("name")),
            "os": _label(h.get("os") or peer.get("os"), 32), "ip": ip, "dns": _label(peer.get("dns"), 128)}


def discover(link, key: str, peers=None, opener=None, *, store: Store | None = None,
             allow: Callable[[str], bool] = is_tailnet, port: int | None = None, self_user=None) -> list[dict]:
    """Say hello to every online peer of this Tailscale user (never a node shared in from another
    user); those that answer join ``link.peers`` (and the devices table). Without a known
    ``Self.UserID`` nobody is contacted."""
    opener = opener or _open
    peers = peers or _ts_peers
    port = port or config.load().sync_port
    me_user = (self_user or _ts.tailscale_self_user)()
    me = store.device_id if store is not None else _load_device_id()
    cands = [p for p in peers() if p.get("online") and me_user is not None
             and p.get("user") == me_user and not p.get("sharee")]
    # Each hello is bounded by its own deadline; as_completed adds an outer bound so that one
    # stuck peer can never hold up the others (or the caller).
    ex = ThreadPoolExecutor(8)
    futs = [ex.submit(_hello, p, key, opener, allow, port) for p in cands]
    got = []
    try:
        for fu in as_completed(futs, timeout=HELLO_TIMEOUT + 2):
            try:
                got.append(fu.result())
            except Exception:  # noqa: BLE001
                pass
    except TimeoutError:
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    found = [f for f in got if f and f["id"] != me and f["id"] not in link.ignored]
    for f in found:
        link.peers[f["id"]] = {k: f[k] for k in ("name", "os", "ip", "dns")}
        if store is not None:
            _set_device(store, f["id"], name=f["name"], os=f["os"])
    if store is not None:
        store.set_meta("discovered", time.time())
        store.commit()
    return found


def local_serve_running(key: str, device_id: str | None = None, opener=None, *,
                        allow: Callable[[str], bool] = is_tailnet, port: int | None = None) -> bool:
    """True when this device's own ``mntr serve`` answers a hello on its Tailscale address.

    ``mntr serve`` listens there on ``sync_port`` and pulls into this device's index, so another
    process need not. The hello follows the rules of every hello: the key in the header, to a
    Tailscale address only, within ``HELLO_TIMEOUT``, and nothing is raised. An answer under
    another device id is the server of another index, not this one's."""
    me = device_id or _load_device_id()
    ip = _ts.tailscale_ip()
    if not ip:
        return False
    h = _hello({"ip": ip}, key, opener or _open, allow, port or config.load().sync_port)
    return bool(h) and h["id"] == me


def _owned(ts, me_user) -> bool:
    """R57: ``ts``, what Tailscale says NOW about an address, is a node of this user and not one
    shared in. Unknown (no such node, or no ``Self.UserID``) is no."""
    return me_user is not None and ts is not None and ts.get("user") == me_user and not ts.get("sharee")


def _live_of(peer: dict, key: str, opener, allow, port: int) -> list[dict]:
    """One peer's live sessions, cleaned (R58); ``[]`` for any fault. No row is read or stored."""
    ip = peer.get("ip")
    if not (isinstance(ip, str) and allow(ip)):    # the key never leaves for a non-tailnet address
        return []
    try:
        page = _get_json(_url(ip, peer.get("port") or port, f"/v1/pull?since={_NO_ROWS}&limit=1"), key,
                         LIVE_TIMEOUT, opener)
        _check_page(page, peer["id"])
    except Exception:   # noqa: BLE001 - a peer's fault never reaches the caller; no detail is kept
        return []
    return _clean_live(page.get("live"))


def fetch_peer_live(link, key: str, peers=None, opener=None, *, allow: Callable[[str], bool] = is_tailnet,
                    port: int | None = None, self_user=None, device_id: str | None = None) -> dict[str, list[dict]]:
    """The live part of a pull alone: ``{device_id: [{uid, harness, since}]}`` for every linked device.

    For a process that leaves the rows to ``mntr serve`` and still shows who is at work. It
    writes nothing to the index and discovers nobody. The key goes where ``pull_all`` would send
    it and nowhere else: to a linked, not ignored device that Tailscale NOW says is online, of
    this user and not shared in (R57), at a Tailscale address, with one deadline per request.
    Every other device, and one that does not answer as itself, has ``[]``. ``peer_live()``
    gives the same lists afterwards."""
    opener = opener or _open
    peers = peers or _ts_peers
    port = port or config.load().sync_port
    me_user = (self_user or _ts.tailscale_self_user)()
    me = device_id or _load_device_id()
    by_ip = {p["ip"]: p for p in peers()}
    out: dict[str, list[dict]] = {}
    ask = []
    for pid, info in list(link.peers.items()):
        if pid in link.ignored or not valid_device_id(pid) or pid == me:
            continue
        peer = dict(info if isinstance(info, dict) else {}, id=pid)
        ip = peer.get("ip")
        ts = by_ip.get(ip) if isinstance(ip, str) else None
        out[pid] = []
        if _owned(ts, me_user) and ts.get("online"):
            ask.append(peer)
    if ask:
        # As in discover: each request has its own deadline, and as_completed bounds them all.
        ex = ThreadPoolExecutor(8)
        futs = {ex.submit(_live_of, p, key, opener, allow, port): p["id"] for p in ask}
        try:
            for fu in as_completed(futs, timeout=LIVE_TIMEOUT + 2):
                try:
                    out[futs[fu]] = fu.result()
                except Exception:  # noqa: BLE001
                    pass
        except TimeoutError:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
    for pid, rows in out.items():
        _set_live(pid, rows)
    return out


def _save_if_still_linked(link, key: str) -> None:
    """Merge discovered peers into link.json only while it still holds this key: a concurrent
    `mntr unlink` (or a new key) must not be undone by a puller that started earlier."""
    from . import LinkConfig
    cur = LinkConfig.load()
    if cur.key != key:
        return
    for pid, info in link.peers.items():
        if pid not in cur.ignored:
            cur.peers[pid] = info
    cur.save()


def pull_all(store: Store, link, key: str, peers=None, opener=None, *,
             allow: Callable[[str], bool] = is_tailnet, port: int | None = None, self_user=None) -> dict[str, int]:
    """Discover when the peer list is older than 10 minutes, then pull every known peer."""
    peers = peers or _ts_peers
    me_user = (self_user or _ts.tailscale_self_user)()
    last = float(store.get_meta("discovered", "0") or 0)
    if not link.peers or time.time() - last > REDISCOVER_SECONDS:
        discover(link, key, peers, opener, store=store, allow=allow, port=port, self_user=lambda: me_user)
        _save_if_still_linked(link, key)
    by_ip = {p["ip"]: p for p in peers()}
    out = {}
    for pid, info in list(link.peers.items()):
        if pid in link.ignored:
            continue
        peer = dict(info if isinstance(info, dict) else {}, id=pid)
        # R57: the key goes only to a node that Tailscale NOW says is online, belongs to this
        # user and is not shared in. link.json can be stale or hand-edited, so it is not trusted.
        # If Tailscale cannot be queried (no peers or no Self.UserID) nobody is pulled.
        ts = by_ip.get(peer.get("ip"))
        if not _owned(ts, me_user):
            if valid_device_id(pid) and pid != store.device_id:
                _set_device(store, pid, state="unreachable")
                _set_live(pid, [])
            out[pid] = 0
            continue
        peer["online"] = bool(ts.get("online"))
        out[pid] = pull_peer(store, peer, key, opener, allow=allow, port=port)
    return out


def pull_loop(stop, store_path, device_id: str, interval: float = 30) -> None:
    """The ``mntr serve`` worker: pull every ``interval`` seconds until ``stop`` is set.

    link.json is re-read each loop, so `mntr unlink` stops pulling and a new key from
    `mntr link <key>` takes effect; nothing is saved while unlinked. It uses its own Store
    (connection) so the scanner's half-done writes are never committed or rolled back here."""
    import sys

    from . import LinkConfig, link_path
    pstore = Store(store_path, device_id=device_id)
    try:
        while not stop.is_set():
            try:
                link = LinkConfig.load()
                if link.key and link_path().exists():
                    pull_all(pstore, link, link.key)
            except Exception as e:  # noqa: BLE001 - never log detail; it could hold peer data
                print(f"mntr serve: pull failed: {type(e).__name__}", file=sys.stderr)
            stop.wait(interval)
    finally:
        try:
            pstore.conn.close()
        except Exception:  # noqa: BLE001
            pass
