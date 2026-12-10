import argparse

from agentmon import cli
from agentmon.sync import LinkConfig


def args(**kw):
    return argparse.Namespace(host=kw.get("host"), port=kw.get("port"))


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
