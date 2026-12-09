import pytest


@pytest.fixture(autouse=True)
def _isolated_config_dir(tmp_path_factory, monkeypatch):
    """Keep Store() from writing a device-id into the user's real config dir."""
    monkeypatch.setenv("AGENTMON_CONFIG_DIR", str(tmp_path_factory.mktemp("config")))
