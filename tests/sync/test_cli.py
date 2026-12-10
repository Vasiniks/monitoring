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


def _fake_service(monkeypatch):
    calls = []
    monkeypatch.setattr("agentmon.sync.service.install_service", lambda spec, *a, **k: calls.append(spec) or True)
    monkeypatch.setattr("agentmon.sync.service.current_spec", lambda: {"name": "fake"})
    return calls


def test_link_asks_on_a_tty_and_installs_on_yes(monkeypatch, capsys):
    calls = _fake_service(monkeypatch)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    prompts = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or "")
    assert main(["link"]) == 0
    out = capsys.readouterr().out
    assert prompts == ["Start mntr in the background at login? [Y/n] "] and len(calls) == 1
    assert out.count(LinkConfig.load().key) == 1


def test_link_tty_no_installs_nothing(monkeypatch):
    calls = _fake_service(monkeypatch)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "n")
    assert main(["link"]) == 0 and calls == []


def test_link_without_a_tty_asks_nothing_and_says_how(monkeypatch, capsys):
    calls = _fake_service(monkeypatch)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("builtins.input", lambda *a: (_ for _ in ()).throw(AssertionError("asked")))
    assert main(["link"]) == 0
    assert "mntr serve --install" in capsys.readouterr().out and calls == []


def test_unlink_removes_the_login_service(monkeypatch):
    LinkConfig(key="kkkk", peers={}).save()
    seen = []
    monkeypatch.setattr("agentmon.sync.service.current_spec", lambda: {"name": "fake"})
    monkeypatch.setattr("agentmon.sync.service.uninstall_service", lambda spec, *a, **k: seen.append(spec) or False)
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    assert main(["unlink"]) == 0 and seen == [{"name": "fake"}]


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


def test_unlink_still_removes_everything_when_the_service_removal_raises(monkeypatch):
    LinkConfig(key="kkkk", peers={}).save()
    monkeypatch.setattr("agentmon.sync.service.current_spec", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    assert main(["unlink"]) == 0
    assert not link_path().exists()


def test_unlink_is_quiet_when_no_service_was_installed(monkeypatch, capsys):
    LinkConfig(key="kkkk", peers={}).save()
    monkeypatch.setattr("agentmon.sync.service.current_spec", lambda: {"name": "fake", "files": [], "pre_uninstall": [],
                                                                       "uninstall": [], "post_uninstall": []})
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    main(["unlink"])
    assert "start at login" not in capsys.readouterr().out


def test_link_install_oserror_is_one_line(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    monkeypatch.setattr("agentmon.sync.service.current_spec", lambda: {"name": "fake"})

    def boom(spec, *a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("agentmon.sync.service.install_service", boom)
    assert main(["link"]) == 0
    out = capsys.readouterr().out
    assert "could not set up start at login: Permission denied" in out


def test_unlink_device_sticks_and_link_key_clears_it(monkeypatch):
    from agentmon.sync import puller
    LinkConfig(key="kkkkkkkk", peers={"deva": {"name": "win-desk"}}).save()
    assert main(["unlink", "win-desk"]) == 0
    assert LinkConfig.load().ignored == ["deva"]
    link = LinkConfig.load()
    ts = lambda: [{"name": "w", "dns": "", "ip": "127.0.0.1", "os": "windows", "online": True, "user": 1, "sharee": False}]  # noqa: E731
    monkeypatch.setattr(puller, "_hello", lambda *a, **k: {"id": "deva", "name": "w", "os": "w", "ip": "127.0.0.1", "dns": ""})
    assert puller.discover(link, "kkkkkkkk", peers=ts, self_user=lambda: 1) == []
    main(["devices"])
    monkeypatch.setattr(puller, "discover", lambda *a, **k: [])
    main(["link", "K" * 43])
    assert LinkConfig.load().ignored == []


def test_unlink_bad_ids_do_not_crash(capsys):
    LinkConfig(key="kkkkkkkk", peers={"abc\n": {"name": 5}, "devb": {"name": None}}).save()
    assert main(["unlink", "abc\n"]) == 1
    assert main(["unlink", "nobody"]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_link_repr_hides_the_key():
    assert "secretkey" not in repr(LinkConfig(key="secretkey"))


def test_pull_shows_unreachable(monkeypatch, capsys):
    from agentmon.sync import puller
    LinkConfig(key="kkkkkkkk", peers={"deva": {"name": "win-desk"}}).save()
    def fake(store, link, key, **k):
        store.conn.execute("INSERT INTO devices(id,name,state) VALUES('deva','win-desk','unreachable')")
        store.conn.commit()
        return {"deva": 0}
    monkeypatch.setattr(puller, "pull_all", fake)
    main(["pull"])
    assert "unreachable" in capsys.readouterr().out and "0 rows" not in capsys.readouterr().out
