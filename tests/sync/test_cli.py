import json

from agentmon.cli import main
from agentmon.store import Store
from agentmon.sync import LinkConfig, link_path


def test_cli_link_prints_key_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    main(["link"])
    out = capsys.readouterr().out
    key = LinkConfig.load().key
    assert out.count(key) == 1 and "mntr link " + key in out


def test_link_asks_nothing_on_a_tty(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: (_ for _ in ()).throw(AssertionError("asked")))
    assert main(["link"]) == 0
    assert "?" not in capsys.readouterr().out


def test_link_key_discovers_and_pulls(monkeypatch, capsys):
    monkeypatch.setattr("agentmon.sync.puller.discover", lambda link, key, **k: [
        {"id": "deva", "name": "win-desk", "os": "windows"}])
    monkeypatch.setattr("agentmon.sync.puller.pull_all", lambda store, link, key, **k: {"deva": 41230})
    assert main(["link", "K" * 43]) == 0
    out = capsys.readouterr().out
    assert "Found 1 device" in out and "win-desk (Windows)" in out and "Pulled 41,230 rows." in out
    assert "K" * 43 not in out and LinkConfig.load().key == "K" * 43


def test_unlink_asks_then_removes(monkeypatch, capsys):
    LinkConfig(key="kkkk", peers={"deva": {"name": "a"}}).save()
    s = Store()
    s.apply_peer("deva", {"device_id": "deva", "rev": 1, "sessions": [], "accounts": [], "usage": []}, cursor=1, epoch="e")
    monkeypatch.setattr("builtins.input", lambda *a: "n")
    main(["unlink"])
    assert link_path().exists()
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    main(["unlink"])
    assert not link_path().exists()
    assert s.conn.execute("SELECT count(*) FROM devices").fetchone()[0] == 0


def test_unlink_one_device(monkeypatch):
    LinkConfig(key="kkkk", peers={"deva": {"name": "win-desk"}, "devb": {"name": "x"}}).save()
    Store().apply_peer("deva", {"device_id": "deva", "rev": 1, "sessions": [], "accounts": [], "usage": []}, cursor=1, epoch="e")
    assert main(["unlink", "win-desk"]) == 0
    assert list(LinkConfig.load().peers) == ["devb"] and LinkConfig.load().key == "kkkk"


def test_devices_table(monkeypatch, capsys):
    LinkConfig(key="kkkk", peers={"deva": {"name": "win-desk", "os": "windows", "ip": "100.64.0.2"}}).save()
    s = Store()
    s.apply_peer("deva", {"device_id": "deva", "rev": 1, "sessions": [], "accounts": [],
                          "usage": [{"uid": "claude:s", "model": "m", "hour": 1, "harness": "claude", "account": "claude:x",
                                     "input": 1000, "output": 0, "cache_read": 0, "cache_write": 0, "reasoning": 0,
                                     "requests": 1, "cost": 0}]}, cursor=1, epoch="e")
    s.conn.execute("UPDATE devices SET name='win-desk', os='windows', state='synced', last_pull=strftime('%s','now')-60 WHERE id='deva'")
    s.conn.commit()
    main(["devices"])
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["device", "system", "state", "last", "pull", "tokens"]
    assert "this device" in out[1]
    assert "win-desk" in out[2] and "Windows" in out[2] and "synced" in out[2] and "1m ago" in out[2] and "1.0k" in out[2]
    assert "100.64" not in "\n".join(out)
