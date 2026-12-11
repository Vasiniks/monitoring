"""Cross-platform locations for agentmon's own files and for each harness's data."""

from __future__ import annotations

import os
import sys
from pathlib import Path

HOME = Path.home()
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None


def cache_dir() -> Path:
    """Where the index database lives (safe to delete; it is rebuilt)."""
    if p := _env_path("AGENTMON_CACHE_DIR"):
        return p
    if IS_WINDOWS:
        base = _env_path("LOCALAPPDATA") or HOME / "AppData" / "Local"
        return base / "agentmon" / "cache"
    if IS_MAC:
        return HOME / "Library" / "Caches" / "agentmon"
    return (_env_path("XDG_CACHE_HOME") or HOME / ".cache") / "agentmon"


def config_dir() -> Path:
    if p := _env_path("AGENTMON_CONFIG_DIR"):
        return p
    if IS_WINDOWS:
        base = _env_path("APPDATA") or HOME / "AppData" / "Roaming"
        return base / "agentmon"
    return (_env_path("XDG_CONFIG_HOME") or HOME / ".config") / "agentmon"


def xdg_data_home() -> Path:
    """OpenCode and Muse use XDG paths on every OS, including Windows."""
    return _env_path("XDG_DATA_HOME") or HOME / ".local" / "share"


def claude_dirs() -> list[Path]:
    """Every Claude Code config dir: default, $CLAUDE_CONFIG_DIR, and ~/.claude-* siblings.

    People who juggle several Claude accounts usually do it with one config dir
    per account (``CLAUDE_CONFIG_DIR=~/.claude-work claude``), so we pick up any
    sibling that has a ``projects`` folder.
    """
    found: list[Path] = []
    candidates: list[Path] = []
    if p := _env_path("CLAUDE_CONFIG_DIR"):
        candidates.append(p)
    candidates.append(HOME / ".claude")
    try:
        for child in sorted(HOME.iterdir()):
            name = child.name
            if name.startswith((".claude-", ".claude_")) and child.is_dir():
                candidates.append(child)
    except OSError:
        pass
    candidates.append(HOME / ".config" / "claude")
    for c in candidates:
        try:
            if (c / "projects").is_dir() and c.resolve() not in [f.resolve() for f in found]:
                found.append(c)
        except OSError:
            continue
    return found


def claude_rel_sid(rel: tuple[str, ...]) -> str | None:
    """The session id of a transcript, from its path parts under ``projects/``, or None if it is none.

    ``<project>/<sid>.jsonl`` is the session's own; ``<project>/<sid>/subagents/**/*.jsonl`` (workflow
    subagents sit a few folders deeper) belong to session ``<sid>``.
    """
    if not rel or not rel[-1].endswith(".jsonl"):
        return None
    if len(rel) == 2:
        return rel[1][: -len(".jsonl")] or None
    if len(rel) >= 4 and rel[2] == "subagents":
        return rel[1]
    return None


def claude_sid(path: Path) -> str | None:
    """``claude_rel_sid`` for an absolute transcript path: the parts after its last ``projects`` folder."""
    parts = path.parts
    if "projects" not in parts:
        return None
    i = len(parts) - 1 - parts[::-1].index("projects")
    return claude_rel_sid(tuple(parts[i + 1:]))


def claude_account_files(config_dir_: Path) -> list[Path]:
    """Files that may hold ``oauthAccount`` (account uuid -> email/plan) for a config dir."""
    files: list[Path] = []
    if config_dir_ == HOME / ".claude":
        files += sorted(HOME.glob(".claude.json*"))
    files += sorted(config_dir_.glob(".claude.json*"))
    files += sorted((config_dir_ / "backups").glob("*.json*"))
    return [f for f in files if f.is_file()]


def opencode_dbs() -> list[Path]:
    base = xdg_data_home() / "opencode"
    out = [p for p in [base / "opencode.db"] if p.is_file()]
    # Channel builds (opencode-dev.db etc.)
    out += [p for p in sorted(base.glob("opencode-*.db")) if p.is_file()]
    return out


def codex_home() -> Path:
    return _env_path("CODEX_HOME") or HOME / ".codex"


def muse_home() -> Path:
    return xdg_data_home() / "muse"


def gemini_home() -> Path:
    return HOME / ".gemini"


def qwen_home() -> Path:
    return HOME / ".qwen"


def antigravity_tools_home() -> Path:
    return HOME / ".antigravity_tools"


def pretty_path(p: str | os.PathLike | None) -> str:
    if not p:
        return ""
    s = str(p)
    home = str(HOME)
    if s.startswith(home):
        return "~" + s[len(home):]
    return s
