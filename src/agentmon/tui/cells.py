"""The cell buffer the whole r6 screen is drawn into, and the two shared drawing helpers.

A ``Buffer`` is a grid of cells (a character, a foreground, a background, bold). Sections
draw into it, the water is drawn afterwards in the cells they left open, and one widget
renders each row as a ``Strip``.

A wide character (CJK, most emoji) takes two cells: its own, and an empty continuation
cell (``ch == ""``) to its right. The two halves are never split: a half that gets
overwritten, or would hang over the right edge, turns into a space.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from typing import NamedTuple

from rich.cells import get_character_cell_size
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip

from .palette import C, mix

_FG = C["fg1"]
_BG = C["bg0"]

# What a cell holds, kept beside the character so writes and the open mask stay cheap.
_SPACE, _GLYPH, _WIDE, _CONT = 0, 1, 2, 3

HB = " ▏▎▍▌▋▊▉█"  # horizontal eighths


class Cell(NamedTuple):
    ch: str = " "
    fg: str = _FG
    bg: str = _BG
    bold: bool = False


_WIDTHS: dict[str, int] = {}


def _cw(ch: str) -> int:
    """Cells one character takes: 0, 1 or 2."""
    w = _WIDTHS.get(ch)
    if w is None:
        w = _WIDTHS[ch] = get_character_cell_size(ch)
    return w


def _clean(s: str) -> str:
    """Text as the grid can hold it: one or two cells per character, nothing of zero width."""
    if s.isascii() and s.isprintable():
        return s
    out = []
    for ch in unicodedata.normalize("NFC", s):
        if ch in "\n\t\r":
            out.append(" ")
        elif _cw(ch):
            out.append(ch)
    return "".join(out)


def _width(s: str) -> int:
    return len(s) if s.isascii() else sum(_cw(ch) for ch in s)


def _clip(s: str, maxw: int) -> str:
    if _width(s) <= maxw:
        return s
    if maxw <= 0:
        return ""
    room = maxw - 1  # the last cell is the ellipsis
    if s.isascii():
        return s[:room] + "…"
    n = used = 0
    for ch in s:
        w = _cw(ch)
        if used + w > room:
            break
        used += w
        n += 1
    return s[:n] + "…"


def truncate(s: str, maxw: int) -> str:
    """``s`` cut to at most ``maxw`` cells, ending in ``…`` when cut. Never splits a wide character."""
    return _clip(_clean(str(s)), maxw)


_STYLES: dict[tuple[str, str, int], Style] = {}
_STYLES_MAX = 20000


def _style(fg: str, bg: str, bold: int) -> Style:
    key = (fg, bg, bold)
    style = _STYLES.get(key)
    if style is None:
        if len(_STYLES) >= _STYLES_MAX:
            _STYLES.clear()
        style = _STYLES[key] = Style(color=fg, bgcolor=bg, bold=True if bold else None)
    return style


class Buffer:
    """A ``cols`` x ``rows`` grid of cells, with claims, click targets and row strips.

    For ``fg`` and ``bg``, ``None`` means: keep the cell's current value.
    Writes outside the grid are ignored.
    """

    def __init__(self, cols: int, rows: int) -> None:
        self.cols = cols
        self.rows = rows
        n = cols * rows
        self._ch: list[str] = [" "] * n
        self._fg: list[str] = [_FG] * n
        self._bg: list[str] = [_BG] * n
        self._bold = bytearray(n)
        self._kind = bytearray(n)
        self._claim = bytearray(n)
        self._hits: list[tuple[int, int, int, int, str]] = []
        self._held: list[list[bool]] | None = None      # the open mask, once an overlay holds it

    # ── writing ──

    def set(self, x: int, y: int, ch: str, fg: str | None = None, bg: str | None = None, bold: bool = False) -> None:
        """Write one character and claim its cell. A wide one also takes the cell to its right."""
        cols = self.cols
        if x < 0 or y < 0 or x >= cols or y >= self.rows:
            return
        i = y * cols + x
        if ch == " ":
            kind = _SPACE
        elif "!" <= ch <= "~":
            kind = _GLYPH
        else:
            w = _cw(ch)
            if w == 2 and x + 1 < cols:
                kind = _WIDE
            elif w == 1:
                kind = _GLYPH
            else:  # zero width, or a wide character with no room for its second half
                ch, kind = " ", _SPACE
        kinds = self._kind
        old = kinds[i]
        if old == _CONT:
            self._blank(i - 1)
        elif old == _WIDE:
            self._blank(i + 1)
        self._store(i, ch, kind, fg, bg, bold)
        if kind == _WIDE:
            if kinds[i + 1] == _WIDE:
                self._blank(i + 2)
            self._store(i + 1, "", _CONT, self._fg[i], self._bg[i], bold)

    def _store(self, i: int, ch: str, kind: int, fg: str | None, bg: str | None, bold: bool) -> None:
        self._ch[i] = ch
        if fg is not None:
            self._fg[i] = fg
        if bg is not None:
            self._bg[i] = bg
        self._bold[i] = 1 if bold else 0
        self._kind[i] = kind
        self._claim[i] = 1

    def _blank(self, i: int) -> None:
        """Turn the orphaned half of a wide character into a space; its colours stay."""
        self._ch[i] = " "
        self._kind[i] = _SPACE

    def put(self, x: int, y: int, s: str, fg: str | None = None, bg: str | None = None, bold: bool = False,
            maxw: int | None = None) -> int:
        """Write text from ``x`` rightwards and return the x after it.

        With ``maxw`` the text takes at most that many cells and ends in ``…`` when cut.
        Wide characters count as 2 cells; spaces are written and claim their cells too.
        """
        s = _clean(str(s))
        if maxw is not None:
            s = _clip(s, maxw)
        return self._write(x, y, s, fg, bg, bold)

    def put_right(self, xr: int, y: int, s: str, fg: str | None = None, bg: str | None = None, bold: bool = False,
                  maxw: int | None = None) -> int:
        """Write text so that it ends in column ``xr`` and return the x where it starts."""
        s = _clean(str(s))
        if maxw is not None:
            s = _clip(s, maxw)
        x = xr - _width(s) + 1
        self._write(x, y, s, fg, bg, bold)
        return x

    def _write(self, x: int, y: int, s: str, fg: str | None, bg: str | None, bold: bool) -> int:
        put = self.set
        if s.isascii():
            for ch in s:
                put(x, y, ch, fg, bg, bold)
                x += 1
        else:
            for ch in s:
                put(x, y, ch, fg, bg, bold)
                x += _cw(ch)
        return x

    def _span(self, x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
        """A rectangle clipped to the grid, as x0, x1, y0, y1 (ends exclusive)."""
        return max(0, x), min(self.cols, x + w), max(0, y), min(self.rows, y + h)

    def fill(self, x: int, y: int, w: int, h: int, bg: str | None) -> None:
        """Clear a rectangle to spaces on ``bg`` and claim it. The foreground stays."""
        x0, x1, y0, y1 = self._span(x, y, w, h)
        n = x1 - x0
        if n <= 0:
            return
        cols, kinds = self.cols, self._kind
        for j in range(y0, y1):
            a = j * cols + x0
            b = a + n
            if kinds[a] == _CONT:
                self._blank(a - 1)
            if kinds[b - 1] == _WIDE:
                self._blank(b)
            self._ch[a:b] = [" "] * n
            if bg is not None:
                self._bg[a:b] = [bg] * n
            self._bold[a:b] = bytes(n)
            kinds[a:b] = bytes(n)
            self._claim[a:b] = b"\x01" * n

    def claim(self, x: int, y: int, w: int, h: int) -> None:
        """Mark a rectangle as a section's own, written or not: the water stays out of it."""
        x0, x1, y0, y1 = self._span(x, y, w, h)
        n = x1 - x0
        if n <= 0:
            return
        cols = self.cols
        for j in range(y0, y1):
            a = j * cols + x0
            self._claim[a:a + n] = b"\x01" * n

    def dim(self, toward: str, t: float) -> None:
        """Blend the colours of every cell toward ``toward`` by ``t``: one even veil, for under an overlay."""
        shade = {c: mix(c, toward, t) for c in {*self._fg, *self._bg}}
        self._fg = [shade[c] for c in self._fg]
        self._bg = [shade[c] for c in self._bg]

    # ── reading ──

    def get(self, x: int, y: int) -> Cell:
        """The cell at (x, y); outside the grid, an empty cell on the ground colour."""
        if x < 0 or y < 0 or x >= self.cols or y >= self.rows:
            return Cell()
        i = y * self.cols + x
        return Cell(self._ch[i], self._fg[i], self._bg[i], bool(self._bold[i]))

    def claimed(self, x: int, y: int) -> bool:
        if x < 0 or y < 0 or x >= self.cols or y >= self.rows:
            return False
        return bool(self._claim[y * self.cols + x])

    def row_text(self, y: int) -> str:
        """The characters of row ``y`` as one string; a wide character counts once."""
        if not 0 <= y < self.rows:
            return ""
        return "".join(self._ch[y * self.cols:(y + 1) * self.cols])

    def changed_rows(self, old: Buffer | None) -> set[int]:
        """The rows that do not look the same as in ``old``: every row, when it is another size or ``None``.

        A row has changed when a character, a colour, a weight or a claim in it has.
        """
        cols, rows = self.cols, self.rows
        if old is None or old.cols != cols or old.rows != rows:
            return set(range(rows))
        out = set()
        for y in range(rows):
            a, b = y * cols, (y + 1) * cols
            if (self._ch[a:b] != old._ch[a:b] or self._fg[a:b] != old._fg[a:b] or self._bg[a:b] != old._bg[a:b]
                    or self._bold[a:b] != old._bold[a:b] or self._claim[a:b] != old._claim[a:b]):
                out.add(y)
        return out

    def open_mask(self) -> list[list[bool]]:
        """``mask[y][x]`` is true where the water may draw.

        A cell is open when nothing claimed it and none of the eight cells around it holds
        a character other than a space.
        """
        if self._held is not None:
            return self._held
        cols, rows = self.cols, self.rows
        lanes = (1 << (8 * cols)) - 1
        # One row as one integer, a byte per cell: shifting by a byte moves it one cell sideways.
        spread = []
        for y in range(rows):
            m = int.from_bytes(self._kind[y * cols:(y + 1) * cols], "little")
            spread.append((m | (m << 8) | (m >> 8)) & lanes)
        mask = []
        for y in range(rows):
            closed = spread[y] | int.from_bytes(self._claim[y * cols:(y + 1) * cols], "little")
            if y:
                closed |= spread[y - 1]
            if y + 1 < rows:
                closed |= spread[y + 1]
            mask.append([b == 0 for b in closed.to_bytes(cols, "little")])
        return mask

    def hold_open(self) -> None:
        """Keep the open mask as it is now: what is drawn from here on lies over the water.

        An overlay calls this before it draws. The cells it writes are claimed, so they show
        the overlay, but the water under and around it stays where it was: the mask the tab
        left is the one ``open_mask`` gives from now on (the same list every time).
        """
        if self._held is None:
            self._held = self.open_mask()

    def same_open(self, other: Buffer | None) -> bool:
        """Whether ``other`` has the same open mask as this buffer, without building either.

        Never yes for two masks that differ. It may say no for two that are the same, as
        when only one of the two holds its mask.
        """
        if other is None or other.cols != self.cols or other.rows != self.rows:
            return False
        if self._held is not None or other._held is not None:
            return self._held == other._held
        return self._kind == other._kind and self._claim == other._claim

    # ── click targets ──

    def hit(self, x: int, y: int, w: int, h: int, action: str) -> None:
        """Register a rectangle that answers a click with ``action``."""
        self._hits.append((x, y, w, h, action))

    def hit_at(self, x: int, y: int) -> str | None:
        """The action under (x, y): the one registered last wins, as it was drawn on top."""
        for hx, hy, w, h, action in reversed(self._hits):
            if hx <= x < hx + w and hy <= y < hy + h:
                return action
        return None

    # ── rendering ──

    def strip(self, y: int, under: Buffer | None = None) -> Strip:
        """Row ``y`` as a Strip: one Segment per run of cells with the same colours and weight.

        With ``under`` (a buffer of the same width), a cell that nothing claimed shows that
        buffer's cell instead: the water behind the data.
        """
        if not 0 <= y < self.rows:
            raise IndexError(f"row {y} is outside a buffer of {self.rows} rows")
        cols = self.cols
        if not cols:
            return Strip([], 0)
        a = y * cols
        b = a + cols
        chs, fgs, bgs, bolds = self._ch[a:b], self._fg[a:b], self._bg[a:b], self._bold[a:b]
        if under is not None and under.cols == cols and y < under.rows:
            claims = self._claim[a:b]
            if 0 in claims:
                uch, ufg, ubg, ubold = under._ch, under._fg, under._bg, under._bold
                for i, taken in enumerate(claims):
                    if not taken:
                        k = a + i
                        chs[i], fgs[i], bgs[i], bolds[i] = uch[k], ufg[k], ubg[k], ubold[k]
        segments = []
        start = 0
        fg, bg, bold = fgs[0], bgs[0], bolds[0]
        for i in range(1, cols):
            if fgs[i] != fg or bgs[i] != bg or bolds[i] != bold:
                segments.append(Segment("".join(chs[start:i]), _style(fg, bg, bold)))
                start = i
                fg, bg, bold = fgs[i], bgs[i], bolds[i]
        segments.append(Segment("".join(chs[start:]), _style(fg, bg, bold)))
        return Strip(segments, cols)


