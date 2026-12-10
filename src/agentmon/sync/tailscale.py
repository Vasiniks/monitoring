"""Ask the local Tailscale CLI who is on the tailnet. Never raises; failure is ``[]``/``None``."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

MAC_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
TIMEOUT = 5


def _candidates() -> list[str]:
    out = []
    if shutil.which("tailscale"):
        out.append("tailscale")
    if sys.platform == "darwin":
        out.append(MAC_CLI)
    return out or ["tailscale"]


def _status(run) -> dict | None:
    for exe in _candidates():
        try:
            r = run([exe, "status", "--json"], capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if getattr(r, "returncode", 1) != 0:
            continue
        try:
            data = json.loads(r.stdout)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _v4(ips) -> str | None:
    for ip in ips or []:
        if isinstance(ip, str) and "." in ip:
            return ip
    return None


def tailscale_ip(run=subprocess.run) -> str | None:
    """This device's Tailscale IPv4 address."""
    data = _status(run)
    me = data.get("Self") if data else None
    return _v4(me.get("TailscaleIPs")) if isinstance(me, dict) else None


def tailscale_self_user(run=subprocess.run):
    """The Tailscale UserID of this device (``Self.UserID``), or None."""
    data = _status(run)
    me = data.get("Self") if data else None
    uid = me.get("UserID") if isinstance(me, dict) else None
    return uid if isinstance(uid, int) and not isinstance(uid, bool) else None


def tailscale_hostname(run=subprocess.run) -> str | None:
    """This device's name on the tailnet (``Self.HostName``)."""
    data = _status(run)
    me = data.get("Self") if data else None
    name = me.get("HostName") if isinstance(me, dict) else None
    return name if isinstance(name, str) and name else None


def tailscale_peers(run=subprocess.run) -> list[dict]:
    """``[{name, dns, ip, os, online, user, sharee}]`` for every peer on the tailnet."""
    data = _status(run)
    peers = data.get("Peer") if data else None
    if not isinstance(peers, dict):
        return []
    out = []
    for p in peers.values():
        if not isinstance(p, dict):
            continue
        ip = _v4(p.get("TailscaleIPs"))
        if not ip:
            continue
        out.append({
            "name": str(p.get("HostName") or ""),
            "dns": str(p.get("DNSName") or "").rstrip("."),
            "ip": ip,
            "os": str(p.get("OS") or ""),
            "online": bool(p.get("Online")),
            "user": p.get("UserID") if isinstance(p.get("UserID"), int) and not isinstance(p.get("UserID"), bool) else None,
            "sharee": bool(p.get("ShareeNode")),
        })
    return out
