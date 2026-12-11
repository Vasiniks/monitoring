"""The README's screenshots: ``mntr --demo`` at 180 x 52, as SVGs for a browser to turn into PNGs.

    PYTHONPATH=src AGENTMON_CACHE_DIR=<tmp> AGENTMON_CONFIG_DIR=<tmp>/cfg python scripts/screenshots.py <out dir>

writes ``dashboard.svg``, ``sessions.svg``, ``devices.svg``, ``accounts.svg`` and ``models.svg``, and prints
each screen as text. Then, for each of them (the SVG is 2214 x 1319, and loads Fira Code):

    "<Google Chrome>" --headless=new --hide-scrollbars --window-size=2214,1319 \\
        --screenshot=docs/screenshots/<name>.png file://<out dir>/<name>.svg

Only made-up data: the demo store, read at one fixed afternoon (15:00 on 9 December 2026), so the shots
are the same whenever they are taken. Quadrant glyphs, because the font has them all. Motion is on, and
each shot waits for its tab to have drawn itself in. The sessions are the last 24 hours, so that more
than one device's group is on the screen.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ["AGENTMON_GLYPHS"] = "quadrant"
os.environ.pop("AGENTMON_MOTION", None)

from agentmon.demo import DemoLive  # noqa: E402
from agentmon.tui.app import AgentMon  # noqa: E402
from agentmon.tui.canvas import Canvas  # noqa: E402

NOW = datetime(2026, 12, 9, 15, 0).timestamp()
SETTLE = 2.6        # seconds: the opening takes 1.5, a tab's entrance 1
# (file, the keys that lead to it from the shot before)
SHOTS = (("dashboard", ()), ("sessions", ("2", "T", "T")), ("devices", ("t", "t", "3")), ("accounts", ("4",)),
         ("models", ("5",)))


async def main(out: Path) -> None:
    DemoLive.GAP = (1e9, 2e9)       # no batch of demo tokens lands in the middle of a shot
    app = AgentMon(demo=True, clock=lambda: NOW)
    async with app.run_test(size=(180, 52)) as pilot:
        for name, keys in SHOTS:
            if keys:
                await pilot.press(*keys)
            await pilot.pause(SETTLE)
            (out / f"{name}.svg").write_text(app.export_screenshot(title="mntr"))
            print(f"── {name} · tab {app.st.tab + 1} · range {app.st.range} · device {app.st.device} ──")
            print(app.query_one(Canvas).text_dump())


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    asyncio.run(main(target))
