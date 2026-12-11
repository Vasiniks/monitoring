"""The aquarium as cells: draws a ``World`` into the water layer.

Ported from ``mockups/v4/r6-fish/index.html``: the water gradient (``buildWater``, line 1497), the
rasteriser (``rasterBegin/Rect/End``, 1500-1546), ``fishRaster`` with ``planAt`` and ``fin`` (1578-1650),
the ``MINNOW`` and ``BUBBLE`` sprites, ``grassDraw``, and the per-cell owner pass of ``lifeDraw``.

Shapes are stamped as rectangles into a 3 x 3 supersampled buffer and thresholded to the sub-cell pixels
of the glyph set, so the same code draws octants, sextants, quadrants and half blocks. The world keeps
2 x 4 units per cell for every set; ``kx``, ``ky`` turn a unit into a pixel.

What is drawn is a sprite: the cells a shape covers, each with the pattern of its lit pixels. A shape is
placed on whole world units, so a sprite depends only on the shape and on where in its cell it starts
(2 x 4 places), and is kept in a ``SpriteCache``. A fish's pose is rounded to steps for that: 16 tail
phases a beat, 32 yaws around a turn, and a few steps of tail swing, pitch and length.

Per cell, the nearest thing takes the foreground; the water is the background, or the next thing behind
when the two fill the cell between them. Only the cells that differ from the frame before are written,
and ``draw_water`` returns their rows.

A frame is drawn 15 times a second, so it makes as few containers as it can: what lies in a cell is one
integer, the two cell tables swap from frame to frame, and the lists a shape is stamped with are kept.

At the opening the tank fills from the bottom (r7, the mockup's ``ambient``): ``fill`` is the level, 0 an
empty tank and 1 a full one. The surface stands in one row, an eighth of a row at a time. Above it is bare
ground, and fish, grass and bubbles show only below it. While the level moves every row is drawn again;
a full tank is drawn as it was before there was a level.
"""

from __future__ import annotations

import math
from functools import lru_cache
from weakref import WeakKeyDictionary

from ..cells import Buffer
from ..glyphs import GLYPH_SETS, mosaic_char
from ..palette import C, mix
from .sim import PLANS, UC, World

SSN = 3                 # samples per pixel, each way; a pixel is on from 4 of its 9, so a one-pixel line never drops out
CAM = 0.4               # the view's tilt: what swings toward the viewer also sinks a little
PHASES = 16             # tail phases a beat; the paired fins go at half the pace, so a sprite has 32
YAWS = 32               # yaw steps around: 0 faces right, 16 left, 8 and 24 are the short view of a turn
GRASS_FPS = 5           # the grass sways slowly: its tufts are drawn again this often, not all on one frame

# The school: two tail frames and a head-on frame for the turn. Far, then near (a forked tail and an eye).
MINNOW = [
    {"a": ["#..###.", ".######", "#..###."], "b": ["...###.", "#######", "...###."], "t": [".#.", "###", ".#."]},
    {"a": ["#...###..", "##.###.#.", ".########", "##.#####.", "#...###.."],
     "b": ["....###..", "#..###.#.", "#########", "#..#####.", "....###.."], "t": [".#.", "###", "###", "###", ".#."]},
]
BUBBLE = [["#"], [".#.", "#.#", ".#."], [".##.", "#..#", "#..#", ".##."]]
SURFACE = " ▁▂▃▄▅▆▇█"   # the water's surface in its row: this many eighths of the row are under water
SURFACE_TEXT = 4        # from this many eighths the data standing in the surface row stands in water

_floor, _ceil, _sin, _cos, _sqrt = math.floor, math.ceil, math.sin, math.cos, math.sqrt
_PI = math.pi

Sprite = tuple[tuple[tuple[int, int, int, int], ...], int]
"""``(cells, total)``: per cell ``(x, y, bits, n)``, in cells from the one the shape is placed in, ``bits``
the pattern of its lit pixels and ``n`` how many; ``total`` is the pixels of the whole shape."""


def _smooth(p: float) -> float:
    return p * p * (3 - 2 * p)


@lru_cache(maxsize=64)
def _ground(rows: int, step: int) -> tuple[str, ...]:
    out = []
    for y in range(rows):
        p = min(1.0, max(0.0, (y - 2) / max(1, rows - 8)))
        out.append(mix(mix(C["water"], C["bg0"], _smooth(p)), C["bg0"], step / 100))
    return tuple(out)


