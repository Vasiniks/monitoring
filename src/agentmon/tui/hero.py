"""The hero: all-time tokens as one big number, the only display numeral on screen.

Two fonts. ``blocks`` is the mockup's: half-block pixels, lit from above, with a shadow.
``lines`` is three rows of heavy box drawing, for terminals whose fonts leave gaps between
block rows (``glyphs.detect_hero_font`` says which). The unit letter is the accent.

The number is an odometer (``draw_odometer``): on its way to a value its last digit's wheel turns
with it and a higher wheel turns while the digits under it wrap, and at rest every digit sits
square. Under the number goes the device strip (``draw_device_strip``): one bar as wide as the
number, a segment per device, which fills in step with the count. A number part of which is
estimated has a small ``≈`` over its top left (``draw_approx``), outside its own cells.

Ported from mockups/v4/r6-fish/index.html: BIG, HCW/HRW and HUGE (lines 697-721),
drawHugeGlyph, digitFlash and drawOdometer (734-765); the turning wheel, the dim leading zeros
and the strip from mockups/v4/r7-motion/index.html (drawHugeGlyph, drawOdometer and drawStrip,
lines 932-972 and 1065-1082).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from itertools import product

from rich.cells import cell_len

from .cells import Buffer
from .motion import REST, Motion
from .palette import C, mix

# ── the text ──

# The mockup's odoFormat: from how many tokens, the unit's size, its letter, the decimals shown.
_BANDS = (
    (10**8, 10**6, "M", 0),      # 912M
    (10**7, 10**6, "M", 1),      # 91.2M
    (0, 10**6, "M", 2),          # 9.12M, 0.45M
)


def _wheels(t: int) -> tuple[int, int, str, int]:
    """``t`` tokens as an odometer reads them: the number in units of its last digit, how many
    digits that takes, the unit's letter and the decimals. 48.71B is ``(4871, 4, "B", 2)``."""
    if t >= 10**9:
        div, unit = (10**9, "B") if t < 10**12 else (10**12, "T")
        dec = 1 if t >= 100 * div else 2      # four figures at most: 48.71B, 115.8B, 1.20T, 500.0T
    else:
        for floor, div, unit, dec in _BANDS:
            if t >= floor:
                break
    units = t * 10**dec // div
    return units, max(len(str(units)), dec + 1), unit, dec


def _wheel_text(units: int, digits: int, unit: str, dec: int) -> str:
    """The odometer's text when it stands at ``units``: every wheel written, zeros too."""
    s = str(units % 10**digits).zfill(digits)
    return f"{s[:-dec]}.{s[-dec:]}{unit}" if dec else s + unit