RightNote = str | Sequence[tuple]


def rule(buf: Buffer, x: int, y: int, w: int, title: str, right: RightNote | None = None) -> int:
    """The one section-title style: ``── title ───── right ──``. Returns the x after the title.

    ``right`` is a note in the label colour, or segments ``(text, fg)`` / ``(text, fg, bold)``.
    A title or note too long for the rule is cut with ``…``; neither goes past ``x + w``.
    """
    for i in range(x, x + w):
        buf.set(i, y, "─", C["rule"])
    end = x + 2
    if title and w >= 7:  # ── ␣t␣ ──
        end = buf.put(end, y, " ")
        end = buf.put(end, y, title, C["fg1"], maxw=w - 6)
        end = buf.put(end, y, " ")
    if right:
        segs = [(right, C["fg2"])] if isinstance(right, str) else list(right)
        segs = [(_clean(str(s[0])), *s[1:]) for s in segs]
        stop = x + w - 3                    # the note ends here, then a space and ──
        room = stop - (end + 2 if title else end + 1)
        text = "".join(s[0] for s in segs)
        if _width(text) > room:             # cut as one piece, in the first segment's style
            segs = [(_clip(text, room), *segs[0][1:])]
        length = sum(_width(s[0]) for s in segs)
        if length > 0:
            rx = stop - length
            buf.put(rx - 1, y, " ")
            for s in segs:
                rx = buf.put(rx, y, s[0], s[1], bold=len(s) > 2 and bool(s[2]))
            buf.put(rx, y, " ")
    return end


def hbar(buf: Buffer, x: int, y: int, w: int, frac: float, fg: str, track: str | None = None) -> None:
    """A horizontal bar ``w`` cells long filled to ``frac`` (0..1), its tip drawn in eighths of a cell."""
    total = int(min(1.0, max(0.0, frac)) * w * 8 + 0.5)
    for i in range(w):
        v = min(8, max(0, total - i * 8))
        if v == 8:
            buf.set(x + i, y, "█", fg)
        elif v:
            buf.set(x + i, y, HB[v], fg, track)
        else:
            buf.set(x + i, y, " ", None, track)