def surface(rows: int, fill: float) -> tuple[int, int] | None:
    """Where the water stands in a tank of ``rows`` rows filled to ``fill`` (0..1): the row its surface
    is in, and how many eighths of that row are under water. ``None`` for a full tank.

    The water rises from the key bar's row to the row under the two bars. A screen too short to have
    water between them is full."""
    if fill >= 1.0 or rows < 4:
        return None
    level = 2 + (1.0 - max(0.0, fill)) * (rows - 3)
    row = _floor(level)
    return row, _floor((1.0 - (level - row)) * 8 + 0.5)


def ground_colors(rows: int, dim: float = 0.0, fill: float = 1.0) -> list[str]:
    """The water's colour in each of ``rows`` rows: the water token under the top bars, the ground colour
    toward the bottom. ``dim`` sinks it toward the ground, as open help does to everything under it.

    With ``fill`` under 1 (the tank filling at the opening) the rows above the surface are bare ground,
    and so is the surface's row until half of it is under water."""
    out = list(_ground(rows, int(min(1.0, max(0.0, dim)) * 100 + 0.5)))
    at = surface(rows, fill)
    if at is not None:
        bare = min(rows, at[0] + (0 if at[1] >= SURFACE_TEXT else 1))
        out[:bare] = [C["bg0"]] * bare
    return out


# ── sprites ──

class SpriteCache:
    """Sprites by key. A fish's key is ``(plan, length, phase, yaw, swing, pitch, ox, oy, gs)``: the yaw
    step holds both the facing and how far through the squash of a turn it is. Emptied when full."""

    def __init__(self, limit: int = 1500) -> None:
        self.limit = limit
        self._d: dict[tuple, Sprite] = {}

    def __len__(self) -> int:
        return len(self._d)

    def get(self, key: tuple) -> Sprite | None:
        return self._d.get(key)

    def put(self, key: tuple, sprite: Sprite) -> Sprite:
        if len(self._d) >= self.limit:
            self._d.clear()
        self._d[key] = sprite
        return sprite


SPRITES = SpriteCache()
"""The cache ``draw_water`` uses."""


@lru_cache(maxsize=None)
def _cell_tables(gs: str) -> tuple[dict[int, int], ...]:
    """Per pixel column of a cell: a column's pixels in that cell (a bit every ``SSN``) -> the cell's bits."""
    sx, sy = GLYPH_SETS[gs]
    tables = []
    for c in range(sx):
        table = {}
        for p in range(1, 1 << sy):
            key = sum(1 << (SSN * r) for r in range(sy) if p >> r & 1)
            table[key] = sum(1 << (r * sx + c) for r in range(sy) if p >> r & 1)
        tables.append(table)
    return tuple(tables)


