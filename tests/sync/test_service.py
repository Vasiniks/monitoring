import plistlib
import subprocess
import xml.etree.ElementTree as ET

from agentmon.sync.service import install_service, service_spec, uninstall_service


def fake_run(calls, rc=0):
    return lambda args, **k: calls.append(list(args)) or subprocess.CompletedProcess(args, rc, "", "")


def test_mac_plist(tmp_path):
    spec = service_spec("darwin", "/Apps/My Py/python3", tmp_path, log_dir=tmp_path / "cache", uid=501)
    path, text = spec["files"][0]
    assert path == tmp_path / "Library/LaunchAgents/dev.mntr.serve.plist"
    plist = plistlib.loads(text.encode())
    assert plist["ProgramArguments"] == ["/Apps/My Py/python3", "-m", "agentmon", "serve", "--wait"]
    assert plist["RunAtLoad"] and plist["KeepAlive"]
    assert "/opt/homebrew/bin" in plist["EnvironmentVariables"]["PATH"].split(":")
    assert plist["StandardOutPath"] == str(tmp_path / "cache" / "serve.log")
    assert spec["install"] == [["launchctl", "bootstrap", "gui/501", str(path)]]
    assert spec["pre_install"] == [["launchctl", "bootout", "gui/501/dev.mntr.serve"]]
    assert spec["uninstall"] == [["launchctl", "bootout", "gui/501/dev.mntr.serve"]]


NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def win_xml(spec):
    path, text = spec["files"][0]
    return path, ET.fromstring(text.split("\n", 1)[1])


def test_windows_task_uses_pythonw_and_a_logon_trigger(tmp_path):
    spec = service_spec("win32", r"C:\Program Files\Py\python.exe", tmp_path, user="me", exists=lambda p: True)
    path, root = win_xml(spec)
    assert path.is_relative_to(tmp_path) and spec["encoding"] == "utf-16"
    assert root.find("t:Triggers/t:LogonTrigger", NS) is not None
    assert root.find("t:Triggers/t:LogonTrigger/t:UserId", NS).text == "me"
    ex = root.find("t:Actions/t:Exec", NS)
    assert ex.find("t:Command", NS).text == r"C:\Program Files\Py\pythonw.exe"
    assert ex.find("t:Arguments", NS).text == "-m agentmon serve --wait"
    assert spec["install"] == [["schtasks", "/Create", "/TN", "mntr-serve", "/XML", str(path), "/F"]]


def test_windows_task_settings(tmp_path):
    spec = service_spec("win32", r"C:\Py\python.exe", tmp_path, user="me")
    _, root = win_xml(spec)
    g = lambda tag: root.find(f"t:Settings/t:{tag}", NS).text
    assert g("ExecutionTimeLimit") == "PT0S"
    assert g("DisallowStartIfOnBatteries") == "false" and g("StopIfGoingOnBatteries") == "false"
    assert g("MultipleInstancesPolicy") == "IgnoreNew"
    assert root.find("t:Settings/t:RestartOnFailure/t:Interval", NS).text == "PT1M"
    assert root.find("t:Settings/t:RestartOnFailure/t:Count", NS).text == "999"
    assert root.find("t:Principals/t:Principal/t:RunLevel", NS).text == "LeastPrivilege"


def test_windows_xml_escapes_and_is_written_as_utf16(tmp_path):
    spec = service_spec("win32", r"C:\R&D <x>\python.exe", tmp_path)
    _, root = win_xml(spec)
    assert root.find("t:Actions/t:Exec/t:Command", NS).text == r"C:\R&D <x>\python.exe"   # pythonw absent: python.exe
    install_service(spec, fake_run([]))
    raw = spec["files"][0][0].read_bytes()
    assert raw[:2] in (b"\xff\xfe", b"\xfe\xff")


def test_windows_uninstall_ends_the_task_first(tmp_path):
    calls = []
    spec = service_spec("win32", r"C:\Py\python.exe", tmp_path)
    install_service(spec, fake_run(calls))
    calls.clear()
    assert uninstall_service(spec, fake_run(calls)) is True
    assert calls[0][:2] == ["schtasks", "/End"] and calls[1][:2] == ["schtasks", "/Delete"]
    assert not spec["files"][0][0].exists()


def test_linux_unit_quotes_exec_start(tmp_path):
    spec = service_spec("linux", "/opt/my py/100%/python3", tmp_path)
    path, text = spec["files"][0]
    assert path == tmp_path / ".config/systemd/user/mntr-serve.service"
    assert 'ExecStart="/opt/my py/100%%/python3" -m agentmon serve --wait\n' in text
    assert spec["install"] == [["systemctl", "--user", "enable", "--now", "mntr-serve"]]


def test_linux_unit_escapes_dollar_and_quote(tmp_path):
    spec = service_spec("linux", '/opt/a$b/"q"/python3', tmp_path)
    assert r'ExecStart="/opt/a$$b/\"q\"/python3" -m agentmon serve --wait' in spec["files"][0][1]


def test_install_uninstall_idempotent(tmp_path):
    calls = []
    spec = service_spec("linux", "/usr/bin/python3", tmp_path)
    unit = tmp_path / ".config/systemd/user/mntr-serve.service"
    assert install_service(spec, fake_run(calls)) and install_service(spec, fake_run(calls))
    assert unit.exists()
    assert uninstall_service(spec, fake_run(calls)) is True
    assert not unit.exists()
    assert uninstall_service(spec, fake_run(calls, rc=1)) is False   # nothing left to disable or delete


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
    assert uninstall_service(spec, run) is True      # the leftover task XML was removed
    assert uninstall_service(spec, run) is False


def test_removed_counts_a_successful_unload_even_if_the_file_is_gone(tmp_path):
    spec = service_spec("darwin", "/usr/bin/python3", tmp_path, log_dir=tmp_path / "c", uid=501)
    assert uninstall_service(spec, fake_run([])) is True      # bootout succeeded, no plist on disk


def test_quiet_uninstall_prints_nothing_when_nothing_was_installed(tmp_path, capsys):
    spec = service_spec("linux", "/usr/bin/python3", tmp_path)
    assert uninstall_service(spec, fake_run([], rc=1), quiet=True) is False
    assert capsys.readouterr().out == ""
    assert uninstall_service(spec, fake_run([], rc=1)) is False
    assert "not set to start" in capsys.readouterr().out


def test_failure_report_has_stderr_and_the_plist_note(tmp_path, capsys):
    def run(args, **k):
        return subprocess.CompletedProcess(args, 5 if args[1] == "bootstrap" else 0, "", "Bootstrap failed:\n 5: Input/output error\n")

    spec = service_spec("darwin", "/usr/bin/python3", tmp_path, log_dir=tmp_path / "c", uid=501)
    assert install_service(spec, run) is False
    out = capsys.readouterr().out
    assert "Bootstrap failed: 5: Input/output error" in out and "\n" not in out.strip()
    assert "plist is in place" in out and "next login" in out


def test_pythonw_only_when_it_exists(tmp_path):
    spec = service_spec("win32", r"C:\Py\python.exe", tmp_path, exists=lambda p: False)
    assert r"C:\Py\python.exe</" in spec["files"][0][1] and "pythonw" not in spec["files"][0][1]
