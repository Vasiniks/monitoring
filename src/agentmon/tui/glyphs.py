"""Sub-cell pixels: the four glyph sets, which one a terminal gets, and a canvas that draws with them.

The ring, the activity squares and everything in the water are drawn in pixels smaller than a
cell. A glyph set says how many pixels a cell holds: octants 2 x 4 (Unicode 16, square pixels),
sextants 2 x 3 (Unicode 13), quadrants 2 x 2, half blocks 1 x 2.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cells import Buffer

# Pixels per cell, across and down.
GLYPH_SETS: dict[str, tuple[int, int]] = {"octant": (2, 4), "sextant": (2, 3), "quadrant": (2, 2), "half": (1, 2)}

# Pattern -> character, indexed by the pattern: bit i is the pixel in column i % px, row i // px.
#
# Generated once by running the table code of mockups/v4/r6-fish/index.html (OCT, SEX and the `old`
# map at lines 73-83, HALFCH at line 85, QUAD at line 163) under Node and printing the code points;
# characters above U+25FF are written as escapes. Unicode leaves out the octant patterns it already
# had elsewhere, so 26 of them are older characters and the other 230 are U+1CD00..U+1CDE5 in
# pattern order; sextants are U+1FB00..U+1FB3B plus ▌ ▐ █. Checked against the character names of
# UnicodeData 16.0.0 (BLOCK OCTANT-…, BLOCK SEXTANT-…): no mismatches.
_OCTANT = (
    " \U0001CEA8\U0001CEAB\U0001FB82\U0001CD00▘\U0001CD01\U0001CD02"  # 0-7
    "\U0001CD03\U0001CD04▝\U0001CD05\U0001CD06\U0001CD07\U0001CD08▀"  # 8-15
    "\U0001CD09\U0001CD0A\U0001CD0B\U0001CD0C\U0001FBE6\U0001CD0D\U0001CD0E\U0001CD0F"  # 16-23
    "\U0001CD10\U0001CD11\U0001CD12\U0001CD13\U0001CD14\U0001CD15\U0001CD16\U0001CD17"  # 24-31
    "\U0001CD18\U0001CD19\U0001CD1A\U0001CD1B\U0001CD1C\U0001CD1D\U0001CD1E\U0001CD1F"  # 32-39
    "\U0001FBE7\U0001CD20\U0001CD21\U0001CD22\U0001CD23\U0001CD24\U0001CD25\U0001CD26"  # 40-47
    "\U0001CD27\U0001CD28\U0001CD29\U0001CD2A\U0001CD2B\U0001CD2C\U0001CD2D\U0001CD2E"  # 48-55
    "\U0001CD2F\U0001CD30\U0001CD31\U0001CD32\U0001CD33\U0001CD34\U0001CD35\U0001FB85"  # 56-63
    "\U0001CEA3\U0001CD36\U0001CD37\U0001CD38\U0001CD39\U0001CD3A\U0001CD3B\U0001CD3C"  # 64-71
    "\U0001CD3D\U0001CD3E\U0001CD3F\U0001CD40\U0001CD41\U0001CD42\U0001CD43\U0001CD44"  # 72-79
    "▖\U0001CD45\U0001CD46\U0001CD47\U0001CD48▌\U0001CD49\U0001CD4A"  # 80-87
    "\U0001CD4B\U0001CD4C▞\U0001CD4D\U0001CD4E\U0001CD4F\U0001CD50▛"  # 88-95
    "\U0001CD51\U0001CD52\U0001CD53\U0001CD54\U0001CD55\U0001CD56\U0001CD57\U0001CD58"  # 96-103
    "\U0001CD59\U0001CD5A\U0001CD5B\U0001CD5C\U0001CD5D\U0001CD5E\U0001CD5F\U0001CD60"  # 104-111
    "\U0001CD61\U0001CD62\U0001CD63\U0001CD64\U0001CD65\U0001CD66\U0001CD67\U0001CD68"  # 112-119
    "\U0001CD69\U0001CD6A\U0001CD6B\U0001CD6C\U0001CD6D\U0001CD6E\U0001CD6F\U0001CD70"  # 120-127
    "\U0001CEA0\U0001CD71\U0001CD72\U0001CD73\U0001CD74\U0001CD75\U0001CD76\U0001CD77"  # 128-135
    "\U0001CD78\U0001CD79\U0001CD7A\U0001CD7B\U0001CD7C\U0001CD7D\U0001CD7E\U0001CD7F"  # 136-143
    "\U0001CD80\U0001CD81\U0001CD82\U0001CD83\U0001CD84\U0001CD85\U0001CD86\U0001CD87"  # 144-151
    "\U0001CD88\U0001CD89\U0001CD8A\U0001CD8B\U0001CD8C\U0001CD8D\U0001CD8E\U0001CD8F"  # 152-159
    "▗\U0001CD90\U0001CD91\U0001CD92\U0001CD93▚\U0001CD94\U0001CD95"  # 160-167
    "\U0001CD96\U0001CD97▐\U0001CD98\U0001CD99\U0001CD9A\U0001CD9B▜"  # 168-175
    "\U0001CD9C\U0001CD9D\U0001CD9E\U0001CD9F\U0001CDA0\U0001CDA1\U0001CDA2\U0001CDA3"  # 176-183
    "\U0001CDA4\U0001CDA5\U0001CDA6\U0001CDA7\U0001CDA8\U0001CDA9\U0001CDAA\U0001CDAB"  # 184-191
    "▂\U0001CDAC\U0001CDAD\U0001CDAE\U0001CDAF\U0001CDB0\U0001CDB1\U0001CDB2"  # 192-199
    "\U0001CDB3\U0001CDB4\U0001CDB5\U0001CDB6\U0001CDB7\U0001CDB8\U0001CDB9\U0001CDBA"  # 200-207
    "\U0001CDBB\U0001CDBC\U0001CDBD\U0001CDBE\U0001CDBF\U0001CDC0\U0001CDC1\U0001CDC2"  # 208-215
    "\U0001CDC3\U0001CDC4\U0001CDC5\U0001CDC6\U0001CDC7\U0001CDC8\U0001CDC9\U0001CDCA"  # 216-223
    "\U0001CDCB\U0001CDCC\U0001CDCD\U0001CDCE\U0001CDCF\U0001CDD0\U0001CDD1\U0001CDD2"  # 224-231
    "\U0001CDD3\U0001CDD4\U0001CDD5\U0001CDD6\U0001CDD7\U0001CDD8\U0001CDD9\U0001CDDA"  # 232-239
    "▄\U0001CDDB\U0001CDDC\U0001CDDD\U0001CDDE▙\U0001CDDF\U0001CDE0"  # 240-247
    "\U0001CDE1\U0001CDE2▟\U0001CDE3▆\U0001CDE4\U0001CDE5█"  # 248-255
)
_SEXTANT = (
    " \U0001FB00\U0001FB01\U0001FB02\U0001FB03\U0001FB04\U0001FB05\U0001FB06"  # 0-7
    "\U0001FB07\U0001FB08\U0001FB09\U0001FB0A\U0001FB0B\U0001FB0C\U0001FB0D\U0001FB0E"  # 8-15
    "\U0001FB0F\U0001FB10\U0001FB11\U0001FB12\U0001FB13▌\U0001FB14\U0001FB15"  # 16-23
    "\U0001FB16\U0001FB17\U0001FB18\U0001FB19\U0001FB1A\U0001FB1B\U0001FB1C\U0001FB1D"  # 24-31
    "\U0001FB1E\U0001FB1F\U0001FB20\U0001FB21\U0001FB22\U0001FB23\U0001FB24\U0001FB25"  # 32-39
    "\U0001FB26\U0001FB27▐\U0001FB28\U0001FB29\U0001FB2A\U0001FB2B\U0001FB2C"  # 40-47
    "\U0001FB2D\U0001FB2E\U0001FB2F\U0001FB30\U0001FB31\U0001FB32\U0001FB33\U0001FB34"  # 48-55
    "\U0001FB35\U0001FB36\U0001FB37\U0001FB38\U0001FB39\U0001FB3A\U0001FB3B█"  # 56-63
)
_QUADRANT = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
_HALF = " ▀▄█"

_TABLES: dict[str, str] = {"octant": _OCTANT, "sextant": _SEXTANT, "quadrant": _QUADRANT, "half": _HALF}


def mosaic_char(gs: str, bits: int) -> str:
    """The character of glyph set ``gs`` whose lit pixels are the set bits of ``bits``.

    Bit ``i`` is pixel ``(i % px, i // px)``: row by row from the top left.
    """
    return _TABLES[gs][bits]


# ── which set a terminal gets ──

def _legacy_console(env: Mapping[str, str], platform: str) -> bool:
    """The old Windows console (conhost), as in ``auto_choice`` of scripts/glyphcheck.py."""
    return platform == "win32" and not any(env.get(k) for k in ("WT_SESSION", "TERM_PROGRAM", "TERM", "ConEmuANSI"))


def _number(s: str | None) -> int:
    try:
        return int(s or 0)
    except ValueError:
        return 0


def detect_glyphs(env: Mapping[str, str], platform: str, encoding: str | None, cfg_value: str = "auto") -> str:
    """The glyph set to draw with: a key of ``GLYPH_SETS``.

    The config value wins, then ``AGENTMON_GLYPHS``; either is skipped unless it names a set.
    Otherwise the terminal decides: half blocks where the finer sets are known to fail, octants
    where the terminal is known to draw them itself, sextants for the rest.
    scripts/glyphcheck.py carries a copy of these rules.
    """
    for choice in (cfg_value, env.get("AGENTMON_GLYPHS")):
        choice = str(choice or "").strip().lower()
        if choice in GLYPH_SETS:
            return choice
    term = env.get("TERM") or ""
    program = env.get("TERM_PROGRAM") or ""
    if (_legacy_console(env, platform) or "utf" not in (encoding or "").lower()
            or program == "Apple_Terminal" or term.startswith("rxvt")):
        return "half"
    # Before the plain-xterm test below: kitty's TERM is xterm-kitty, and a VTE terminal says xterm-256color.
    if (program in ("ghostty", "WezTerm", "rio") or term == "xterm-kitty" or env.get("KITTY_WINDOW_ID")
            or term.startswith("foot") or _number(env.get("VTE_VERSION")) >= 7800):
        return "octant"
    if term.startswith("xterm") and not program:
        return "half"
    return "sextant"


def detect_hero_font(env: Mapping[str, str], platform: str) -> str:
    """How the big number is drawn: ``"blocks"``, or ``"lines"`` where block rows show gaps.

    ``AGENTMON_HERO`` set to either one wins. Otherwise only Terminal.app gets the lines: the
    old Windows console keeps the blocks, as its fonts lack the heavy box drawing of the line
    digits. ``platform`` is not needed for the rule as it stands.
    """
    choice = env.get("AGENTMON_HERO")
    if choice in ("lines", "blocks"):
        return choice
    return "lines" if env.get("TERM_PROGRAM") == "Apple_Terminal" else "blocks"


# ── drawing ──

def _majority(cell: list[str | None]) -> tuple[str, int]:
    """The most common colour of a cell's pixels and the pattern of the pixels holding it.

    Of two colours with as many pixels, the one met first from the top left wins.
    """
    counts: dict[str, int] = {}
    for c in cell:
        if c is not None:
            counts[c] = counts.get(c, 0) + 1
    fg = max(counts, key=counts.__getitem__)
    bits = 0
    for i, c in enumerate(cell):
        if c == fg:
            bits |= 1 << i
    return fg, bits


class PixelCanvas:
    """``cols`` x ``rows`` cells of sub-cell pixels in glyph set ``gs``, each pixel one colour or empty.

    Draw with ``set``, then ``blit`` the cells into a ``Buffer``. A cell shows one colour on one
    background, so where a cell holds several colours the most common one is kept.
    """

    __slots__ = ("cols", "rows", "gs", "px_w", "px_h", "_sx", "_sy", "_n", "_pix", "_used", "_chars")

    def __init__(self, cols: int, rows: int, gs: str) -> None:
        if gs not in GLYPH_SETS:
            raise ValueError(f"unknown glyph set {gs!r}")
        self.cols = cols
        self.rows = rows
        self.gs = gs
        self._sx, self._sy = GLYPH_SETS[gs]
        self.px_w = cols * self._sx
        self.px_h = rows * self._sy
        self._n = self._sx * self._sy
        self._chars = _TABLES[gs]
        # Pixels are stored cell by cell, each cell's own in pattern order, so a cell is one slice.
        self._pix: list[str | None] = [None] * (cols * rows * self._n)
        self._used = bytearray(cols * rows)     # 1 where a cell was drawn in

    def set(self, px: int, py: int, color: str | None) -> None:
        """Colour one pixel; the last write wins. ``None`` empties it. Outside the canvas: ignored."""
        if 0 <= px < self.px_w and 0 <= py < self.px_h:
            sx = self._sx
            cx, ix = divmod(px, sx)
            cy, iy = divmod(py, self._sy)
            k = cy * self.cols + cx
            self._pix[k * self._n + iy * sx + ix] = color
            self._used[k] = 1

    def clear(self) -> None:
        """Empty every pixel, to draw the next frame."""
        self._pix = [None] * len(self._pix)
        self._used = bytearray(len(self._used))

    def blit(self, buf: Buffer, x0: int, y0: int, bg_for_cell: Callable[[int, int], str | None]) -> None:
        """Write the cells that hold pixels into ``buf``, the canvas's top left at cell (x0, y0).

        Per cell: the most common colour is the foreground, the character is the pattern of the
        pixels holding that colour, and the background is ``bg_for_cell(x, y)`` at the cell's
        place in the buffer (``None`` keeps the background already there). Pixels of any other
        colour give way to the background. A cell with no pixels is left untouched, and so is
        whatever falls outside the buffer.
        """
        cols, n = self.cols, self._n
        c0, c1 = max(0, -x0), min(cols, buf.cols - x0)
        if c0 >= c1:
            return
        pix, chars, put, find = self._pix, self._chars, buf.set, self._used.find
        for cy in range(max(0, -y0), min(self.rows, buf.rows - y0)):
            row = cy * cols
            end = row + c1
            y = y0 + cy
            k = find(1, row + c0, end)
            while k >= 0:
                cell = pix[k * n:(k + 1) * n]
                fg = None
                bits = 0
                bit = 1
                mixed = False
                for c in cell:
                    if c is not None:
                        if fg is None:
                            fg = c
                            bits = bit
                        elif c == fg:
                            bits |= bit
                        else:
                            mixed = True
                    bit <<= 1
                if fg is not None:          # None: every pixel of the cell was emptied again
                    if mixed:
                        fg, bits = _majority(cell)
                    x = x0 + k - row
                    put(x, y, chars[bits], fg, bg_for_cell(x, y))
                k = find(1, k + 1, end)