class _Raster:
    """The supersampled buffer of one shape, over whole cells around a box of world units.

    A column of samples is one integer, a bit per sample down it: a fish is built of upright slices, and
    one slice is a few integers.
    """

    __slots__ = ("gs", "sx", "sy", "cx0", "cy0", "ox", "oy", "kxs", "kys", "pw", "ph", "W", "H", "cols")

    def __init__(self, gs: str, x0: float, y0: float, x1: float, y1: float) -> None:
        self.gs = gs
        sx, sy = self.sx, self.sy = GLYPH_SETS[gs]
        self.cx0, self.cy0 = _floor(x0 / 2) - 1, _floor(y0 / 4) - 1
        self.pw = (_ceil(x1 / 2) + 1 - self.cx0) * sx
        self.ph = (_ceil(y1 / 4) + 1 - self.cy0) * sy
        self.kxs, self.kys = sx / 2 * SSN, sy / 4 * SSN         # world units -> samples
        self.ox, self.oy = self.cx0 * sx * SSN + 0.5, self.cy0 * sy * SSN + 0.5
        self.W, self.H = self.pw * SSN, self.ph * SSN
        self.cols = [0] * self.W

    def xspan(self, x0: float, x1: float) -> tuple[int, int]:
        """The sample columns whose centres lie in x0..x1: first and last (none when last < first)."""
        a, b = _ceil(x0 * self.kxs - self.ox), _floor(x1 * self.kxs - self.ox)
        return (a if a > 0 else 0), (b if b < self.W else self.W - 1)

    def vmask(self, y0: float, y1: float) -> int:
        """The samples of a column whose centres lie in y0..y1, as bits."""
        c, d = _ceil(y0 * self.kys - self.oy), _floor(y1 * self.kys - self.oy)
        if c < 0:
            c = 0
        if d >= self.H:
            d = self.H - 1
        return ((1 << (d - c + 1)) - 1) << c if d >= c else 0

    def rect(self, x0: float, y0: float, x1: float, y1: float) -> None:
        a, b = self.xspan(x0, x1)
        if b < a:
            return
        vm = self.vmask(y0, y1)
        if vm:
            cols = self.cols
            for i in range(a, b + 1):
                cols[i] |= vm

    def finish(self, holes: list[tuple[float, float]] | None = None) -> Sprite:
        """Threshold to pixels, punch out the ``holes`` (world points, each only where it lies inside the
        shape), and gather the pixels by cell."""
        sx, sy, cols = self.sx, self.sy, self.cols
        m = ((1 << (SSN * self.ph)) - 1) // 7                   # a bit every third: a pixel's first sample
        on = []
        for x in range(0, self.W, SSN):                         # a pixel is on from 4 of its 9 samples
            a, b, c = cols[x], cols[x + 1], cols[x + 2]
            if not (a or b or c):
                on.append(0)
                continue
            a0, a1, a2 = a & m, (a >> 1) & m, (a >> 2) & m
            sa, ca = a0 ^ a1 ^ a2, (a0 & a1) | (a2 & (a0 ^ a1))
            a0, a1, a2 = b & m, (b >> 1) & m, (b >> 2) & m
            sb, cb = a0 ^ a1 ^ a2, (a0 & a1) | (a2 & (a0 ^ a1))
            a0, a1, a2 = c & m, (c >> 1) & m, (c >> 2) & m
            sc, cc = a0 ^ a1 ^ a2, (a0 & a1) | (a2 & (a0 ^ a1))
            # ones + 2 * twos per column; 4 or more: two columns with a two, or one with a carry of the ones
            on.append(((ca & cb) | (cc & (ca ^ cb))) | (((sa & sb) | (sc & (sa ^ sb))) & (ca ^ cb ^ cc)))
        if holes:
            kx, ky, px0, py0, pw, ph = sx / 2, sy / 4, self.cx0 * sx, self.cy0 * sy, self.pw, self.ph
            punch = []
            for hx, hy in holes:
                ex, ey = _floor(hx * kx) - px0, _floor(hy * ky) - py0
                if 0 < ex < pw - 1 and 0 < ey < ph - 1:
                    bit = 1 << (SSN * ey)
                    if on[ex] & bit and on[ex - 1] & bit and on[ex + 1] & bit and on[ex] & (bit >> SSN) and on[ex] & (bit << SSN):
                        punch.append((ex, bit))
            for ex, bit in punch:
                on[ex] &= ~bit
        tables, span = _cell_tables(self.gs), SSN * sy
        rmask = (1 << span) - 1
        acc: dict[tuple[int, int], int] = {}
        for x, v in enumerate(on):
            if not v:
                continue
            i, table = x // sx, tables[x % sx]
            j = ((v & -v).bit_length() - 1) // span
            v >>= j * span
            while v:
                p = v & rmask
                if p:
                    acc[j, i] = acc.get((j, i), 0) | table[p]
                v >>= span
                j += 1
        cx0, cy0 = self.cx0, self.cy0
        cells = tuple((cx0 + i, cy0 + j, bits, bits.bit_count()) for (j, i), bits in sorted(acc.items()))
        return cells, sum(c[3] for c in cells)


def shape_sprite(cache: SpriteCache, name: tuple, rows: list[str], flip: bool, ox: int, oy: int, gs: str) -> Sprite:
    """Rows of ``#``, a world unit each, the top left ``(ox, oy)`` units into its cell. ``flip`` mirrors it."""
    key = (name, flip, ox, oy, gs)
    sprite = cache.get(key)
    if sprite is None:
        w, h = len(rows[0]), len(rows)
        r = _Raster(gs, ox, oy, ox + w, oy + h)
        for j, row in enumerate(rows):
            for i in range(w):
                if row[w - 1 - i if flip else i] == "#":
                    r.rect(ox + i, oy + j, ox + i + 1, oy + j + 1)
        sprite = cache.put(key, r.finish())
    return sprite


# ── a fish ──
# A body plan is fractions of the body length. The fish is built along its spine: the body turns as one
# piece (the yaw), with the swimming wave on top. What we see of its length is the cosine of the yaw, so a
# fish turning around narrows to a short view and widens again facing the other way, its fins and tail
# folding flat on the way through.

