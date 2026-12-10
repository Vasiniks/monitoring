"""Start `mntr serve` at login: a launchd agent (macOS), a scheduled task (Windows) or a
systemd user unit (Linux). `service_spec` is a pure description; the two executors take an
injectable `run`, so tests never touch the system."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath

LABEL = "dev.mntr.serve"
TASK = "mntr-serve"
UNIT = "mntr-serve.service"
_ARGS = ["-m", "agentmon", "serve", "--wait"]    # --wait: Tailscale is often not up yet at login
_MAC_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
_TASK_NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"


def _systemd_quote(arg: str) -> str:
    s = arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{s}"' if (not arg or any(c in arg for c in " \t\"'\\")) else s


def _pythonw(python: str, exists=os.path.exists) -> str:
    """pythonw.exe (no console window) when it sits beside python.exe, else python.exe."""
    p = PureWindowsPath(python)
    if p.name.lower() == "python.exe":
        w = str(p.with_name("pythonw.exe"))
        if exists(w):
            return w
    return python


def _task_xml(command: str, user: str | None) -> str:
    ET.register_namespace("", _TASK_NS)

    def el(parent, tag, text=None):
        e = ET.SubElement(parent, f"{{{_TASK_NS}}}{tag}")
        if text is not None:
            e.text = text
        return e

    root = ET.Element(f"{{{_TASK_NS}}}Task", {"version": "1.2"})
    trig = el(el(root, "Triggers"), "LogonTrigger")
    el(trig, "Enabled", "true")
    if user:
        el(trig, "UserId", user)
    pr = el(el(root, "Principals"), "Principal", None)
    pr.set("id", "Author")
    if user:
        el(pr, "UserId", user)
    el(pr, "LogonType", "InteractiveToken")
    el(pr, "RunLevel", "LeastPrivilege")
    st = el(root, "Settings")
    el(st, "MultipleInstancesPolicy", "IgnoreNew")
    el(st, "DisallowStartIfOnBatteries", "false")
    el(st, "StopIfGoingOnBatteries", "false")
    el(st, "ExecutionTimeLimit", "PT0S")
    el(st, "Enabled", "true")
    rf = el(st, "RestartOnFailure")
    el(rf, "Interval", "PT1M")
    el(rf, "Count", "999")
    acts = el(root, "Actions")
    acts.set("Context", "Author")
    ex = el(acts, "Exec")
    el(ex, "Command", command)
    el(ex, "Arguments", " ".join(_ARGS))
    return '<?xml version="1.0" encoding="UTF-16"?>\n' + ET.tostring(root, encoding="unicode")


def service_spec(platform: str, python: str, home: Path, log_dir: Path | None = None,
                 uid: int | None = None, user: str | None = None, exists=os.path.exists) -> dict:
    """What to write and run. Keys: name, files [(Path, text)], encoding, dirs [Path], and argv lists:
    pre_install and post_install (failures ignored), install (must succeed), pre_uninstall and
    post_uninstall (failures ignored), uninstall (success means something was removed)."""
    home = Path(home)
    spec = {"encoding": "utf-8", "dirs": [], "pre_install": [], "post_install": [],
            "pre_uninstall": [], "post_uninstall": [], "note": ""}
    if platform == "darwin":
        if log_dir is None:
            from .. import paths
            log_dir = paths.cache_dir()
        uid = os.getuid() if uid is None else uid
        plist_path = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        log = str(Path(log_dir) / "serve.log")
        text = plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": [python, *_ARGS],
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 30,
            "EnvironmentVariables": {"PATH": _MAC_PATH},
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }).decode()
        domain = f"gui/{uid}"
        spec.update(
            name="launchd agent", files=[(plist_path, text)], dirs=[Path(log_dir)],
            pre_install=[["launchctl", "bootout", f"{domain}/{LABEL}"]],   # bootstrap fails if already loaded
            install=[["launchctl", "bootstrap", domain, str(plist_path)]],
            uninstall=[["launchctl", "bootout", f"{domain}/{LABEL}"]],
            note="The plist is in place and will load at your next login.")
        return spec
    if platform == "win32":
        xml_path = home / "AppData" / "Local" / "agentmon" / "mntr-serve-task.xml"
        text = _task_xml(_pythonw(python, exists), user)
        spec.update(
            name="scheduled task", files=[(xml_path, text)], encoding="utf-16",
            install=[["schtasks", "/Create", "/TN", TASK, "/XML", str(xml_path), "/F"]],
            post_install=[["schtasks", "/Run", "/TN", TASK]],
            pre_uninstall=[["schtasks", "/End", "/TN", TASK]],     # else a locked pythonw.exe blocks uv
            uninstall=[["schtasks", "/Delete", "/TN", TASK, "/F"]])
        return spec
    unit_path = home / ".config" / "systemd" / "user" / UNIT
    exec_start = " ".join(_systemd_quote(a) for a in (python, *_ARGS))
    text = ("[Unit]\nDescription=mntr serve (read-only usage server for linked devices)\n"
            "After=network-online.target\n\n"
            f"[Service]\nExecStart={exec_start}\nRestart=on-failure\nRestartSec=30\n\n"
            "[Install]\nWantedBy=default.target\n")
    spec.update(
        name="systemd user service", files=[(unit_path, text)],
        pre_install=[["systemctl", "--user", "daemon-reload"]],
        install=[["systemctl", "--user", "enable", "--now", "mntr-serve"]],
        uninstall=[["systemctl", "--user", "disable", "--now", "mntr-serve"]],
        post_uninstall=[["systemctl", "--user", "daemon-reload"]])
    return spec


def _try(run, argv) -> tuple[bool, str]:
    """(succeeded, one-line stderr)."""
    try:
        r = run(argv, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return False, " ".join(str(e).split())[:200]
    err = r.stderr if isinstance(r.stderr, str) else ""
    return r.returncode == 0, " ".join(err.split())[:200]


def install_service(spec: dict, run=subprocess.run) -> bool:
    """Idempotent. Returns True when the service was installed."""
    for d in spec["dirs"]:
        Path(d).mkdir(parents=True, exist_ok=True)
    for path, text in spec["files"]:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding=spec.get("encoding", "utf-8"))
    for argv in spec["pre_install"]:
        _try(run, argv)
    failed = ""
    for argv in spec["install"]:
        ok, err = _try(run, argv)
        if not ok:
            failed = f"{argv[0]} failed" + (f": {err}" if err else "")
            break
    if failed:
        print(f"mntr: could not set up the {spec['name']} ({failed}). "
              + (spec.get("note") or "Run `mntr serve` yourself."))
        return False
    for argv in spec["post_install"]:
        _try(run, argv)
    print(f"mntr serve will now start at login ({spec['name']}).")
    return True


def uninstall_service(spec: dict, run=subprocess.run, quiet: bool = False) -> bool:
    """Idempotent. Returns True when something was removed. With quiet, prints only then."""
    for argv in spec["pre_uninstall"]:
        _try(run, argv)
    removed = any([_try(run, argv)[0] for argv in spec["uninstall"]])
    for path, _ in spec["files"]:
        try:
            Path(path).unlink()
            removed = True
        except FileNotFoundError:
            pass
        except OSError:
            pass
    for argv in spec["post_uninstall"]:
        _try(run, argv)
    if removed:
        print(f"mntr serve no longer starts at login ({spec['name']}).")
    elif not quiet:
        print("mntr serve was not set to start at login.")
    return removed


def current_spec() -> dict:
    import getpass
    plat = sys.platform if sys.platform in ("darwin", "win32") else "linux"
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = None
    return service_spec(plat, sys.executable, Path.home(), user=user)
