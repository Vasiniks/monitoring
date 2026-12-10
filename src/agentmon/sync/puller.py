"""Pull linked devices' rows, like a ``git pull``.

Peer data is untrusted. The key is sent only to Tailscale addresses, only in the
``Authorization`` header, and never appears in a URL, a log line or an exception message.
Every response is size-capped and shape-checked; each page is applied in one transaction.
"""

from __future__ import annotations

import gzip
import io
import ipaddress
import json
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from ..store import Store, _load_device_id, valid_device_id
from .tailscale import tailscale_peers

DEFAULT_PORT = 47100
PAGE_LIMIT = 5000
PULL_TIMEOUT = 10.0
HELLO_TIMEOUT = 1.5
MAX_RAW = 32 * 1024 * 1024     # bytes on the wire
MAX_BODY = 64 * 1024 * 1024    # bytes after gunzip
MAX_PAGES = 1000
REDISCOVER_SECONDS = 600
_LIVE_MAX = 500

_TAILNET_V4 = ipaddress.ip_network("100.64.0.0/10")
_TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
_UNSAFE = re.compile(r"[^\x20-\x7e]")


def is_tailnet(ip) -> bool:
    """True for 100.64.0.0/10 and fd7a:115c:a1e0::/48 only."""
    try:
        a = ipaddress.ip_address(ip)
    except (ValueError, TypeError):
        return False
    return a in (_TAILNET_V4 if a.version == 4 else _TAILNET_V6)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # a redirect would carry the key to another host
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _open(req, timeout=None):
    return _OPENER.open(req, timeout=timeout)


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
    r = opener(req, timeout=timeout)
    try:
        status = getattr(r, "status", 200)
        if status != 200:
            raise PullError(f"http {status}")
        raw = r.read(MAX_RAW + 1)
        if len(raw) > MAX_RAW:
            raise PullError("response too large")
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
                    isinstance(since, (int, float)) and not isinstance(since, bool) and since == since)):
                out.append({"uid": uid[:200], "harness": h[:32], "since": since})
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
    cols = [c for c in ("name", "os", "ip", "last_seen", "state") if c in fields]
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
    meta = {"name": _label(peer.get("name")), "os": _label(peer.get("os"), 32), "ip": str(ip or "")[:64]}
    _set_device(store, pid, **meta)
    if peer.get("online") is False:
        _set_device(store, pid, state="asleep")
        _set_live(pid, [])
        return 0
    if not (isinstance(ip, str) and allow(ip)):    # the key never leaves for a non-tailnet address
        _set_device(store, pid, state="unreachable")
        _set_live(pid, [])
        return 0
    base_port = peer.get("port") or port or DEFAULT_PORT
    cursor, epoch = _stored(store, pid)
    applied, reset, live = 0, False, None
    try:
        for _ in range(MAX_PAGES):
            page = _get_json(_url(ip, base_port, f"/v1/pull?since={cursor}&limit={PAGE_LIMIT}"), key, PULL_TIMEOUT, opener)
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


def discover(link, key: str, peers=tailscale_peers, opener=None, *, store: Store | None = None,
             allow: Callable[[str], bool] = is_tailnet, port: int = DEFAULT_PORT) -> list[dict]:
    """Say hello to every online peer; those that answer join ``link.peers`` (and the devices table)."""
    opener = opener or _open
    me = store.device_id if store is not None else _load_device_id()
    cands = [p for p in peers() if p.get("online")]
    with ThreadPoolExecutor(8) as ex:
        found = [f for f in ex.map(lambda p: _hello(p, key, opener, allow, port), cands) if f and f["id"] != me]
    for f in found:
        link.peers[f["id"]] = {k: f[k] for k in ("name", "os", "ip", "dns")}
        if store is not None:
            _set_device(store, f["id"], name=f["name"], os=f["os"], ip=f["ip"])
    if store is not None:
        store.set_meta("discovered", time.time())
        store.commit()
    return found


def pull_all(store: Store, link, key: str, peers=tailscale_peers, opener=None, *,
             allow: Callable[[str], bool] = is_tailnet, port: int = DEFAULT_PORT) -> dict[str, int]:
    """Discover when the peer list is older than 10 minutes, then pull every known peer."""
    last = float(store.get_meta("discovered", "0") or 0)
    if not link.peers or time.time() - last > REDISCOVER_SECONDS:
        discover(link, key, peers, opener, store=store, allow=allow, port=port)
        link.save()
    online = {p["ip"]: p["online"] for p in peers()}
    out = {}
    for pid, info in list(link.peers.items()):
        peer = dict(info if isinstance(info, dict) else {}, id=pid)
        if peer.get("ip") in online:
            peer["online"] = online[peer["ip"]]
        out[pid] = pull_peer(store, peer, key, opener, allow=allow, port=port)
    return out