FIN_A, FIN_B = 0.35, 1.05       # a fin: a steep leading edge, then a long slope back
FIN_N = (FIN_A / (FIN_A + FIN_B)) ** FIN_A * (FIN_B / (FIN_A + FIN_B)) ** FIN_B


def fin(u: float, f: list[float] | None) -> float:
    """The height of a fin ``[from, to, height]`` at ``u`` of the way down the body."""
    if not f or u <= f[0] or u >= f[1]:
        return 0.0
    s = (u - f[0]) / (f[1] - f[0])
    return f[2] * s ** FIN_A * (1 - s) ** FIN_B / FIN_N


def plan_at(p: dict, u: float) -> tuple[float, float, float, float, float, float, float]:
    """A body plan at ``u`` (0 the nose, 1 the tail's end): back, belly, dorsal, anal and pelvic fin, and
    the inner and outer edge of the tail fin. All in body lengths."""
    ub = p["ub"]
    if u <= ub:
        if u < p["pk"]:
            t = 1 - u / p["pk"]
            sh = (1 - t * t) ** p["nose"]
        else:
            sh = max(0.0, _cos((u - p["pk"]) / (ub - p["pk"]) * _PI / 2)) ** 1.25
        ped = p["ped"]
        top, bot, tin, tout = ped + (p["ht"] - ped) * sh, ped + (p["hb"] - ped) * sh, 0.0, 0.0
    else:
        t, tail = (u - ub) / (1 - ub), p["tail"]
        f0 = 1 - tail[1]
        top = bot = 0.0
        tout = p["ped"] + (tail[0] - p["ped"]) * t ** tail[2]
        tin = 0.0 if t <= f0 else tail[0] * tail[3] * (t - f0) / (1 - f0)
    return top, bot, fin(u, p["dors"]), fin(u, p["anal"]), fin(u, p["pelv"]), tin, tout


@lru_cache(maxsize=512)
def _profile(plan: str, n: int) -> tuple:
    p = PLANS[plan]
    return tuple(plan_at(p, i / n) for i in range(n + 1))


