"""The ring: shares of a total as a donut in sub-cell pixels, with its legend.

Hard edges: a pixel belongs to a slice or it does not. Every slice is an annular sector, cut
by the inner radius, the outer radius and two straight gaps; no slice is trimmed to make room
for another. A cell shows one colour on the water, so a ring cell is one slice and the water,
and that sets the gaps:

1. A gap is a straight band of water along the radius between two slices, the same number of
   pixels wide all the way (counted across for a steep gap, down for a flat one).
2. It is as thin as it can be while no cell holds a slice on each side of it, after trying to
   slide it sideways by up to half a pixel: in octants one pixel near upright or level and two
   or three on a diagonal, where a cell (2 x 4 pixels) straddles the cut.
3. A gap within 8.6 degrees of upright or level is drawn exactly upright or level, one pixel
   wide. Over the ring's width the true radius drifts under two thirds of a pixel from that,
   so the step it would have is rounding noise. This is hinting, as in fonts.
4. The longest run of thin slices (each under about 7% of the ring) is centred on 12 o'clock,
   where edges are closest to upright. With no thin slice the ring starts at 12 o'clock.
5. A slice too small to see gets 11.6 degrees: room for two pixels of colour between its gaps
   at mid radius. The legend has the true share.

Two things differ from the mockup's code, and only where it broke its own rules. A gap that
finds no clean width up to four pixels is widened further instead of being left to clip a
slice, and the pixels between a leaning ray and its upright gap are found by angle, not by a
fixed distance (which left a notch at the rim at the far end of the 8.6 degrees). On the 21
rings of the mockup's test sheet the pixels are the same, in every glyph set.

Geometry is in world units, which are octant pixels: half a column by a quarter row. They are
square, so the ring is round in every glyph set; a coarser set only has bigger pixels.

A ring can sweep in (``draw_ring(progress=)``): the raster also keeps, for every pixel, how far
round the clock it lies from 12 o'clock, and a sweep at progress p shows the pixels the hand has
passed. The raster is made once for a set of amounts and kept; a frame of the sweep is a compare
per pixel of the kept cells, never a new raster.

Ported from mockups/v4/r6-fish/index.html: PIE, pieAngles, pieBand, pieSnap, pieSide and
pieRaster (lines 855-953), the hole and the legend from drawPie (966-991), pctStr (830); the
sweep from mockups/v4/r7-motion/index.html (``pieRaster``'s angles and ``ring``, lines 1194-1220).
"""

from __future__ import annotations

import math
from functools import lru_cache

from rich.cells import cell_len

from .cells import Buffer, truncate
from .glyphs import GLYPH_SETS, mosaic_char
from .palette import C

R1, R0 = 24.0, 15.4     # the mockup's radii, for a box 25 cells by 13; other boxes keep the ratio
MIN_DEG = 11.6          # the smallest slice drawn
LEGEND_ROWS = 5         # the legend names this many slices, on every other row

_VIS, _PAD = 2, 2       # pixels of colour a thin slice keeps, and the pixels its gaps take from it
_THIN = 2.2             # a slice under this many minimums is thin: a slanted edge would show its steps
_SNAP = 0.15            # radians (8.6 degrees) from upright or level within which a gap is drawn exactly so
_NEAR = 9.0             # a gap has no say further than this from its ray
_SLIDES = (0, 0.25, -0.25, 0.5, -0.5)   # sideways shifts tried for a gap, in pixels
_WIDEST = 8             # pixels: the widest gap tried, twice a cell's height
_TWO_PI = 2 * math.pi

Item = tuple[str, float, str]   # label, value, colour


def pct_str(frac: float) -> str:
    """A share as text: ``80%``, ``<1%`` for something under one percent, ``100%`` from 99.5."""
    p = frac * 100
    if not p > 0:           # zero, negative, or not a number
        return "0%"
    if p >= 99.5:
        return "100%"
    return "<1%" if p < 1 else f"{int(p + 0.5)}%"


