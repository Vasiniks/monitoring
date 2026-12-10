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
    get(served, "/v1/pull?since=0&limit=5")
    get(served, "/v1/hello", key="wrong")
    err = capfd.readouterr().err
    assert "GET /v1/pull 200" in err and "GET /v1/hello 401" in err
    assert "since" not in err and KEY not in err and "wrong" not in err


def test_make_server_needs_a_key(tmp_path):
    with pytest.raises(ValueError):
        make_server(tmp_path / "a.sqlite", "", "127.0.0.1", 0)
