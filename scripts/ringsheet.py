#!/usr/bin/env python3
"""Print the ring at 21 splits and rotations, to check its gaps at every angle by eye.

    .venv/bin/python scripts/ringsheet.py                     # the glyph set this terminal gets
    .venv/bin/python scripts/ringsheet.py --glyphs sextant    # or octant, quadrant, half

The same sheet as ``?pietest=1`` of mockups/v4/r6-fish/index.html (pieTest): its 12 splits, the
first seven rings turned as the dashboard turns them and the rest by a fixed angle each, at the
mockup's size, every other ring half a cell to the right. Under each ring: the width of each
gap in pixels, and the split.

What to look for: every slice has hard, straight edges and one colour per cell; every gap is a
straight band of the same width all the way, exactly upright or level where it is close to
that; no slice is nibbled where it meets another; thin slices sit at the top.

Standard library and the agentmon package only.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

try:
    import agentmon  # noqa: F401
except ImportError:  # run from a checkout without installing
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agentmon.tui.glyphs import GLYPH_SETS, detect_glyphs, mosaic_char  # noqa: E402
from agentmon.tui.palette import C  # noqa: E402
from agentmon.tui.ring import R1, ring_gaps, ring_pixels  # noqa: E402

# pieTest of the mockup (index.html line 956): 12 splits, 21 rings.
SPLITS = [[80, 14, 1, 4, 0.9], [50, 50], [34, 33, 33], [25, 25, 25, 25], [40, 30, 20, 10], [20, 20, 20, 20, 20],
          [62, 21, 14, 3], [90, 4, 3, 2, 1], [45, 1, 45, 9], [30, 25, 20, 15, 10], [8, 8, 8, 8, 68], [55, 45]]
RINGS = 21
HARNESSES = ["claude", "opencode", "codex", "muse", "gemini"]
ROWS = 13           # cell rows of a ring of the mockup's radius
TILE_W = 26         # a ring is 24 or 25 cells wide
TILE_H = ROWS + 3   # the ring, its gaps, its split, an empty row

Cell = tuple[str, str]      # character, colour


def tile(i: int, gs: str) -> list[list[Cell]]:
    """Ring ``i`` of the sheet with its two lines of text, as rows of cells."""
    values = SPLITS[i % len(SPLITS)]
    rot = None if i < 7 else i * 0.37
    cols = 24 + i % 2           # an odd ring's centre is in the middle of a cell, an even one's between two
    sx, sy = GLYPH_SETS[gs]
    rows: list[list[Cell]] = [[(" ", C["fg2"])] * TILE_W for _ in range(TILE_H)]
    bits: dict[tuple[int, int], int] = {}
    owner: dict[tuple[int, int], int] = {}
    for (x, y), k in ring_pixels(values, gs, cols, ROWS, rot=rot, radius=R1).items():
        cell = (x // sx, y // sy)
        bits[cell] = bits.get(cell, 0) | 1 << (y % sy * sx + x % sx)
        owner[cell] = k
    for (cx, cy), b in bits.items():
        rows[cy][cx] = (mosaic_char(gs, b), C[HARNESSES[owner[(cx, cy)] % len(HARNESSES)]])
    gaps = "gaps " + " ".join(str(g) for g in ring_gaps(values, gs, cols, ROWS, rot=rot, radius=R1))
    split = " ".join(f"{v:g}" for v in values)
    for row, text in ((ROWS, gaps), (ROWS + 1, split)):
        x0 = max(0, cols // 2 - len(text) // 2)
        for j, ch in enumerate(text[:TILE_W - x0]):
            rows[row][x0 + j] = (ch, C["fg2"])
    return rows


def paint(row: list[Cell], plain: bool) -> str:
    if plain:
        return "".join(ch for ch, _ in row).rstrip()
    out, last = [], None
    for ch, fg in row:
        if fg != last:
            out.append("\x1b[38;2;%d;%d;%dm" % (int(fg[1:3], 16), int(fg[3:5], 16), int(fg[5:7], 16)))
            last = fg
        out.append(ch)
    bg = C["bg0"]
    return "\x1b[48;2;%d;%d;%dm%s\x1b[0m" % (int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16), "".join(out))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Print the ring at 21 splits and rotations.")
    ap.add_argument("--glyphs", choices=list(GLYPH_SETS), help="glyph set (default: what this terminal gets)")
    ap.add_argument("--width", type=int, help="columns to fill (default: the terminal's width)")
    ap.add_argument("--plain", action="store_true", help="no colours")
    args = ap.parse_args(argv)
    gs = args.glyphs or detect_glyphs(os.environ, sys.platform, sys.stdout.encoding)
    width = args.width or shutil.get_terminal_size((180, 52)).columns
    per_row = max(1, min(7, width // TILE_W))
    sx, sy = GLYPH_SETS[gs]
    head = f"ring test sheet: {gs} ({sx} x {sy} pixels a cell), outer radius {R1:g}"
    lines = [[(ch, C["fg1"]) for ch in head.ljust(per_row * TILE_W)], [(" ", C["fg2"])] * (per_row * TILE_W)]
    for first in range(0, RINGS, per_row):
        tiles = [tile(i, gs) for i in range(first, min(RINGS, first + per_row))]
        for r in range(TILE_H):
            line = [cell for t in tiles for cell in t[r]]
            lines.append(line + [(" ", C["fg2"])] * (per_row * TILE_W - len(line)))
    sys.stdout.write("\n".join(paint(line, args.plain) for line in lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