def fish_sprite(cache: SpriteCache, plan: str, length: float, phase: int, yaw: int, swing: int, pitch: int,
                ox: int, oy: int, gs: str) -> Sprite:
    """A fish of body plan ``plan``, ``length`` units long, the point ``UC`` down its spine ``(ox, oy)``
    units into its cell.

    The pose in steps: ``phase`` of the tail beat (``PHASES`` a beat, 0..31 with the paired fins),
    ``yaw`` (``YAWS`` around: 0 faces right, 16 left), ``swing`` of the tail in tenths, ``pitch`` in
    twentieths of a radian. The eye and the edge of the gill cover are holes, so they work in one colour.
    """
    key = (plan, length, phase, yaw, swing, pitch, ox, oy, gs)
    sprite = cache.get(key)
    if sprite is not None:
        return sprite
    P, L = PLANS[plan], length
    ph, amp, phi = phase * 2 * _PI / PHASES, swing / 10, pitch / 20
    n = min(150, max(12, _ceil(L * 1.7)))
    ds = L / n
    psi0 = yaw * 2 * _PI / YAWS
    c = _cos(psi0)
    if abs(c) < 0.3:    # never end-on: at its narrowest it is still a short fish with a tail, then it flips
        psi0 = math.acos(-0.3 if c < 0 else 0.3) * (-1 if _sin(psi0) < 0 else 1)
    a_h = abs(_cos(psi0))
    s_h, fold, tfold = _sqrt(max(0.0, 1 - a_h * a_h)), 0.25 + 0.75 * a_h, 0.4 + 0.6 * a_h
    spx, spz, spc = [], [], []
    x = z = 0.0
    for i in range(n + 1):
        u = i / n
        w = amp * a_h * (0.1 + 0.9 * u * u) * _sin(ph - 5.0 * u)
        c = _cos(psi0 + w)
        spc.append(c)
        spx.append(x)
        spz.append(z)
        x += c * ds
        z += _sin(w) * ds
    ic = _floor(UC * n + 0.5)
    x0, z0, sp, cp = spx[ic], spz[ic], _sin(phi), _cos(phi)
    ext = L * 0.75 + 3
    r = _Raster(gs, ox - ext, oy - L * 0.6 - 3, ox + ext, oy + L * 0.6 + 3)
    cols, xspan, vmask = r.cols, r.xspan, r.vmask
    flick = 0.55 + 0.45 * _sin(ph * 0.5 + 1)    # the paired fins open and close at half the tail's pace
    ub, rise = P["ub"], sp * L * a_h
    for i, (top, bot, dor, ana, pel, tin, tout) in enumerate(_profile(plan, n)):
        u = i / n
        wx, wy = ox + (x0 - spx[i]) * cp, oy + rise * (UC - u) + CAM * (spz[i] - z0)
        hw = abs(spc[i]) * ds / 2 + 0.2
        a, b = xspan(wx - hw, wx + hw)
        if b < a:
            continue
        if u <= ub:
            top, bot = top * L, bot * L
            vm = vmask(wy - top, wy + bot)
            if dor > 0:
                vm |= vmask(wy - top - dor * L * fold, wy - top + 0.3)
            low = max(ana, pel * flick) * fold
            if low > 0:
                vm |= vmask(wy + bot - 0.3, wy + bot + low * L)
        else:
            tin, tout = tin * L * tfold, tout * L * tfold
            vm = vmask(wy - tout, wy + tout) if tin <= 0.01 else vmask(wy - tout, wy - tin) | vmask(wy + tin, wy + tout)
        if vm:
            for k in range(a, b + 1):
                cols[k] |= vm
    if s_h > 0.2:       # the front of the body: a slim upright lens, as wide as the body is thick
        i = _floor(P["pk"] * n + 0.5)
        top, bot = P["ht"] * L, P["hb"] * L
        wx, wy = ox + (x0 - spx[i]) * cp, oy + rise * (UC - P["pk"]) + CAM * (spz[i] - z0)
        hh, yc = (top + bot) / 2, wy + (bot - top) / 2
        hwid, v = s_h * 0.44 * hh, -hh + 0.25
        while v < hh:
            w = hwid * _sqrt(max(0.0, 1 - (v / hh) * (v / hh))) + 0.15
            r.rect(wx - w, yc + v - 0.25, wx + w, yc + v + 0.25)
            v += 0.5
    holes: list[tuple[float, float]] = []
    eu = P["eye"][0]
    if GLYPH_SETS[gs][1] >= 3 and abs(spc[_floor(eu * n + 0.5)]) > 0.6:
        def at(u: float, v: float) -> None:
            i = _floor(u * n + 0.5)
            holes.append((ox + (x0 - spx[i]) * cp, oy + rise * (UC - u) + CAM * (spz[i] - z0) + v * L))

        if L >= 12:
            at(eu, -plan_at(P, eu)[0] * (0.1 if L < 18 else P["eye"][1]))
        if L >= 20:
            ug = eu + 0.1
            g_top, g_bot = plan_at(P, ug)[:2]
            v = -g_top * 0.5
            while v <= g_bot * 0.62:
                at(ug + 0.035 * (1 - (v / g_bot) ** 2), v)
                v += 0.8 / L
    return cache.put(key, r.finish(holes))


# ── the frame ──

_CLASS: dict[str, dict[int, int]] = {}      # token colour -> strength in 40ths -> a number; things of one class merge
_CLASSES: list[tuple[str, int]] = []


def _class(color: str, a40: int) -> int:
    by = _CLASS.get(color)
    if by is None:
        by = _CLASS[color] = {}
    n = by.get(a40)
    if n is None:
        n = by[a40] = len(_CLASSES)
        _CLASSES.append((color, a40))
    return n


@lru_cache(maxsize=None)
def _chars(gs: str) -> tuple[str, ...]:
    sx, sy = GLYPH_SETS[gs]
    return tuple(mosaic_char(gs, b) for b in range(1 << (sx * sy)))


def _depth(f) -> float:
    return -f.z


_FRAMES = ("a", "b", "t")
_SHAPES = 2 * 3 * 2 * 8 + 3 * 8     # the school: far or near, three frames, two ways, 2 x 4 places; then the bubbles
_OUTS_MAX = 60000