def hero_text(tokens: int | None) -> str:
    """The number as the hero shows it: at most four figures and a unit, ``48.71B``; ``0`` for nothing.

    Under 100 in its unit two decimals (``9.99B``, ``48.71B``), from 100 one (``115.8B``), and from
    1000B the next unit (``1.20T``). Cut, not rounded, like an odometer: a figure shows only once it
    is reached, so 99.96M is ``99.9M`` and never ``100.0M``.
    """
    t = max(0, int(tokens or 0))
    return _wheel_text(*_wheels(t)) if t else "0"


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
    "T": ("########", "########", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   ", "   ##   "),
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
# A wheel that has not been reached yet (a leading zero while the number counts up): flat, no shadow.
_FLAT = {g: tuple(tuple(_INK if v == _INK else _EMPTY for v in row) for row in pix) for g, pix in _PIX.items()}
_WHEEL_GAP = 3       # pixel rows between a digit and the next one on its wheel
_WHEEL_STEPS = _INK_H + _WHEEL_GAP


@lru_cache(maxsize=256)
def _turned(ch: str, off: int) -> tuple[tuple[int, ...], ...]:
    """The pixels of digit ``ch`` moved ``off`` pixel rows up its wheel, the next digit coming up under it."""
    a, b = BLOCKS[ch], BLOCKS[str((int(ch) + 1) % 10)]
    wd = len(a[0])

    def lit(i: int, py: int) -> bool:
        if not (0 <= i < wd and 0 <= py < _INK_H):
            return False
        r = py + off
        if r < _INK_H:
            return a[r][i] == "#"
        r -= _WHEEL_STEPS
        return r >= 0 and b[r][i] == "#"

    return tuple(
        tuple(_INK if lit(i, py) else _SHADOW if lit(i - 1, py - 1) else _EMPTY for i in range(wd + 1))
        for py in range(2 * _BLOCK_ROWS))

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
    "M": ("┏┳┓", "┃╹┃", "╹ ╹"), "T": ("━┳━", " ┃ ", " ╹ "),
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


APPROX = "≈"        # over the top left of a number part of which is estimated


def draw_approx(buf: Buffer, x: int, y: int) -> None:
    """The mark of a number that is partly estimated, for the number whose top left is (x, y): a small
    ``≈`` in the accent over its first column, on the row above it (the empty row the dashboard keeps
    between the title rule and the number, which is the number's section too).

    Neither font has a glyph for it, and one as wide as a digit would not fit beside the ring. So it
    is one cell outside the number's own: no digit moves for it, the number is as wide and stands
    where it does without it, and the mark is in the same cell in every frame of a count.
    """
    if y < 1:
        return
    buf.set(x, y - 1, APPROX, C["accent"], bold=True)
    buf.claim(x - 1, y - 1, 3, 1)


def draw_hero(buf: Buffer, x: int, y: int, text: str, font: str, flash: list[float] | None = None, *,
              turns: Sequence[float] | None = None, lead: int = 0, approx: bool = False) -> int:
    """Draw ``text`` with its top left at (x, y) and return the width used: that of ``hero_size``.

    ``font`` is ``"lines"`` or ``"blocks"``. ``flash`` is a brightness 0..1 per character of
    ``text`` (``DigitFlash.update``): a block digit lights up toward fg0 by that much. The line
    digits are fg0 already, so they stay as they are. A character with no glyph is left out.

    ``turns`` and ``lead`` are the odometer's (``draw_odometer``). ``turns`` says per character
    how far, 0..1, its wheel has turned toward the next digit: the block digit is drawn that far
    up, with the next one coming up under it. The first ``lead`` characters are wheels the
    number has not reached yet: zeros in bg3, flat.

    ``approx`` says part of the number is estimated: ``draw_approx`` then marks it, on the row
    above the number. The width returned is the number's alone.

    The whole block is claimed, so the water passes behind the number and not through it.
    Cells keep their background wherever a pixel is empty.
    """
    places, w = _layout(text, font)
    if approx:
        draw_approx(buf, x, y)
    if font == "lines":
        buf.claim(x, y, w, _LINE_ROWS)
        for i, ch, dx in places:
            fg = C["bg3"] if i < lead else C["accent"] if ch.isalpha() else C["fg0"]
            for r, row in enumerate(LINES[ch]):
                for k, c in enumerate(row):
                    if c != " ":
                        buf.set(x + dx + k, y + r, c, fg)
        return w
    buf.claim(x, y, w, _BLOCK_ROWS)
    for i, ch, dx in places:
        pix = _PIX[ch]
        if i < lead:
            pix, ramp = _FLAT[ch], [C["bg3"]] * _INK_H + [""] * 2
        elif ch.isalpha():
            ramp = _ramp(C["accent"], C["bg0"], _UNIT_SHADE)
        else:
            lit = min(1.0, max(0.0, flash[i])) if flash and i < len(flash) and ch.isdigit() else 0.0
            ramp = _ramp(C["fg0"], C["fg1"], _DIGIT_SHADE * (1 - lit))
            if turns and i < len(turns) and ch.isdigit():
                off = int(min(1.0, max(0.0, turns[i])) * _WHEEL_STEPS + 0.5)
                if off:
                    pix = _turned(ch, off)
        _draw_block(buf, x + dx, y, pix, ramp)
    return w


def draw_odometer(buf: Buffer, x: int, y: int, tokens: int | None, font: str, flash: list[float] | None = None,
                  motion: Motion = REST, *, approx: bool = False) -> tuple[int, float]:
    """Draw ``tokens`` as the hero's number at (x, y), on its way there if it is; return the width
    used and how much of the number is counted so far, 0..1.

    At rest this is ``draw_hero(hero_text(tokens))`` and 1.0. With ``motion`` the number counts
    up from 0 with the tab's entrance (800 ms after 160, longer at the opening) and rolls to every
    new value after that. On the way the last digit's wheel turns with the value, a higher wheel
    turns during the last unit before the digits under it wrap, and the wheels the count has not
    reached are zeros in bg3. The width is the settled number's all the while: nothing beside it
    moves. A number of another size (``912M`` after ``2.73B``) has other wheels, and is simply there.

    ``approx`` marks a number part of which is estimated (``draw_approx``): the mark is there from the
    first frame, in the same cell in every one, and the number's width and place are the same with it.
    """
    t = max(0, int(tokens or 0))
    text = hero_text(t)
    if not t:
        return draw_hero(buf, x, y, text, font, flash), 1.0
    units, digits, unit, dec = _wheels(t)
    q = motion.roll(("hero", unit, dec, digits), units, 160, 800, keep=True)
    if q == units:
        return draw_hero(buf, x, y, text, font, flash, approx=approx), 1.0
    shown = int(q + 1e-6)
    text = _wheel_text(shown, digits, unit, dec)
    turns, lead, leading = [], 0, True
    wheel = digits                                  # the wheel a character is: digits - 1 down to 0, the last digit
    for ch in text:
        if not ch.isdigit():
            turns.append(0.0)
            continue
        wheel -= 1
        size = 10**wheel
        turn = min(1.0, max(0.0, q % size - (size - 1)))    # the last digit turns all the time; the others as it wraps
        if ch != "0" or wheel <= dec or turn > 0:
            leading = False
        if leading:
            lead = len(turns) + 1
        turns.append(turn)
    return draw_hero(buf, x, y, text, font, flash, turns=turns, lead=lead, approx=approx), min(1.0, max(0.0, q / units))


# ── the device strip ──

Seg = tuple     # (text, fg) or (text, fg, bold)
_STRIP_CHOICE = 4   # up to this many devices, every choice of labels is tried; past it, one length for all


def _labels_fit(x: int, w: int, starts: list[int], labels: list[list[Seg]]) -> list[int] | None:
    """Where each label goes, or ``None`` if they do not all fit in ``w`` cells from ``x``.

    A label starts under its segment, or two cells after the label before it when that one is
    in the way; the last of several ends at the strip's right edge when it can.
    """
    out, free = [], x
    last = len(labels) - 1
    for i, (sx, segs) in enumerate(zip(starts, labels)):
        size = sum(cell_len(s[0]) for s in segs)
        lx = max(free, sx)
        if i == last and i > 0:
            lx = max(free, x + w - size)
        if lx + size > x + w:
            return None
        out.append(lx)
        free = lx + size + 2
    return out


def _strip_labels(x: int, w: int, starts: tuple[int, ...], variants: list[list[list[Seg]]]) -> tuple[list, list[int]]:
    """The label to write for each device, and where: every device's fullest if they fit, else the
    choice that shortens the fewest, the first devices last. Where even the shortest do not all
    fit, the devices there is no room for go without a label."""
    if len(variants) <= _STRIP_CHOICE:
        ranges = [range(len(v)) for v in variants]
        for pick in sorted(product(*ranges), key=lambda c: (sum(c), c)):
            labels = [v[k] for v, k in zip(variants, pick)]
            at = _labels_fit(x, w, list(starts), labels)
            if at is not None:
                return labels, at
    else:
        for k in range(max(map(len, variants))):
            labels = [v[min(k, len(v) - 1)] for v in variants]
            at = _labels_fit(x, w, list(starts), labels)
            if at is not None:
                return labels, at
    labels, at, free = [], [], x
    for sx, v in zip(starts, variants):
        segs = v[-1]
        size = sum(cell_len(s[0]) for s in segs)
        lx = max(free, sx)
        fits = lx + size <= x + w
        labels.append(segs if fits else [])
        at.append(lx)
        free = lx + size + 2 if fits else free
    return labels, at


def draw_device_strip(buf: Buffer, x: int, y: int, w: int, parts: Sequence[dict], frac: float = 1.0) -> int:
    """The device strip: one bar ``w`` cells wide at (x, y) and the devices' names under it; returns the rows used (2).

    ``parts`` are the devices in order, this machine first, each a dict:

    - ``id``: a click on the segment or its label answers ``device:ID``
    - ``amount``: its tokens; the segments share the bar by these, a cell apart, none under one cell
    - ``colour``: the segment's
    - ``labels``: what to write under it, as lists of segments ``(text, fg[, bold])``, the fullest
      first. Every device gets its fullest if they all fit; else as few as possible get a shorter
      one, the first devices last; and where even the shortest do not fit, the devices there is
      no room for go without a label.

    ``frac`` is how much of the number above is counted so far (``draw_odometer``): the bar is lit
    that far from the left, in half cells, and a device's label comes up as its segment starts
    to fill. Both rows are claimed. Parts with no amount get no segment.
    """
    parts = [p for p in parts if (p.get("amount") or 0) > 0]
    n = len(parts)
    if not n or w < 2 * n - 1:
        return 0
    total = sum(p["amount"] for p in parts)
    bw = w - (n - 1)
    lit_to = min(1.0, max(0.0, frac)) * bw * 2
    acc = 0.0
    starts, widths, lits = [], [], []
    for i, p in enumerate(parts):
        a0 = int(acc / total * bw + 0.5)
        acc += p["amount"]
        a1 = int(acc / total * bw + 0.5)
        sx, sw = x + a0 + i, max(1, a1 - a0)
        sw = min(sw, x + w - sx)
        lit = min(sw * 2.0, max(0.0, lit_to - a0 * 2))
        full = int(lit + 0.5)
        for c in range(sw):
            v = min(2, max(0, full - c * 2))
            buf.set(sx + c, y, "▖" if v == 1 else "▄", p["colour"] if v else C["bg2"])
        buf.hit(sx, y, sw, 2, f"device:{p['id']}")
        starts.append(sx)
        widths.append(sw)
        lits.append(lit)
    labels, at = _strip_labels(x, w, tuple(starts), [p["labels"] for p in parts])
    for lx, segs, lit in zip(at, labels, lits):
        ex = lx
        for seg in segs:
            ex = buf.put(ex, y + 1, seg[0], seg[1], bold=len(seg) > 2 and bool(seg[2]))
        buf.fade(lx, y + 1, ex - lx, 1, min(1.0, lit / 6))
    buf.claim(x - 1, y, w + 2, 2)
    return 2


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
