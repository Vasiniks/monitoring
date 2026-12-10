"""Start `mntr serve` at login: a launchd agent (macOS), a scheduled task (Windows) or a
systemd user unit (Linux). `service_spec` is a pure description; the two executors take an
injectable `run`, so tests never touch the system."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path, PureWindowsPath

LABEL = "dev.mntr.serve"
TASK = "mntr-serve"
UNIT = "mntr-serve.service"


def _systemd_quote(arg: str) -> str:
    s = arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{s}"' if (not arg or any(c in arg for c in " \t\"'\\")) else s


def _pythonw(python: str) -> str:
    p = PureWindowsPath(python)
    return str(p.with_name("pythonw.exe")) if p.name.lower() == "python.exe" else python


def service_spec(platform: str, python: str, home: Path, log_dir: Path | None = None,
                 uid: int | None = None) -> dict:
    """What to write and run. Keys: name, files [(Path, text)], dirs [Path], pre_install and
    pre_uninstall (argv lists whose failure is ignored), install and uninstall (argv lists)."""
    home = Path(home)
    if platform == "darwin":
        if log_dir is None:
            from .. import paths
            log_dir = paths.cache_dir()
        uid = os.getuid() if uid is None else uid
        plist_path = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        log = str(Path(log_dir) / "serve.log")
        text = plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": [python, "-m", "agentmon", "serve"],
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 30,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }).decode()
        domain = f"gui/{uid}"
        return {
            "name": "launchd agent", "files": [(plist_path, text)], "dirs": [Path(log_dir)],
            "pre_install": [["launchctl", "bootout", f"{domain}/{LABEL}"]],   # bootstrap fails if already loaded
            "install": [["launchctl", "bootstrap", domain, str(plist_path)]],
            "pre_uninstall": [],
            "uninstall": [["launchctl", "bootout", f"{domain}/{LABEL}"]],
        }
    if platform == "win32":
        tr = f'"{_pythonw(python)}" -m agentmon serve'
        return {
            "name": "scheduled task", "files": [], "dirs": [],
            "pre_install": [],
            "install": [["schtasks", "/Create", "/TN", TASK, "/SC", "ONLOGON", "/RL", "LIMITED", "/F", "/TR", tr],
                        ["schtasks", "/Run", "/TN", TASK]],
            "pre_uninstall": [],
            "uninstall": [["schtasks", "/Delete", "/TN", TASK, "/F"]],
        }
    unit_path = home / ".config" / "systemd" / "user" / UNIT
    exec_start = " ".join(_systemd_quote(a) for a in (python, "-m", "agentmon", "serve"))
    text = ("[Unit]\nDescription=mntr serve (read-only usage server for linked devices)\n"
            "After=network-online.target\n\n"
            f"[Service]\nExecStart={exec_start}\nRestart=on-failure\nRestartSec=30\n\n"
            "[Install]\nWantedBy=default.target\n")
    return {
        "name": "systemd user service", "files": [(unit_path, text)], "dirs": [],
        "pre_install": [["systemctl", "--user", "daemon-reload"]],
        "install": [["systemctl", "--user", "enable", "--now", "mntr-serve"]],
        "pre_uninstall": [["systemctl", "--user", "disable", "--now", "mntr-serve"]],
        "uninstall": [["systemctl", "--user", "daemon-reload"]],
    }


def _try(run, argv) -> bool:
    try:
        return run(argv, capture_output=True, text=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_service(spec: dict, run=subprocess.run) -> bool:
    """Idempotent. Returns True when the service was installed."""
    for d in spec["dirs"]:
        Path(d).mkdir(parents=True, exist_ok=True)
    for path, text in spec["files"]:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
    for argv in spec["pre_install"]:
        _try(run, argv)
    ok = all([_try(run, argv) for argv in spec["install"]])
    if ok:
        print(f"mntr serve will now start at login ({spec['name']}).")
    else:
        print(f"mntr: could not set up the {spec['name']}; run `mntr serve` yourself.")
    return ok


def uninstall_service(spec: dict, run=subprocess.run) -> bool:
    """Idempotent. Returns False when nothing was installed."""
    for argv in spec["pre_uninstall"]:
        _try(run, argv)
    removed = False
    for path, _ in spec["files"]:
        try:
            Path(path).unlink()
            removed = True
        except FileNotFoundError:
            pass
    ran = [_try(run, argv) for argv in spec["uninstall"]]
    if not spec["files"]:
        removed = any(ran)
    print(f"mntr serve no longer starts at login ({spec['name']})." if removed
          else "mntr serve was not set to start at login.")
    return removed


def current_spec() -> dict:
    plat = sys.platform if sys.platform in ("darwin", "win32") else "linux"
    return service_spec(plat, sys.executable, Path.home())
