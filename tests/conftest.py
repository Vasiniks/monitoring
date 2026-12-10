import pytest


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path_factory, monkeypatch):
    """No test may touch the user's real config, index DB or Tailscale CLI."""
    from agentmon import paths, store
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path_factory.mktemp("config")))
    monkeypatch.setenv("AGENTMON_CACHE_DIR", str(tmp_path_factory.mktemp("cache")))
    import agentmon.sync.puller as pl
    import agentmon.sync.tailscale as ts

    def stub(name, default):
        orig = getattr(ts, name)       # a test that passes its own `run` still gets the real parser
        return lambda *a, **k: orig(*a, **k) if (a or k) else default

    monkeypatch.setattr(ts, "tailscale_peers", stub("tailscale_peers", []))
    monkeypatch.setattr(pl, "tailscale_peers", ts.tailscale_peers)
    monkeypatch.setattr(ts, "tailscale_ip", stub("tailscale_ip", None))
    monkeypatch.setattr(ts, "tailscale_self_user", stub("tailscale_self_user", None))
    monkeypatch.setattr(ts, "tailscale_hostname", stub("tailscale_hostname", None))
    base = tmp_path_factory.getbasetemp().resolve()

    def inside(p):
        return base in p.resolve().parents

    assert inside(store.default_db_path()), "default_db_path() is outside the temp dir"
    yield
    assert inside(store.default_db_path()) and inside(paths.config_dir()), "a test pointed a data dir at the real home"
