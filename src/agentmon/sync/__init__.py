"""Device-to-device sync over the tailnet: a read-only pull server and its link config."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import paths


def link_path() -> Path:
    return paths.config_dir() / "link.json"


@dataclass
class LinkConfig:
    """``config_dir()/link.json``: this device's pull key and the peers it pulls from."""

    key: str | None = field(default=None, repr=False)   # never in repr
    peers: dict[str, dict] = field(default_factory=dict)
    ignored: list[str] = field(default_factory=list)       # unlinked ids: discovery skips them

    @staticmethod
    def new_key() -> str:
        return secrets.token_urlsafe(32)

    @classmethod
    def load(cls) -> "LinkConfig":
        try:
            data = json.loads(link_path().read_text("utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        key = data.get("key")
        peers = data.get("peers")
        ign = data.get("ignored")
        return cls(key=key if isinstance(key, str) and key else None,
                   peers=peers if isinstance(peers, dict) else {},
                   ignored=[i for i in ign if isinstance(i, str)] if isinstance(ign, list) else [])

    def save(self) -> None:
        path = link_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".link-", suffix=".tmp")  # mkstemp is 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"key": self.key, "peers": self.peers, "ignored": sorted(set(self.ignored))}, f, indent=2, sort_keys=True)
            if os.name == "posix":
                os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
