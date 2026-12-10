import json
import os
import stat
import subprocess

from agentmon.sync import LinkConfig
from agentmon.sync.tailscale import tailscale_ip, tailscale_peers, tailscale_self_user

FAKE = json.dumps({"Self": {"TailscaleIPs": ["100.1.2.3"], "UserID": 7}, "Peer": {"k": {
    "HostName": "desk", "DNSName": "desk.t.ts.net.", "TailscaleIPs": ["100.4.5.6", "fd7a::1"],
    "OS": "windows", "Online": True, "UserID": 7}}})


def _run(out, code=0):
    return lambda *a, **k: subprocess.CompletedProcess(a, code, stdout=out, stderr="")


def test_tailscale_parsing():
    assert tailscale_peers(_run(FAKE)) == [
        {"name": "desk", "dns": "desk.t.ts.net", "ip": "100.4.5.6", "os": "windows", "online": True, "user": 7, "sharee": False}]
    assert tailscale_ip(_run(FAKE)) == "100.1.2.3"


def test_tailscale_missing_timeout_and_garbage():
    def missing(*a, **k):
        raise FileNotFoundError

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("tailscale", 5)

    for run in (missing, slow, _run("not json"), _run(FAKE, code=1)):
        assert tailscale_peers(run) == [] and tailscale_ip(run) is None


def test_tailscale_called_with_an_argument_list():
    seen = []

    def run(*a, **k):
        seen.append((a, k))
        return subprocess.CompletedProcess(a, 0, stdout=FAKE, stderr="")

    tailscale_ip(run)
    assert isinstance(seen[0][0][0], list) and "shell" not in seen[0][1] and seen[0][1]["timeout"] <= 5


def test_link_json_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    LinkConfig(key="k", peers={"a": {"ip": "100.1.1.1"}}).save()
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "link.json").stat().st_mode) == 0o600
    got = LinkConfig.load()
    assert got.key == "k" and got.peers == {"a": {"ip": "100.1.1.1"}}
    assert [p.name for p in tmp_path.iterdir()] == ["link.json"]


def test_tailscale_decodes_utf8_never_text_mode():
    seen = {}

    def run(*a, **k):
        seen.update(k)
        return subprocess.CompletedProcess(
            a, 0, stdout=json.dumps({"Self": {"HostName": "李", "TailscaleIPs": ["100.1.2.3"]}}), stderr="")

    from agentmon.sync.tailscale import tailscale_hostname
    assert tailscale_hostname(run) == "李"
    assert seen["encoding"] == "utf-8" and seen["errors"] == "replace" and "text" not in seen


def test_link_load_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    got = LinkConfig.load()
    assert got.key is None and got.peers == {}


def test_tailscale_user_and_sharee_fields():
    data = json.dumps({"Self": {"TailscaleIPs": ["100.1.2.3"], "UserID": 7}, "Peer": {
        "a": {"HostName": "mine", "TailscaleIPs": ["100.4.5.6"], "Online": True, "UserID": 7},
        "b": {"HostName": "other", "TailscaleIPs": ["100.4.5.7"], "Online": True, "UserID": 9},
        "c": {"HostName": "shared", "TailscaleIPs": ["100.4.5.8"], "Online": True, "UserID": 7, "ShareeNode": True}}})
    got = {p["name"]: (p["user"], p["sharee"]) for p in tailscale_peers(_run(data))}
    assert got == {"mine": (7, False), "other": (9, False), "shared": (7, True)}
    assert tailscale_self_user(_run(data)) == 7
    assert tailscale_self_user(_run(json.dumps({"Self": {}, "Peer": {}}))) is None
