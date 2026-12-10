"""Read-only pull server. Serves this device's own rows to peers on the tailnet.

Every request needs ``Authorization: Bearer <key>``. The key is never logged.
"""

from __future__ import annotations

import gzip
import hmac
import json
import platform
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from .. import __version__
from ..store import Store

MAX_LIMIT = 20000
DEFAULT_LIMIT = 5000


def live_payload(live_map: dict[str, dict]) -> list[dict]:
    """Only uid, harness and start time; never a path, name or pid."""
    return [{"uid": uid, "harness": i.get("harness"), "since": i.get("since")} for uid, i in live_map.items()]


def make_server(store_path: Path, key: str, host: str, port: int,
                live: Callable[[], list[dict]] = lambda: []) -> ThreadingHTTPServer:
    if not key:
        raise ValueError("a key is required")
    store = Store(store_path)       # export_since opens its own read connection per request
    key_b = key.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "mntr"
        sys_version = ""

        def log_message(self, format, *args):  # noqa: A002 - never log headers
            pass

        def log_request(self, code="-", size="-"):
            sys.stderr.write(f"{self.command} {urlsplit(self.path).path} {code}\n")

        def _send(self, status: int, body: bytes = b"", ctype: str = "application/json") -> None:
            gz = bool(body) and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            if gz:
                body = gzip.compress(body, 5)
            self.send_response(status)
            if body:
                self.send_header("Content-Type", ctype)
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authed(self) -> bool:
            h = self.headers.get("Authorization") or ""
            if not h.startswith("Bearer "):
                return False
            return hmac.compare_digest(h[7:].encode("utf-8"), key_b)

        def _json(self, obj) -> None:
            self._send(200, json.dumps(obj, separators=(",", ":")).encode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            if not self._authed():
                return self._send(401)
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/v1/hello":
                    return self._json({"device_id": store.device_id, "name": platform.node(),
                                       "os": platform.system().lower(), "version": __version__})
                if u.path == "/v1/pull":
                    since = int(q.get("since", ["0"])[0])
                    limit = min(MAX_LIMIT, max(1, int(q.get("limit", [str(DEFAULT_LIMIT)])[0])))
                    out = store.export_since(since, limit)
                    out["live"] = list(live())
                    return self._json(out)
            except ValueError:
                return self._send(400)
            except Exception:  # noqa: BLE001 - nothing about a failure leaves the box
                return self._send(500)
            self._send(404)

        def _not_allowed(self) -> None:
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _not_allowed  # noqa: N815

    class Server(ThreadingHTTPServer):
        daemon_threads = True

    return Server((host, port), Handler)
