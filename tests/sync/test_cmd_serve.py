import argparse
import signal
import sys

from agentmon import cli
from agentmon.sync import LinkConfig


def args(**kw):
    return argparse.Namespace(host=kw.get("host"), port=kw.get("port"), wait=kw.get("wait", False))


def test_serve_refuses_without_a_key(capsys, monkeypatch):
    monkeypatch.setattr("agentmon.sync.tailscale.tailscale_ip", lambda *a, **k: "100.1.2.3")
    assert cli.cmd_serve(args()) == 1
    assert "mntr link" in capsys.readouterr().err


def test_serve_refuses_without_a_tailscale_ip(capsys, monkeypatch):
    LinkConfig(key="secret-key-value", peers={}).save()
    monkeypatch.setattr("agentmon.sync.tailscale.tailscale_ip", lambda *a, **k: None)
    assert cli.cmd_serve(args()) == 1
    err = capsys.readouterr().err
    assert "Tailscale" in err and "--host" in err and "secret-key-value" not in err


def test_serve_wait_polls_tailscale_until_an_address(monkeypatch, capsys):
    LinkConfig(key="secret-key-value", peers={}).save()
    ips = iter([None, None, None, "127.0.0.1"])      # first call, then two waits, then the address
    calls = []
    monkeypatch.setattr("agentmon.sync.tailscale.tailscale_ip", lambda *a, **k: calls.append(1) or next(ips))
    monkeypatch.setattr("agentmon.cli._WAIT_SECONDS", 0.01)

    def no_listen(*a, **k):
        raise OSError(98, "in use")

    monkeypatch.setattr("agentmon.sync.server.make_server", no_listen)
    old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        assert cli.cmd_serve(args(wait=True)) == 1       # got an address, then cannot listen
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    err = capsys.readouterr().err
    assert len(calls) == 4 and err.count("waiting for Tailscale") == 1 and "cannot listen on 127.0.0.1" in err


def test_ensure_stdio_points_none_streams_at_serve_log(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTMON_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    cli._ensure_stdio()
    sys.stderr.write("hello\n")
    assert sys.stdout is sys.stderr
    assert (tmp_path / "serve.log").read_text() == "hello\n"


def test_puller_worker_follows_link_json(monkeypatch, tmp_path):
    """Each loop re-reads link.json: unlinked means no pull and no save; a new key is used."""
    import threading

    from agentmon.store import Store
    from agentmon.sync import link_path
    from agentmon.sync import puller as pl
    LinkConfig(key="first-key-0001", peers={}).save()
    seen, waits = [], []

    def fake_pull_all(store, link, key, **k):
        seen.append(key)
        if len(seen) == 1:
            link_path().unlink()                       # unlinked while serve runs
        return {}

    monkeypatch.setattr(pl, "pull_all", fake_pull_all)

    class Stop(threading.Event):
        def wait(self, t=None):
            waits.append(1)
            if len(waits) == 2:
                assert not link_path().exists()        # the unlinked loop pulled nothing and saved nothing
            if len(waits) == 3:
                LinkConfig(key="second-key-02", peers={}).save()
            if len(waits) >= 4:
                self.set()
            return self.is_set()

    s = Store(tmp_path / "x.sqlite", device_id="deva")
    pl.pull_loop(Stop(), s.path, s.device_id, interval=0)
    assert seen == ["first-key-0001", "second-key-02"]