def _amount(v: float | None) -> float:
    """A value as the ring counts it: nothing for zero, a negative, or anything that is no finite number."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if f > 0 and math.isfinite(f) else 0.0


# ── angles ──

def _angles(values: list[float], least: float, rot: float | None) -> tuple[list[tuple[float, float]], float]:
    """``slice_angles`` with the minimum as a share of the circle."""
    n = len(values)
    if not n:
        return [], 0.0 if rot is None else rot
    tot = sum(values)
    sh = [v / tot for v in values] if tot else [1 / n] * n
    least = min(least, 1 / n) if n > 1 else 0.0
    thin = [f < _THIN * least for f in sh]
    # Slices under the minimum are raised to it and the rest pay for that in proportion. If paying
    # takes one of the rest under the minimum, it is raised as well and the others pay again.
    low = [f < least for f in sh]
    while True:
        add = sum(least - f for f, lo in zip(sh, low) if lo)
        big = sum(f for f, lo in zip(sh, low) if not lo) or 1
        out = [least if lo else f - add * f / big for f, lo in zip(sh, low)]
        again = [lo or o < least for lo, o in zip(low, out)]
        if again == low:
            break
        low = again
    if rot is None:
        rot, best = 0.0, 0
        for i in range(n):
            if not thin[i] or thin[i - 1]:      # a run starts at a thin slice that follows one that is not
                continue
            run = 0
            while run < n and thin[(i + run) % n]:
                run += 1
            if best < run < n:
                best = run
                before = sum(out[:i])
                width = sum(out[(i + j) % n] for j in range(run))
                rot = -(before + width / 2) * _TWO_PI
    angles = []
    a = rot
    for f in out:
        angles.append((a, a + f * _TWO_PI))
        a = angles[-1][1]
    return angles, rot


def slice_angles(values: list[float], min_deg: float = MIN_DEG,
                 rot: float | None = None) -> tuple[list[tuple[float, float]], float]:
    """Where each slice starts and ends, and the angle the first one starts at.

    Angles are in radians, clockwise from 12 o'clock; each slice starts where the one before
    ends, and together they are the whole circle (the gaps are cut out of them later).
    A slice under ``min_deg`` is drawn that wide and the others give up the difference in
    proportion. The rotation centres the longest run of thin slices on 12 o'clock; with no
    thin slice it is 0. Give ``rot`` to set it yourself.
    """
    return _angles([_amount(v) for v in values], max(0.0, min_deg) / 360, rot)


# ── gaps ──

class _Band:
    """A gap: the band of water around the ray at clock angle ``phi``.

    ``n`` is the unit normal, pointing clockwise, and ``u`` the ray's direction. The band's
    middle is the line ``p . n == off``; ``nt`` is its width in pixels and ``half`` half of
    that in world units, measured across for a steep band and down for a flat one.
    """

    __slots__ = ("nx", "ny", "ux", "uy", "steep", "off", "nt", "half")

    def __init__(self, phi: float, slide: float, nt: int, wx: float, wy: float) -> None:
        self.nx, self.ny = math.cos(phi), math.sin(phi)
        self.ux, self.uy = self.ny, -self.nx
        self.steep = abs(self.nx) >= abs(self.ny)
        w = wx if self.steep else wy
        self.off = slide * w
        self.nt = nt
        self.half = nt * w / 2

    def side(self, x: float, y: float) -> int:
        """0 in the gap, -1 before it (counter-clockwise), 1 after it; 2 nowhere near it."""
        p = x * self.nx + y * self.ny
        if x * self.ux + y * self.uy <= 0 or abs(p) > _NEAR:
            return 2
        if self.steep:
            d = x - (self.off - y * self.ny) / self.nx
        else:
            d = y - (self.off - x * self.nx) / self.ny
        if abs(d) < self.half - 1e-6:
            return 0
        return 1 if p - self.off > 0 else -1


def _snapped(phi: float, wx: float, wy: float, gx: float, gy: float, mid: float) -> _Band | None:
    """The gap at ``phi`` drawn exactly upright or level, if it is close enough to that.

    One pixel wide, on the pixel column or row the ray crosses at mid radius. ``gx, gy`` is
    the pixel grid's origin as seen from the ring's centre.
    """
    quarter = math.pi / 2
    exact = math.floor(phi / quarter + 0.5) * quarter
    d = phi - exact
    if abs(d) > _SNAP:
        return None
    b = _Band(exact, 0, 1, wx, wy)
    b.nx, b.ny = float(round(b.nx)), float(round(b.ny))
    b.ux, b.uy = b.ny, -b.nx
    axis, w, g = (b.nx, wx, gx) if b.steep else (b.ny, wy, gy)
    at = mid * math.sin(d) * axis
    b.off = (g + (math.floor((at - g) / w) + 0.5) * w) * axis
    return b


# ── pixels ──

# cell column, cell row, pattern, slice, and the sweep: (how far round the clock, that pixel's bit), the first passed first
Cells = tuple[tuple[int, int, int, int, tuple[tuple[float, int], ...]], ...]


def _raster(geo: list[tuple[float, float]], gs: str, cw: int, ch: int, r1: float, r0: float) -> tuple[Cells, tuple[int, ...]]:
    """The ring in a box of ``cw`` x ``ch`` cells, centred: its cells, and each gap's width in pixels."""
    sx, sy = GLYPH_SETS[gs]
    wx, wy = 2 / sx, 4 / sy                 # a pixel in world units
    cx, cy = float(cw), 2.0 * ch            # the centre, from the box's top left
    fw, fh = cw * sx, ch * sy
    n = len(geo)
    hypot = math.hypot

    # The ring itself: a pixel is in when half of 16 samples are inside both radii.
    q4 = 4
    spread = hypot(wx, wy) / 2
    ring: dict[int, tuple[float, float, int]] = {}      # pixel -> its centre as seen from the ring's, its cell
    for y in range(fh):
        py = (y + 0.5) * wy - cy
        for x in range(fw):
            px = (x + 0.5) * wx - cx
            d = hypot(px, py)
            if d < r0 - spread or d > r1 + spread:
                continue
            if not r0 + spread <= d <= r1 - spread:     # on an edge: count
                c = 0
                for j in range(q4):
                    yy = (y + (j + 0.5) / q4) * wy - cy
                    for i in range(q4):
                        if r0 <= hypot((x + (i + 0.5) / q4) * wx - cx, yy) <= r1:
                            c += 1
                if c * 2 < q4 * q4:
                    continue
            ring[y * fw + x] = (px, py, (y // sy) * cw + x // sx)

    def clash(b: _Band) -> bool:
        """Does a cell hold a slice on each side of this gap, or do the two sides touch?"""
        side: dict[int, int] = {}
        seen: dict[int, int] = {}
        for q, (px, py, cell) in ring.items():
            sd = b.side(px, py)
            if sd == 2 or sd == 0:
                continue
            side[q] = sd
            both = seen.get(cell, 0) | (1 if sd < 0 else 2)
            if both == 3:
                return True
            seen[cell] = both
        for q, sd in side.items():
            if (q % fw < fw - 1 and side.get(q + 1) == -sd) or side.get(q + fw) == -sd:
                return True
        return False

    bands: list[_Band] = []
    if n > 1:
        for a0, _ in geo:
            best = _snapped(a0, wx, wy, -cx, -cy, (r0 + r1) / 2)
            if best is not None and clash(best):
                best = None
            if best is None:
                for nt, slide in ((nt, slide) for nt in range(1, _WIDEST + 1) for slide in _SLIDES):
                    b = _Band(a0, slide, nt, wx, wy)
                    if not clash(b):
                        best = b
                        break
            bands.append(best or _Band(a0, 0, _WIDEST, wx, wy))     # nothing clean: the cells below settle it

    # Every ring pixel: its slice by angle, set right against the two gaps beside it, or nothing in a gap.
    owner: dict[int, int] = {}
    start = geo[0][0]
    begins = [a0 - start for a0, _ in geo]
    ends = [a1 - start for _, a1 in geo]
    near = math.pi / 2
    for q, (px, py, _) in ring.items():
        phi = math.atan2(px, -py) - start
        phi -= math.floor(phi / _TWO_PI) * _TWO_PI
        k = 0
        while k < n - 1 and phi >= ends[k]:
            k += 1
        if n > 1:
            b0, b1 = bands[k], bands[(k + 1) % n]
            sa, sb = b0.side(px, py), b1.side(px, py)
            if sa == 0 or sb == 0:
                continue
            # A gap slid sideways, or drawn upright where its ray leans, takes the pixels between it and
            # the ray along with it: they join the slice on their side of the gap. (The quarter turn
            # leaves out the far end of a slice that goes most of the way round.)
            if sa == -1 and phi - begins[k] < near:
                k = (k - 1) % n
            elif sb == 1 and ends[k] - phi < near:
                k = (k + 1) % n
        owner[q] = k

    # Cells. One with two slices cannot happen with the gaps above; if it ever did, the larger part stays.
    cells = []
    for cell_y in range(ch):
        for cell_x in range(cw):
            base = cell_y * sy * fw + cell_x * sx
            held = [owner.get(base + r * fw + c, -1) for r in range(sy) for c in range(sx)]
            keep, count = -1, {}
            for k in held:
                if k >= 0:
                    count[k] = count.get(k, 0) + 1
                    if keep < 0 or count[k] > count[keep]:
                        keep = k
            if keep >= 0:
                bits, sweep = 0, []
                for i, k in enumerate(held):
                    if k == keep:
                        bits |= 1 << i
                        px, py, _ = ring[base + (i // sx) * fw + i % sx]
                        turn = math.atan2(px, -py) / _TWO_PI     # clockwise from 12 o'clock, as a part of the circle
                        sweep.append((turn + 1.0 if turn < 0 else turn, 1 << i))
                cells.append((cell_x, cell_y, bits, keep, tuple(sorted(sweep))))
    return tuple(cells), tuple(b.nt for b in bands)


@lru_cache(maxsize=64)
def _ring(values: tuple[float, ...], gs: str, cw: int, ch: int, rot: float | None,
          radius: float | None, inner: float | None = None) -> tuple[Cells, tuple[int, ...]]:
    """The cells and gap widths of a ring of these amounts (all above zero; none: the bare track)."""
    r1 = float(radius) if radius else float(min(cw, 2 * ch))
    r0 = float(inner) if inner else R0 if r1 == R1 else r1 * R0 / R1
    # two pixels of colour and two of gap at mid radius, and never under the 11.6 degrees
    least = max(MIN_DEG / 360, (_VIS + _PAD) / ((r0 + r1) / 2) / _TWO_PI)
    geo, _ = _angles(list(values), least, rot) if values else ([(0.0, _TWO_PI)], 0.0)
    return _raster(geo, gs, cw, ch, r1, r0)


def _cells(values: list[float], gs: str, cw: int, ch: int, rot: float | None,
           radius: float | None, inner: float | None = None) -> tuple[list[int], Cells, tuple[int, ...]]:
    """The items that get a slice, the ring's cells (their slice counts along those items) and its gaps."""
    if cw <= 0 or ch <= 0:
        return [], (), ()
    amounts = [_amount(v) for v in values]
    index = [i for i, a in enumerate(amounts) if a]
    cells, gaps = _ring(tuple(amounts[i] for i in index), gs, cw, ch, rot, radius if radius and radius > 0 else None,
                        inner if inner and inner > 0 else None)
    return index, cells, gaps


def ring_pixels(values: list[float], gs: str, cells_w: int, cells_h: int, *, rot: float | None = None,
                radius: float | None = None, inner: float | None = None) -> dict[tuple[int, int], int]:
    """Every pixel of the ring and the slice it belongs to, as an index into ``values``.

    The ring is centred in a box of ``cells_w`` x ``cells_h`` cells of glyph set ``gs`` and
    fills it: the outer radius is half the box's shorter side, the inner one keeps the
    mockup's ratio. Pixels are in that set's own grid, from the box's top left. Values of
    zero or less get no slice. With nothing to show, every pixel of the track maps to -1.

    ``rot`` sets the angle of the first slice's start (see ``slice_angles``); ``radius`` sets
    the outer radius in world units (octant pixels) instead of filling the box, and ``inner``
    the inner one instead of keeping the ratio.
    """
    index, cells, _ = _cells(values, gs, cells_w, cells_h, rot, radius, inner)
    sx, sy = GLYPH_SETS[gs]
    out = {}
    for cell_x, cell_y, bits, k, _ in cells:
        who = index[k] if index else -1
        for i in range(sx * sy):
            if bits >> i & 1:
                out[(cell_x * sx + i % sx, cell_y * sy + i // sx)] = who
    return out


def ring_gaps(values: list[float], gs: str, cells_w: int, cells_h: int, *, rot: float | None = None,
              radius: float | None = None) -> list[int]:
    """The width in pixels of the gap before each slice that is drawn; none for a single slice."""
    return list(_cells(values, gs, cells_w, cells_h, rot, radius)[2])


def ring_turns(values: list[float], gs: str, cells_w: int, cells_h: int, *, radius: float | None = None,
               inner: float | None = None) -> dict[tuple[int, int], float]:
    """Every pixel of the ring and how far round the clock it lies: 0 at 12 o'clock, going clockwise up to 1.

    These are what a sweep compares with its progress: ``draw_ring(progress=p)`` shows the pixels
    at ``p`` or under. Pixels are in the glyph set's own grid, as in ``ring_pixels``.
    """
    sx, _ = GLYPH_SETS[gs]
    out = {}
    for cell_x, cell_y, _, _, sweep in _cells(values, gs, cells_w, cells_h, None, radius, inner)[1]:
        for turn, bit in sweep:
            i = bit.bit_length() - 1
            out[(cell_x * sx + i % sx, cell_y * GLYPH_SETS[gs][1] + i // sx)] = turn
    return out


# ── drawing ──

def draw_ring(buf: Buffer, x: int, y: int, w: int, h: int, items: list[Item], gs: str, center: tuple[str, str],
              *, radius: float | None = None, inner: float | None = None,
              progress: float = 1.0) -> list[tuple[int, int, int]]:
    """Draw the ring of ``items`` (label, value, colour) in the box, and ``center`` in its hole.

    Each slice is its item's colour on the background already there. ``center`` is plain
    text: a share in fg0 bold on the box's middle row and a name in fg2 under it, each cut to
    what the hole has room for. With no value above zero the whole track is drawn in bg2.
    The box is claimed, so the water stays out of the hole.

    ``radius`` and ``inner`` set the outer and the inner radius in world units (octant pixels);
    left out, the ring fills the box and keeps the mockup's ratio. ``progress`` is the sweep: at
    0 nothing of the ring is there, at 1 (the default) all of it, and in between the part a hand
    going clockwise from 12 o'clock has passed. The raster is the kept one at every progress;
    the box is claimed and the hole's text is placed as for the whole ring.

    Returns where the hole's text went, as ``(x, y, cells)`` for each line of it: what to fade in
    behind a sweep without touching a cell of the ring.
    """
    if w <= 0 or h <= 0:
        return []
    index, cells, _ = _cells([it[1] for it in items], gs, w, h, None, radius, inner)
    colours = [items[i][2] for i in index] if index else None
    put = buf.set
    if progress >= 1.0:
        for cell_x, cell_y, bits, k, _ in cells:
            put(x + cell_x, y + cell_y, mosaic_char(gs, bits), colours[k] if colours else C["bg2"])
    elif progress > 0.0:
        for cell_x, cell_y, bits, k, sweep in cells:
            if sweep[0][0] > progress:              # the hand has not reached this cell
                continue
            if sweep[-1][0] > progress:             # it is in it: the pixels it has passed
                bits = 0
                for turn, bit in sweep:
                    if turn > progress:
                        break
                    bits |= bit
            put(x + cell_x, y + cell_y, mosaic_char(gs, bits), colours[k] if colours else C["bg2"])
    buf.claim(x, y, w, h)
    said: list[tuple[int, int, int]] = []
    for row, text, fg, bold in ((h // 2, center[0], C["fg0"], True), (h // 2 + 1, center[1], C["fg2"], False)):
        if not text or row >= h:
            continue
        # the hole on this row: the cells between the ring's two sides, less one of air next to each
        taken = [cell[0] for cell in cells if cell[1] == row]
        left = max((cx for cx in taken if 2 * cx + 1 <= w), default=-1)
        right = min((cx for cx in taken if 2 * cx + 1 >= w), default=w)
        s = truncate(text, right - left - 3)
        if s:
            at = x + (w - cell_len(s)) // 2
            buf.put(at, y + row, s, fg, None, bold)
            said.append((at, y + row, cell_len(s)))
    return said


def draw_legend(buf: Buffer, x: int, y: int, w: int, items: list[Item], total: float, *,
                focus: int | None = None) -> None:
    """The ring's legend: for each of the first five items a swatch, its label and its share of ``total``.

    One item every other row from ``y``, ``w`` cells wide, the share ending in the last
    column. The row of ``focus`` is fg0 bold: by default the item with the largest value,
    the one the ring's hole names.
    """
    rows = items[:LEGEND_ROWS]
    if not rows or w <= 0:
        return
    amounts = [_amount(it[1]) for it in items]
    tot = _amount(total) or sum(amounts)
    if focus is None and any(amounts):
        focus = amounts.index(max(amounts))
    for i, (label, _, colour) in enumerate(rows):
        ly = y + i * 2
        on = i == focus
        buf.put(x, ly, "█" * min(2, w), colour)
        if w >= 7:                          # swatch, a space, and up to "100%"
            buf.put_right(x + w - 1, ly, pct_str(amounts[i] / tot if tot else 0), C["fg0"] if on else C["fg2"], None, on)
        if w >= 10:
            buf.put(x + 3, ly, label, C["fg0"] if on else C["fg1"], None, on, maxw=w - 9)
    buf.claim(x, y, w, len(rows) * 2 - 1)
