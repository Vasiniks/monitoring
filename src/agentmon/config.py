"""User configuration: ``config.toml`` (hand-edited) + ``labels.json`` (written by the UI)."""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, pricing

DEFAULT_TOML = """\
# agentmon configuration
# Everything is optional; agentmon auto-discovers harness data.

# Seconds between background refreshes in the TUI.
refresh_seconds = 10

# Harnesses to skip entirely, e.g. ["muse", "antigravity"]
disabled = []

# Extra Claude Code config dirs (one per account), in addition to ~/.claude and ~/.claude-*
claude_dirs = []

# The characters the ring, the activity squares and the water are drawn with:
# "auto" picks the finest set the terminal is known to draw, or name one of
# "octant", "sextant", "quadrant", "half" (finest to coarsest).
# While this is "auto", the AGENTMON_GLYPHS environment variable can name one too.
# glyphs = "auto"

# The water: "full" keeps it moving, "still" lets it settle and then freezes it.
# AGENTMON_MOTION=still does the same.
# motion = "full"

# What this device is called to peers (default: its Tailscale host name).
# device_name = "desk"

# The port `mntr serve` listens on (on this device's Tailscale address only).
# sync_port = 47100

# Friendly names for accounts. Keys are shown in the Accounts tab (press `e` there to rename).
[labels]
# "claude:00000000-0000-0000-0000-000000000000" = "personal max"

# Price overrides in USD per million tokens.
# [pricing."my-model"]
# input = 1.0
# output = 4.0
# cache_read = 0.1
# cache_write = 1.25
"""


@dataclass
class Config:
    refresh_seconds: int = 10
    disabled: set[str] = field(default_factory=set)
    claude_dirs: list[Path] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    pricing: dict[str, dict] = field(default_factory=dict)
    glyphs: str = "auto"    # "auto" or a glyph set; tui.glyphs.detect_glyphs reads it
    motion: str = "full"    # "full" or "still"
    device_name: str = ""   # what this device calls itself to peers; "" = the Tailscale host name
    sync_port: int = 47100  # the port `mntr serve` listens on, on this device's Tailscale address

    @property
    def config_path(self) -> Path:
        return paths.config_dir() / "config.toml"

    @property
    def labels_path(self) -> Path:
        return paths.config_dir() / "labels.json"

    def set_label(self, account_key: str, label: str) -> None:
        label = label.strip()
        if label:
            self.labels[account_key] = label
        else:
            self.labels.pop(account_key, None)
        ui = {}
        try:
            ui = json.loads(self.labels_path.read_text("utf-8"))
        except (OSError, ValueError):
            pass
        if label:
            ui[account_key] = label
        else:
            ui.pop(account_key, None)
        self.labels_path.parent.mkdir(parents=True, exist_ok=True)
        self.labels_path.write_text(json.dumps(ui, indent=2, sort_keys=True), "utf-8")


def load() -> Config:
    cfg = Config()
    path = cfg.config_path
    data: dict = {}
    try:
        data = tomllib.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        pass
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    cfg.refresh_seconds = max(2, int(data.get("refresh_seconds", 10) or 10))
    cfg.disabled = {str(x).lower() for x in data.get("disabled", []) or []}
    cfg.claude_dirs = [Path(str(p)).expanduser() for p in data.get("claude_dirs", []) or []]
    cfg.labels = {str(k): str(v) for k, v in (data.get("labels") or {}).items()}
    try:
        ui = json.loads(cfg.labels_path.read_text("utf-8"))
        cfg.labels.update({str(k): str(v) for k, v in ui.items()})
    except (OSError, ValueError):
        pass
    cfg.pricing = data.get("pricing") or {}
    cfg.glyphs = str(data.get("glyphs") or "auto").strip().lower()
    cfg.motion = str(data.get("motion") or "full").strip().lower()
    cfg.device_name = str(data.get("device_name") or "").strip()[:64]
    try:
        port = int(data.get("sync_port", 47100) or 47100)
        cfg.sync_port = port if 0 < port < 65536 else 47100
    except (TypeError, ValueError):
        cfg.sync_port = 47100
    pricing.set_overrides(cfg.pricing)
    return cfg


def write_default() -> Path:
    path = paths.config_dir() / "config.toml"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_TOML, "utf-8")
    return path
