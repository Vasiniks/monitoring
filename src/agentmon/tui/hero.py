"""The hero: all-time tokens as one big number, the only display numeral on screen.

Two fonts. ``blocks`` is the mockup's: half-block pixels, lit from above, with a shadow.
``lines`` is three rows of heavy box drawing, for terminals whose fonts leave gaps between
block rows (``glyphs.detect_hero_font`` says which). The unit letter is the accent.

Ported from mockups/v4/r6-fish/index.html: BIG, HCW/HRW and HUGE (lines 697-721),
drawHugeGlyph, digitFlash and drawOdometer (734-765).
"""

from __future__ import annotations

from .cells import Buffer
from .palette import C, mix

# ── the text ──

# The mockup's odoFormat: from how many tokens, the unit's size, its letter, the decimals shown.
_BANDS = (
    (10**9, 10**9, "B", 2),      # 48.71B, 4.87B
    (10**8, 10**6, "M", 0),      # 912M
    (10**7, 10**6, "M", 1),      # 91.2M
    (0, 10**6, "M", 2),          # 9.12M, 0.45M
)


def hero_text(tokens: int | None) -> str:
    """The number as the hero shows it: about three figures and a unit, ``48.71B``; ``0`` for nothing.

    Cut, not rounded, like an odometer: a figure shows only once it is reached, so 99.96M is
    ``99.9M`` and never ``100.0M``.
    """
    t = max(0, int(tokens or 0))
    if not t:
        return "0"
    for floor, div, unit, dec in _BANDS:
        if t >= floor:
            break
    whole, frac = divmod(t * 10**dec // div, 10**dec)
    return f"{whole}.{frac:0{dec}d}{unit}" if dec else f"{whole}{unit}"


# ── the block font ──

# The source bitmaps, 8 x 12 (the point is 2 wide).
_BIG: dict[str, tuple[str, ...]] = {
    "0": (" ###### ", "########", "###  ###", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "###  ###", "########", " ###### "),
    "1": ("   ##   ", "  ###   ", " ####   ", "## ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", " ###### ", " ###### "),
    "2": (" ###### ", "########", "##    ##", "      ##", "      ##", " ###### ", "####### ", "##      ", "##      ", "##      ", "########", "########"),
    "3": (" ###### ", "########", "##    ##", "      ##", "      ##", "  ##### ", "  ##### ", "      ##", "      ##", "##    ##", "########", " ###### "),
    "4": ("##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "########", " #######", "      ##", "      ##", "      ##", "      ##", "      ##"),
    "5": ("########", "########", "##      ", "##      ", "##      ", "####### ", "########", "      ##", "      ##", "##    ##", "########", " ###### "),
    "6": (" ###### ", "########", "##    ##", "##      ", "##      ", "####### ", "########", "##    ##", "##    ##", "##    ##", "########", " ###### "),
    "7": ("########", "########", "      ##", "      ##", "     ## ", "    ##  ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   "),
    "8": (" ###### ", "########", "##    ##", "##    ##", "##    ##", " ###### ", " ###### ", "##    ##", "##    ##", "##    ##", "########", " ###### "),
    "9": (" ###### ", "########", "##    ##", "##    ##", "##    ##", "########", " #######", "      ##", "      ##", "##    ##", "########", " ###### "),
    "B": ("####### ", "########", "##    ##", "##    ##", "##    ##", "####### ", "####### ", "##    ##", "##    ##", "##    ##", "########", "####### "),
    "M": ("##    ##", "###  ###", "########", "## ## ##", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##", "##    ##"),
    "K": ("##    ##", "##   ## ", "##  ##  ", "## ##   ", "####    ", "###     ", "####    ", "## ##   ", "##  ##  ", "##   ## ", "##    ##", "##    ##"),
    ".": ("  ", "  ", "  ", "  ", "  ", "  ", "  ", "  ", "  ", "  ", "##", "##"),
}
# Scaled to 12 x 18 pixels: each source column and row becomes 1 or 2 pixels, chosen so that every
# stroke ends up 3 pixels thick. A half-block pixel is one cell wide and half a cell high, so a
# glyph is 12 cells by 9 rows.
_HCW = (1, 2, 1, 2, 1, 2, 2, 1)
_HRW = (1, 2, 1, 1, 2, 1, 2, 2, 1, 2, 2, 1)
_INK_H = 18                    # pixel rows of a glyph
_BLOCK_ROWS = _INK_H // 2 + 1  # cell rows: the glyph's nine and one for the shadow under it


def _scaled(src: tuple[str, ...]) -> tuple[str, ...]:
    widths = _HCW if len(src[0]) == 8 else (1, 2)
    out: list[str] = []
    for row, n in zip(src, _HRW):
        out += ["".join(ch * w for ch, w in zip(row, widths))] * n
    return tuple(out)


BLOCKS: dict[str, tuple[str, ...]] = {g: _scaled(src) for g, src in _BIG.items()}

_EMPTY, _INK, _SHADOW = 0, 1, 2


def _pixels(glyph: tuple[str, ...]) -> tuple[tuple[int, ...], ...]:
    """A glyph's pixels with its shadow: one pixel down and one right of every lit one."""
    wd = len(glyph[0])

    def lit(i: int, py: int) -> bool:
        return 0 <= i < wd and 0 <= py < _INK_H and glyph[py][i] == "#"

    return tuple(
        tuple(_INK if lit(i, py) else _SHADOW if lit(i - 1, py - 1) else _EMPTY for i in range(wd + 1))
        for py in range(2 * _BLOCK_ROWS))


_PIX = {g: _pixels(rows) for g, rows in BLOCKS.items()}

_DIGIT_SHADE = 0.55  # how far toward fg1 the foot of a digit goes
_UNIT_SHADE = 0.28   # how far toward the ground the foot of the unit goes


def _ramp(top: str, bottom: str, depth: float) -> list[str]:
    """The colour of each pixel row: ``top`` at the head, ``depth`` of the way to ``bottom`` at the foot."""
    ramp = [mix(top, bottom, depth * py / (_INK_H - 1)) for py in range(_INK_H)]
    return ramp + [""] * 2  # the two pixel rows under a glyph hold shadow only


def _draw_block(buf: Buffer, x: int, y: int, pix: tuple[tuple[int, ...], ...], ramp: list[str]) -> None:
    shadow = C["bg2"]
    put = buf.set
    for cy in range(_BLOCK_ROWS):
        top, bot = pix[2 * cy], pix[2 * cy + 1]
        top_ink, bot_ink = ramp[2 * cy], ramp[2 * cy + 1]
        for cx, (t, b) in enumerate(zip(top, bot)):
            if not (t or b):
                continue
            tc = top_ink if t == _INK else shadow if t else None
            bc = bot_ink if b == _INK else shadow if b else None
            if tc is None:
                put(x + cx, y + cy, "▄", bc)        # the upper half keeps the background
            elif bc is None:
                put(x + cx, y + cy, "▀", tc)
            elif tc == bc:
                put(x + cx, y + cy, "█", tc)
            else:
                put(x + cx, y + cy, "▀", tc, bc)


# ── the line font ──

# The digits, the point and B are LINES of scripts/glyphcheck.py (tests keep the two alike); M is new.
LINES: dict[str, tuple[str, str, str]] = {
    "0": ("┏━┓", "┃ ┃", "┗━┛"), "1": ("╺┓ ", " ┃ ", "╺┻╸"), "2": ("╺━┓", "┏━┛", "┗━╸"), "3": ("╺━┓", " ━┫", "╺━┛"),
    "4": ("╻ ╻", "┗━┫", "  ╹"), "5": ("┏━╸", "┗━┓", "╺━┛"), "6": ("┏━╸", "┣━┓", "┗━┛"), "7": ("╺━┓", "  ┃", "  ╹"),
    "8": ("┏━┓", "┣━┫", "┗━┛"), "9": ("┏━┓", "┗━┫", "╺━┛"), ".": (" ", " ", "•"), "B": ("┳━┓", "┣━┫", "┻━┛"),
    "M": ("┏┳┓", "┃╹┃", "╹ ╹"),
}
_LINE_ROWS = 3


# ── size and drawing ──

def _layout(text: str, font: str) -> tuple[list[tuple[int, str, int]], int]:
    """Where each character goes, as (index in ``text``, character, x offset), and the width of it all.

    A character with no glyph is left out. Line glyphs stand one cell apart. A block glyph is
    followed by the column of its shadow and one empty column; the last shadow counts as width.
    """
    table, gap = (LINES, 1) if font == "lines" else (BLOCKS, 2)
    places = []
    x = 0
    for i, ch in enumerate(text):
        if ch in table:
            places.append((i, ch, x))
            x += len(table[ch][0]) + gap
    return places, max(0, x - 1)


def hero_size(text: str, font: str) -> tuple[int, int]:
    """The cells (w, h) ``draw_hero`` takes for ``text``. The blocks' shadow is counted in."""
    return _layout(text, font)[1], _LINE_ROWS if font == "lines" else _BLOCK_ROWS


def draw_hero(buf: Buffer, x: int, y: int, text: str, font: str, flash: list[float] | None = None) -> int:
    """Draw ``text`` with its top left at (x, y) and return the width used: that of ``hero_size``.

    ``font`` is ``"lines"`` or ``"blocks"``. ``flash`` is a brightness 0..1 per character of
    ``text`` (``DigitFlash.update``): a block digit lights up toward fg0 by that much. The line
    digits are fg0 already, so they stay as they are. A character with no glyph is left out.

    The whole block is claimed, so the water passes behind the number and not through it.
    Cells keep their background wherever a pixel is empty.
    """
    places, w = _layout(text, font)
    if font == "lines":
        buf.claim(x, y, w, _LINE_ROWS)
        for _, ch, dx in places:
            fg = C["accent"] if ch.isalpha() else C["fg0"]
            for r, row in enumerate(LINES[ch]):
                for k, c in enumerate(row):
                    if c != " ":
                        buf.set(x + dx + k, y + r, c, fg)
        return w
    buf.claim(x, y, w, _BLOCK_ROWS)
    for i, ch, dx in places:
        if ch.isalpha():
            ramp = _ramp(C["accent"], C["bg0"], _UNIT_SHADE)
        else:
            lit = min(1.0, max(0.0, flash[i])) if flash and i < len(flash) and ch.isdigit() else 0.0
            ramp = _ramp(C["fg0"], C["fg1"], _DIGIT_SHADE * (1 - lit))
        _draw_block(buf, x + dx, y, _PIX[ch], ramp)
    return w


# ── the one motion: a changed digit brightens ──

FLASH_SECONDS = 0.18


class DigitFlash:
    """Remembers the number last shown and when each of its characters last changed."""

    def __init__(self) -> None:
        self._key: object = None
        self._text: str | None = None
        self._since: list[float] = []

    def update(self, text: str, now: float, key: object = None) -> list[float]:
        """Brightness 0..1 for each character of ``text`` at time ``now`` (seconds).

        A character that differs from the one last shown in its place starts at 1 and eases
        out to 0 over 180 ms. A first number, one of another length, or one under another
        ``key`` (the filters it was counted with) is a new number: it starts still.
        """
        if self._text is None or key != self._key or len(text) != len(self._text):
            self._since = [float("-inf")] * len(text)
        else:
            for i, (new, old) in enumerate(zip(text, self._text)):
                if new != old:
                    self._since[i] = now
        self._key, self._text = key, text
        out = []
        for t0 in self._since:
            p = min(1.0, max(0.0, (now - t0) / FLASH_SECONDS))
            out.append((1.0 - p) ** 3)  # 1 - ease-out cubic
        return out
