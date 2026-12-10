import gzip
import json
import threading
import urllib.error
import urllib.request

import pytest

from agentmon.store import Store
from agentmon.sync.server import make_server

KEY = "k-test-key"


class Resp:
    def __init__(self, status, body, headers):
        self.status, self.body, self.headers = status, body, headers

    def json(self):
        return json.loads(self.body)


def get(srv, path, key=KEY, method="GET", headers=None):
    h = dict(headers or {})
    if key is not None:
        h["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return Resp(r.status, r.read(), r.headers)
    except urllib.error.HTTPError as e:
        return Resp(e.code, e.read(), e.headers)


def start(path, live=lambda: []):
    srv = make_server(path, KEY, "127.0.0.1", 0, live)
    srv.store_path = path
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture
def served(tmp_path):
    Store(tmp_path / "a.sqlite", device_id="deva")
    srv = start(tmp_path / "a.sqlite")
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def served_with_rows(tmp_path):
    s = Store(tmp_path / "a.sqlite", device_id="deva")
    for i in range(6):
        uid = f"claude:s{i}"
        s.upsert_session(uid, harness="claude", sid=f"s{i}", account="claude:x", project="/home/u/proj",
                         title="t", first_prompt="secret prompt", path="/secret/path", resume="resume cmd")
        s.add_usage(uid, "claude", "claude:x", "m", 1e9 + i * 7200, input=5, output=2, cost=0.5)
        s.recompute_sessions([uid])
    s.upsert_account("claude", "x", email="me@example.com", plan="max")
    s.commit()
    live = lambda: [{"uid": "claude:s1", "harness": "claude", "since": 12.5}]  # noqa: E731
    srv = start(tmp_path / "a.sqlite", live)
    yield srv
    srv.shutdown()
    srv.server_close()


def test_hello_and_auth(served):
    assert get(served, "/v1/hello", key=None).status == 401
    assert get(served, "/v1/hello", key="wrong").status == 401
    assert get(served, "/v1/hello", key=None).body == b""
    r = get(served, "/v1/hello")
    assert r.status == 200 and r.json()["device_id"] == Store(served.store_path).device_id
    assert set(r.json()) == {"device_id", "name", "os", "version"}


def test_pull_pages(served_with_rows):
    a = get(served_with_rows, "/v1/pull?since=0&limit=2").json()
    assert a["more"] is True and len(a["usage"]) + len(a["sessions"]) + len(a["accounts"]) <= 2 * 3
    b = get(served_with_rows, f"/v1/pull?since={a['rev']}&limit=5000").json()
    assert b["more"] is False


def test_pull_is_private_and_has_live(served_with_rows):
    r = get(served_with_rows, "/v1/pull?since=0&limit=5000")
    text = r.body.decode()
    for secret in ("secret prompt", "/secret/path", "resume cmd", "me@example.com", "/home/u/proj"):
        assert secret not in text
    assert r.json()["live"] == [{"uid": "claude:s1", "harness": "claude", "since": 12.5}]


def test_gzip_only_when_asked(served_with_rows):
    p = "/v1/pull?since=0&limit=5000"
    plain = get(served_with_rows, p)
    assert plain.headers.get("Content-Encoding") is None
    # urllib does not decode gzip itself, so the body is raw
    z = get(served_with_rows, p, headers={"Accept-Encoding": "gzip"})
    assert z.headers["Content-Encoding"] == "gzip"
    assert json.loads(gzip.decompress(z.body)) == plain.json()


def test_unknown_path_bad_args_and_methods(served):
    assert get(served, "/nope").status == 404
    assert get(served, "/nope", key=None).status == 401
    assert get(served, "/v1/pull?since=abc").status == 400
    for m in ("POST", "PUT", "DELETE"):
        assert get(served, "/v1/hello", method=m).status == 405


def test_log_has_no_key_or_query(served, capfd):
    get(served, "/v1/pull?since=0&limit=5", key="other")      # 2xx lines are not logged off a terminal
    get(served, "/v1/hello", key="wrong")
    err = capfd.readouterr().err
    assert "GET /v1/pull 401" in err and "GET /v1/hello 401" in err
    assert "since" not in err and KEY not in err and "wrong" not in err


def test_make_server_needs_a_key(tmp_path):
    with pytest.raises(ValueError):
        make_server(tmp_path / "a.sqlite", "", "127.0.0.1", 0)


def raw(srv, data: bytes, wait=1.0) -> bytes:
    import socket

    with socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5) as s:
        s.sendall(data)
        s.settimeout(wait)
        out = b""
        try:
            while chunk := s.recv(4096):
                out += chunk
        except (socket.timeout, OSError):
            pass
        return out


