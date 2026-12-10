"""Read-only pull server. Serves this device's own rows to peers on the tailnet.

Every request needs ``Authorization: Bearer <key>``, whatever the method. The key is never logged.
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
from ..store import Store, _load_device_id

MAX_LIMIT = 20000
DEFAULT_LIMIT = 5000
CONNECTION_TIMEOUT = 15
_LOG_PATH_MAX = 200
# Control characters (and DEL / C1) are shown escaped, so a request line cannot drive the terminal.
_CONTROL = {c: f"\\x{c:02x}" for c in [*range(0x20), *range(0x7F, 0xA0)]}


def live_payload(live_map: dict[str, dict]) -> list[dict]:
    """Only uid, harness and start time; never a path, name or pid."""
    return [{"uid": uid, "harness": i.get("harness"), "since": i.get("since")} for uid, i in dict(live_map).items()]


def _log(line: str) -> None:
    """Write to stderr if there is one (pythonw.exe has none); never raise."""
    err = sys.stderr
    if err is None:
        return
    try:
        err.write(line)
    except Exception:  # noqa: BLE001
        pass


def _quiet_ok(code) -> bool:
    """A service (stderr not a terminal) skips 2xx lines so its log does not grow by every pull."""
    err = sys.stderr
    try:
        tty = bool(err is not None and err.isatty())
    except Exception:  # noqa: BLE001
        tty = False
    return not tty and str(code).startswith("2")


def _printable(text: str, limit: int = _LOG_PATH_MAX) -> str:
    return str(text).translate(_CONTROL)[:limit]


class _ReadOnlyStore(Store):
    """Just enough of a Store to export: it never opens a writing connection or migrates."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._device_id = _load_device_id()


def make_server(store_path: Path, key: str, host: str, port: int,
                live: Callable[[], list[dict]] = lambda: [], *,
                store: Store | None = None, name: str | None = None) -> ThreadingHTTPServer:
    """Build (not start) the server. Pass the running ``store`` when there is one; otherwise
    a read-only view of ``store_path`` is used, which never runs a migration."""
    if not key:
        raise ValueError("a key is required")
    store = store or _ReadOnlyStore(store_path)   # export_since opens its own read connection per request
    key_b = key.encode("utf-8")
    device_name = name or platform.node().split(".")[0]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "mntr"
        sys_version = ""
        timeout = CONNECTION_TIMEOUT

        def log_message(self, format, *args):  # noqa: A002 - never log headers
            pass

        def log_request(self, code="-", size="-"):
            path = (getattr(self, "path", "") or "").split("?", 1)[0]
            cmd = getattr(self, "command", "") or "-"
            if _quiet_ok(code):
                return
            _log(f"{_printable(cmd, 16)} {_printable(path)} {code}\n")

        def send_error(self, code, message=None, explain=None):  # empty body for every error
            self.close_connection = True
            self.send_response(code, message)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

        def _send(self, status: int, body: bytes = b"", ctype: str = "application/json") -> None:
            gz = bool(body) and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            if gz:
                body = gzip.compress(body, 5)
            if status != 200:
                self.close_connection = True
            self.send_response(status)      # logs "METHOD path status" through log_request
            if body:
                self.send_header("Content-Type", ctype)
            if gz:
                self.send_header("Content-Encoding", "gzip")
            if status == 405:
                self.send_header("Allow", "GET")
            if status != 200:
                self.send_header("Connection", "close")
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

        def _dispatch(self) -> None:
            """Auth first, for every method; only then is the method or the path judged."""
            if not self._authed():
                return self._send(401)
            if self.command != "GET":
                return self._send(405)
            try:
                u = urlsplit(self.path)
                q = parse_qs(u.query)
                if u.path == "/v1/hello":
                    return self._json({"device_id": store.device_id, "name": device_name,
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

        # Any method, including ones http.server has never heard of, is judged by _dispatch.
        def __getattr__(self, attr):
            if attr.startswith("do_"):
                return self._dispatch
            raise AttributeError(attr)

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            exc = sys.exc_info()[1]
            _log(f"connection error: {type(exc).__name__}\n")

    return Server((host, port), Handler)
