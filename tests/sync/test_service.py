import plistlib
import subprocess

from agentmon.sync.service import install_service, service_spec, uninstall_service


def fake_run(calls, rc=0):
    return lambda args, **k: calls.append(list(args)) or subprocess.CompletedProcess(args, rc, "", "")


def test_mac_plist(tmp_path):
    spec = service_spec("darwin", "/Apps/My Py/python3", tmp_path, log_dir=tmp_path / "cache", uid=501)
    path, text = spec["files"][0]
    assert path == tmp_path / "Library/LaunchAgents/dev.mntr.serve.plist"
    plist = plistlib.loads(text.encode())
    assert plist["ProgramArguments"] == ["/Apps/My Py/python3", "-m", "agentmon", "serve"]
    assert plist["RunAtLoad"] and plist["KeepAlive"]
    assert plist["StandardOutPath"] == str(tmp_path / "cache" / "serve.log")
    assert spec["install"] == [["launchctl", "bootstrap", "gui/501", str(path)]]
    assert spec["pre_install"] == [["launchctl", "bootout", "gui/501/dev.mntr.serve"]]
    assert spec["uninstall"] == [["launchctl", "bootout", "gui/501/dev.mntr.serve"]]


def test_windows_task_uses_pythonw_and_quotes(tmp_path):
    spec = service_spec("win32", r"C:\Program Files\Py\python.exe", tmp_path)
    argv = spec["install"][0]
    assert argv[:4] == ["schtasks", "/Create", "/TN", "mntr-serve"] and "ONLOGON" in argv and "LIMITED" in argv
    assert argv[-1] == r'"C:\Program Files\Py\pythonw.exe" -m agentmon serve'
    assert spec["files"] == []


def test_linux_unit_quotes_exec_start(tmp_path):
    spec = service_spec("linux", "/opt/my py/100%/python3", tmp_path)
    path, text = spec["files"][0]
    assert path == tmp_path / ".config/systemd/user/mntr-serve.service"
    assert 'ExecStart="/opt/my py/100%%/python3" -m agentmon serve\n' in text
    assert spec["install"] == [["systemctl", "--user", "enable", "--now", "mntr-serve"]]


def test_install_uninstall_idempotent(tmp_path):
    calls = []
    spec = service_spec("linux", "/usr/bin/python3", tmp_path)
    unit = tmp_path / ".config/systemd/user/mntr-serve.service"
    assert install_service(spec, fake_run(calls)) and install_service(spec, fake_run(calls))
    assert unit.exists()
    assert uninstall_service(spec, fake_run(calls)) is True
    assert uninstall_service(spec, fake_run(calls)) is False
    assert not unit.exists()


def test_mac_install_boots_out_first_and_ignores_its_failure(tmp_path):
    calls = []

    def run(args, **k):
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 3 if args[1] == "bootout" else 0, "", "")

    spec = service_spec("darwin", "/usr/bin/python3", tmp_path, log_dir=tmp_path / "c", uid=501)
    assert install_service(spec, run)
    assert [c[1] for c in calls] == ["bootout", "bootstrap"]
    assert (tmp_path / "c").is_dir()


def test_missing_command_is_not_a_crash(tmp_path):
    def run(args, **k):
        raise FileNotFoundError(args[0])

    spec = service_spec("win32", r"C:\Py\python.exe", tmp_path)
    assert install_service(spec, run) is False
    assert uninstall_service(spec, run) is False