class _Painter:
    """What ``draw_water`` keeps for one water buffer between frames.

    What lies in a cell is a code, ``class << 8 | bits``: one thing's class and the pixels it lights.
    A cell holding several things, far to near, is a tuple of codes. ``top`` is filled by stamping and
    becomes ``prev`` for the next frame; the two tables swap, so a frame makes neither.
    """

    def __init__(self) -> None:
        self.key: tuple | None = None
        self.gs = ""
        self.cols = self.rows = 0
        self.lit: tuple[str, ...] = ()              # the water per row, and the same under the dimming
        self.ground: tuple[str, ...] = ()
        self.dim = 0.0
        self.chars: tuple[str, ...] = ()
        self.shades: dict[int, str] = {}            # class * rows + row -> its colour there
        self.outs: dict[int, tuple[str, str, str]] = {}     # code * rows + row -> what such a cell shows
        self.prev: dict[int, int | tuple] = {}      # cell -> what lay in it on the frame before
        self.top: dict[int, int | tuple] = {}       # the same for the frame being drawn
        self.hit_k: list[int] = []                  # the cells and pixels of the shape being stamped
        self.hit_b: list[int] = []
        self.mask: list | None = None
        self.open = b""
        self.opn = b""
        self.shapes: list[Sprite | None] = [None] * _SHAPES
        self.grass_of: list | None = None
        self.grass: list[list] = []                 # per tuft: [beat, base, sprite]
        self.inked = -1                             # the row that holds the surface's ink, while the tank fills

    def draw(self, buf: Buffer, world: World, open_mask: list[list[bool]], gs: str, dim: float,
             fill: float = 1.0) -> set[int]:
        cols, rows = buf.cols, buf.rows
        step = int(min(1.0, max(0.0, dim)) * 100 + 0.5)
        level = None if fill >= 1.0 else surface(rows, fill)
        changed: set[int] = set()
        if self.key != (cols, rows, gs, step, level):
            if self.key is None or self.key[:4] != (cols, rows, gs, step):
                self.gs, self.cols, self.rows = gs, cols, rows
                self.lit, self.dim = _ground(rows, 0), step / 100
                self.chars = _chars(gs)
                self.shades, self.grass_of = {}, None
                self.shapes = [None] * _SHAPES
            self.key = (cols, rows, gs, step, level)
            self.ground = _ground(rows, step)
            self.outs = {}                          # they hold a row's ground
            self.prev.clear()
            if level is not None:
                self.ground = self._fill_ground(level)
            for y in range(rows):
                buf.fill(0, y, cols, 1, self.ground[y])
            if 0 <= self.inked < rows:              # a fill keeps the ink: empty water is one run of one style
                blank, bg, put = C["fg1"], self.ground[self.inked], buf.set
                for x in range(cols):
                    put(x, self.inked, " ", blank, bg)
            self.inked = -1
            if level is not None:
                self._surface(buf, level)
            changed = set(range(rows))
        if open_mask is not self.mask:
            self.mask = open_mask
            self.open = b"".join(bytes(row) for row in open_mask)
        self.opn = self.open if cols and len(self.open) == cols * rows else bytes(cols * rows)
        if level is not None:                       # nothing lives in the surface's row or above it
            dry = min(len(self.opn), (level[0] + 1) * cols)
            self.opn = bytes(dry) + self.opn[dry:]

        W, H, t = world.w, world.h, world.t
        cache, shapes, stamp = SPRITES, self.shapes, self._stamp
        # far to near: the grass, the school, the bubbles, the fish
        self._grass(world, gs)
        for flock in world.flocks:
            near = 1 if flock.near else 0
            frames = MINNOW[near]
            alpha, color = (0.82 if near else 0.5), world.color
            w, h, wt = len(frames["a"][0]), len(frames["a"]), len(frames["t"][0])
            for a in flock.members:
                if 0.3 < a.flip < 0.7:
                    fr, fw = 2, wt
                else:
                    fr, fw = (0 if _sin(a.ph) > 0 else 1), w
                x, y = _floor(a.x - fw / 2 + 0.5), _floor(a.y - h / 2 + 0.5)
                if x > W or y > H or x + fw < 0 or y + h < 0:
                    continue
                flip = a.face < 0
                ox, oy = x % 2, y % 4
                i = (((near * 3 + fr) * 2 + flip) * 4 + oy) * 2 + ox
                sprite = shapes[i]
                if sprite is None:
                    name = _FRAMES[fr]
                    sprite = shapes[i] = shape_sprite(cache, ("near" if near else "far", name), frames[name], flip, ox, oy, gs)
                stamp(sprite, x // 2, y // 4, color, alpha, 0.8, 1.0)
        for b in world.bubbles:
            rows_ = BUBBLE[b.s]
            w, h = len(rows_[0]), len(rows_)
            x, y = _floor(b.x - w / 2 + 0.5), _floor(b.y - h / 2 + 0.5)
            if x > W or y > H or x + w < 0 or y + h < 0:
                continue
            ox, oy = x % 2, y % 4
            i = 96 + (b.s * 4 + oy) * 2 + ox
            sprite = shapes[i]
            if sprite is None:
                sprite = shapes[i] = shape_sprite(cache, ("bubble", b.s), rows_, False, ox, oy, gs)
            fade = min(1.0, max(0.0, (1 - (t - b.t0) / b.life) / 0.4))
            stamp(sprite, x // 2, y // 4, world.bubble_color, (0.5 + 0.12 * b.s) * _smooth(fade), 0.8, 1.0)
        for f in sorted(world.fish, key=_depth):
            L = _floor(f.draw_length * 2 + 0.5) / 2
            ext = L * 0.75 + 3
            if f.x + ext < 0 or f.x - ext > W or f.y + ext < 0 or f.y - ext > H:
                continue
            x, y = _floor(f.x + 0.5), _floor(f.y + 0.5)
            sprite = fish_sprite(cache, f.plan_name, L, int(f.ph * PHASES / (2 * _PI)) % (2 * PHASES),
                                 _floor(f.psi_h * YAWS / (2 * _PI) + 0.5) % YAWS, _floor(f.amp * 10 + 0.5),
                                 _floor(f.phi * 20 + 0.5), x % 2, y % 4, gs)
            stamp(sprite, x // 2, y // 4, f.color, 0.96 - 0.3 * f.z, 0.12, 0.36)

        # Cells. Only those that hold something else than on the frame before are looked at, and only
        # those that show something else are written. What is left in ``prev`` after that is gone.
        prev, top, outs, out_of, put = self.prev, self.top, self.outs, self._out, buf.set
        for k, lay in top.items():
            old = prev.pop(k, None)
            if old == lay:
                continue
            y = k // cols
            out = outs.get(lay * rows + y) if lay.__class__ is int else None
            if out is None:
                out = out_of(lay, y)
            if old is not None:
                was = outs.get(old * rows + y) if old.__class__ is int else None
                if (was if was is not None else out_of(old, y)) == out:
                    continue
            put(k - y * cols, y, out[0], out[1], out[2])
            changed.add(y)
        if prev:
            ground, blank = self.ground, C["fg1"]   # an emptied cell is as a fresh buffer has it, so a row of
            for k in prev:                          # empty water stays one run of one style
                y = k // cols
                put(k - y * cols, y, " ", blank, ground[y])
                changed.add(y)
            prev.clear()
        self.prev, self.top = top, prev
        return changed

    def _fill_ground(self, level: tuple[int, int]) -> tuple[str, ...]:
        """The ground while the tank fills: bare above the surface, and in its row until all of it is under water."""
        row, eighths = level
        bare = min(self.rows, row + (0 if eighths >= 8 and 2 <= row < self.rows - 1 else 1))
        return (C["bg0"],) * bare + self.ground[bare:]

    def _surface(self, buf: Buffer, level: tuple[int, int]) -> None:
        """The surface: its row filled from below by eighths, in a colour just lighter than the water there."""
        row, eighths = level
        if not 0 < eighths < 8 or not 2 <= row < self.rows - 1:
            return
        ink = mix(self.lit[row], C["fish"], 0.1)
        if self.dim:
            ink = mix(ink, C["bg0"], self.dim)
        ch, put = SURFACE[eighths], buf.set
        for x in range(self.cols):
            put(x, row, ch, ink, C["bg0"])
        self.inked = row

    def _stamp(self, sprite: Sprite, ax: int, ay: int, color: str, alpha: float, lo: float, hi: float) -> None:
        """Lay a shape over what is in ``top``, its sprite placed in cell (ax, ay).

        A shape that is mostly behind the data would show as a stray sliver, so it fades instead: gone
        when only ``lo`` of it is in open water, full from ``hi``.
        """
        cols, rows, opn, hk, hb = self.cols, self.rows, self.opn, self.hit_k, self.hit_b
        vis = 0
        for dx, dy, bits, n in sprite[0]:
            x = ax + dx
            if 0 <= x < cols:
                y = ay + dy
                if 0 <= y < rows:
                    k = y * cols + x
                    if opn[k]:
                        vis += n
                        hk.append(k)
                        hb.append(bits)
        if not vis:
            return
        s = (vis / sprite[1] - lo) / (hi - lo)
        s = 1.0 if s >= 1 else _smooth(s) if s > 0 else 0.0
        a40 = int(alpha * s * 40 + 0.5)
        if s > 0.02 and a40 > 0:
            base, top = _class(color, a40) << 8, self.top
            for k, bits in zip(hk, hb):
                cur = top.get(k)
                if cur is None:
                    top[k] = base | bits
                elif cur.__class__ is int:
                    top[k] = (cur, base | bits)
                else:
                    top[k] = cur + (base | bits,)
        hk.clear()
        hb.clear()

    def _out(self, lay: int | tuple, y: int) -> tuple[str, str, str]:
        """What a cell in row ``y`` shows for what lies in it: the character, the foreground, the background.

        The nearest thing is the foreground, with everything of its class. If the rest of the cell is
        all one other thing, that is the background; otherwise the water is.
        """
        chars = self.chars
        if lay.__class__ is int:
            if len(self.outs) >= _OUTS_MAX:
                self.outs.clear()
            out = self.outs[lay * self.rows + y] = (chars[lay & 255], self._shade(lay >> 8, y), self.ground[y])
            return out
        cls, bits, covered, sec = lay[-1] >> 8, 0, 0, -1
        for code in reversed(lay):
            seen = code & 255 & ~covered
            covered |= code & 255
            if code >> 8 == cls:
                bits |= seen
            elif seen and sec < 0:
                sec = code >> 8
        return (chars[bits], self._shade(cls, y),
                self._shade(sec, y) if sec >= 0 and covered == len(chars) - 1 else self.ground[y])

    def _shade(self, cls: int, y: int) -> str:
        """A class's colour in row ``y``: its token, toward that row's water by its strength."""
        key = cls * self.rows + y
        c = self.shades.get(key)
        if c is None:
            color, a40 = _CLASSES[cls]
            c = mix(self.lit[y], color, a40 / 40)
            if self.dim:
                c = mix(c, C["bg0"], self.dim)
            self.shades[key] = c
        return c

    def _grass(self, world: World, gs: str) -> None:
        """Seagrass along the bottom: tufts of blades that sway on a slow travelling wave, tips last."""
        tufts = world.grass
        if self.grass_of is not tufts:
            self.grass_of, self.grass = tufts, [[None, None, None] for _ in tufts]
        base, t, color, stamp = world.grass_base, world.t, world.color, self._stamp
        for i, tuft in enumerate(tufts):
            beat = _floor(t * GRASS_FPS + i * 0.37)
            got = self.grass[i]
            if got[0] != beat or got[1] != base:
                tb = (beat - i * 0.37) / GRASS_FPS
                r = _Raster(gs, tuft.x - 8, base - 16, tuft.x + 8, base)
                for b in tuft.blades:
                    reach, h = 1 + 0.14 * b.h, b.h
                    for y in range(_ceil(h)):
                        s = (y + 0.5) / h
                        x = tuft.x + b.dx + b.lean * s * s + reach * s ** 1.4 * _sin(tb * 0.9 * b.k - 2.2 * s + b.ph)
                        r.rect(x - 0.5, base - y - 1, x + 0.5, base - y)
                got[0], got[1], got[2] = beat, base, r.finish()
            if got[2][1]:
                stamp(got[2], 0, 0, color, tuft.a, 0.6, 1.0)


_PAINTERS: WeakKeyDictionary[Buffer, _Painter] = WeakKeyDictionary()


def draw_water(buf: Buffer, world: World, open_mask: list[list[bool]], gs: str, dim: float = 0.0,
               fill: float = 1.0) -> set[int]:
    """Draw ``world`` into the water buffer ``buf`` and return the rows that changed since the last call.

    Only cells that are open in ``open_mask`` (``Buffer.open_mask`` of the data layer) get a character;
    every other cell is a space on its row's water colour. The first call for a buffer, and one with
    another glyph set or ``dim``, draws every row. ``dim`` (0..1) sinks the water toward the ground, for
    under the help overlay.

    ``fill`` (0..1) is how full the tank is, for the opening: under 1 the water stands up to
    ``surface(rows, fill)``, the rows above it are bare ground, and nothing lives in the surface's row
    or above it. Every row is drawn again when the surface has moved.

    A mask is read once: pass a new list when the open cells change, not the same one with other values.
    """
    painter = _PAINTERS.get(buf)
    if painter is None:
        painter = _PAINTERS[buf] = _Painter()
    return painter.draw(buf, world, open_mask, gs, dim, fill)