def test_log_escapes_control_characters(served, capfd):
    raw(served, b"GET /\x1b[31mRED\x1b]0;title\x07 HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    err = capfd.readouterr().err
    assert "\x1b" not in err and "\x07" not in err and "\\x1b" in err


def test_malformed_requests_do_not_crash_or_trace(served, capfd):
    for data in (b"garbage\r\n\r\n", b"GET / HTTP/9.9\r\n\r\n", b"GET http://[x/a HTTP/1.1\r\nConnection: close\r\n\r\n",
                 b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n"):
        raw(served, data)
    err = capfd.readouterr().err
    assert "Traceback" not in err and "AttributeError" not in err
    assert get(served, "/v1/hello").status == 200      # still serving


def test_bad_absolute_url_with_key_is_400(served):
    out = raw(served, b"GET http://[x/a HTTP/1.1\r\nAuthorization: Bearer " + KEY.encode() + b"\r\nConnection: close\r\n\r\n")
    assert out.startswith(b"HTTP/1.1 400")


def test_connection_timeout_is_set(served):
    assert served.RequestHandlerClass.timeout == 15


def test_auth_before_method_for_every_method(served):
    for m in ("HEAD", "OPTIONS", "POST", "PUT", "DELETE", "BREW"):
        out = raw(served, f"{m} /v1/hello HTTP/1.1\r\nConnection: close\r\n\r\n".encode())
        assert out.startswith(b"HTTP/1.1 401"), (m, out[:40])
        assert out.endswith(b"\r\n\r\n")        # no body
        out = raw(served, f"{m} /v1/hello HTTP/1.1\r\nAuthorization: Bearer {KEY}\r\nConnection: close\r\n\r\n".encode())
        assert out.startswith(b"HTTP/1.1 405") and out.endswith(b"\r\n\r\n"), (m, out[:40])


def test_errors_have_empty_bodies_and_close(served):
    out = raw(served, b"GET / HTTP/1.1\r\nX: " + b"a" * 70000 + b"\r\n\r\n")
    assert out.startswith(b"HTTP/1.1 431") and out.endswith(b"\r\n\r\n") and b"Content-Length: 0" in out
    out = raw(served, b"GET /v1/hello HTTP/1.1\r\n\r\n")
    assert b"Connection: close" in out


def test_server_does_not_migrate_or_write_the_store(tmp_path):
    import sqlite3

    db = tmp_path / "x.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE marker(x)")
    con.execute("PRAGMA user_version=1")      # an old schema; a Store() would drop everything
    con.commit()
    con.close()
    srv = make_server(db, KEY, "127.0.0.1", 0)
    srv.server_close()
    con = sqlite3.connect(db)
    assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    assert con.execute("SELECT name FROM sqlite_master WHERE name='marker'").fetchone()
    con.close()


def test_hello_name_is_the_given_name(tmp_path):
    Store(tmp_path / "a.sqlite")
    srv = make_server(tmp_path / "a.sqlite", KEY, "127.0.0.1", 0, name="desk")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert get(srv, "/v1/hello").json()["name"] == "desk"
    finally:
        srv.shutdown()
        srv.server_close()


def test_requests_work_when_stderr_is_none(served, monkeypatch):
    monkeypatch.setattr("sys.stderr", None)
    assert get(served, "/v1/hello").status == 200
    assert get(served, "/v1/hello", key="wrong").status == 401


def test_service_logs_only_non_2xx_but_a_tty_logs_all(served, monkeypatch):
    import io

    class Tty(io.StringIO):
        def isatty(self):
            return True

    srv = served
    quiet = io.StringIO()
    monkeypatch.setattr("sys.stderr", quiet)
    get(srv, "/v1/hello"); get(srv, "/v1/hello", key="wrong")
    assert quiet.getvalue() == "GET /v1/hello 401\n"
    loud = Tty()
    monkeypatch.setattr("sys.stderr", loud)
    get(srv, "/v1/hello")
    assert loud.getvalue() == "GET /v1/hello 200\n"
