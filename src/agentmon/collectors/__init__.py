"""Harness collectors and the scan driver."""

from __future__ import annotations

import time
import traceback
from typing import Callable

from ..config import Config
from ..store import Store
from .antigravity import AntigravityCollector
from .base import Collector
from .claude import ClaudeCollector
from .codex import CodexCollector
from .gemini import GeminiCollector, QwenCollector
from .muse import MuseCollector
from .opencode import OpenCodeCollector

HARNESS_LABELS = {
    "claude": "Claude Code",
    "opencode": "OpenCode",
    "codex": "Codex",
    "muse": "Muse",
    "gemini": "Gemini CLI",
    "qwen": "Qwen Code",
    "antigravity": "Antigravity",
}


def build(cfg: Config | None = None) -> list[Collector]:
    cfg = cfg or Config()
    cols: list[Collector] = [
        ClaudeCollector(extra_dirs=cfg.claude_dirs),
        OpenCodeCollector(),
        CodexCollector(),
        MuseCollector(),
        GeminiCollector(),
        QwenCollector(),
        AntigravityCollector(),
    ]
    return [c for c in cols if c.harness not in cfg.disabled]


def scan_all(
    store: Store,
    collectors: list[Collector],
    progress: Callable[[str], None] = lambda s: None,
) -> dict:
    """Run every available collector; never let one broken harness stop the rest."""
    t0 = time.time()
    report: dict = {"touched": 0, "errors": {}, "harnesses": []}
    for c in collectors:
        try:
            if not c.available():
                continue
        except OSError:
            continue
        report["harnesses"].append(c.harness)
        try:
            touched = c.scan(store, progress)
            report["touched"] += len(touched)
        except Exception as e:  # noqa: BLE001
            report["errors"][c.harness] = f"{type(e).__name__}: {e}"
            report.setdefault("tracebacks", {})[c.harness] = traceback.format_exc()
            try:
                store.commit()
            except Exception:  # noqa: BLE001
                pass
    store.set_meta("last_scan", time.time())
    store.commit()
    report["seconds"] = round(time.time() - t0, 2)
    return report


def live_sessions(collectors: list[Collector]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for c in collectors:
        try:
            for uid, info in c.live().items():
                out[uid] = {**info, "harness": c.harness}
        except Exception:  # noqa: BLE001
            continue
    return out
