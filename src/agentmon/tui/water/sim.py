"""The aquarium as a model: what swims where, with no drawing.

Ported from ``mockups/v4/r6-fish/index.html`` (the pools at lines 1687-1743, the life at 1744-1928).

A fish in a harness colour is a live session; its length follows the session's tokens and every batch
of tokens lets out bubbles at its mouth. The school follows live tokens per minute. Seagrass sways and
carries no data.

World units are the mockup's: a cell is 2 units wide and 4 high, which are the pixels of an octant, so
the speeds and sizes hold for every glyph set. ``kx`` and ``ky`` turn a world unit into a sub-cell pixel
of the glyph set (1 and 1 for octants). Time is in seconds.
"""

from __future__ import annotations

import math
import random
from itertools import accumulate

from ..glyphs import GLYPH_SETS
from ..palette import C, harness_color

# A body plan, in fractions of the body length.
# ht, hb: back and belly height · pk: where the body is deepest · ub: where the tail fin starts
# ped: the tail stem · dors, anal, pelv: [from, to, height] · tail: [half span, fork depth, flare, notch]
PLANS: dict[str, dict] = {
    "round": {"ht": .15, "hb": .14, "pk": .32, "ub": .70, "ped": .03, "nose": .6, "dors": [.27, .62, .11],
              "anal": [.50, .68, .07], "pelv": [.28, .42, .06], "tail": [.21, .62, .75, .5], "eye": [.13, .38]},
    "dart": {"ht": .105, "hb": .10, "pk": .30, "ub": .74, "ped": .026, "nose": .75, "dors": [.36, .58, .085],
             "anal": [.56, .72, .055], "pelv": [.28, .40, .04], "tail": [.19, .8, .9, .55], "eye": [.11, .3]},
    "sail": {"ht": .2, "hb": .18, "pk": .40, "ub": .76, "ped": .04, "nose": .55, "dors": [.20, .74, .17],
             "anal": [.40, .76, .14], "pelv": [.24, .36, .06], "tail": [.16, .4, .8, .5], "eye": [.13, .3]},
    "veil": {"ht": .15, "hb": .13, "pk": .30, "ub": .56, "ped": .034, "nose": .6, "dors": [.22, .54, .11],
             "anal": [.42, .56, .10], "pelv": [.24, .36, .07], "tail": [.25, .5, .6, .45], "eye": [.12, .3]},
    "blunt": {"ht": .16, "hb": .16, "pk": .26, "ub": .74, "ped": .045, "nose": .45, "dors": [.40, .70, .08],
              "anal": [.50, .70, .07], "pelv": [.26, .38, .05], "tail": [.16, .25, .7, .5], "eye": [.12, .3]},
}
HPLAN: dict[str, str] = {"claude": "round", "opencode": "dart", "codex": "sail", "muse": "veil", "gemini": "blunt"}

MAX_FISH = 6        # the largest sessions by tokens
MAX_PENDING = 64    # batches kept between two steps
FPS = 15
UC = 0.38           # the point of the spine a fish's position refers to, from the nose
PI = math.pi

_floor, _ceil, _sqrt, _exp, _hypot = math.floor, math.ceil, math.sqrt, math.exp, math.hypot
_sin, _cos = math.sin, math.cos


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _round(v: float) -> int:
    """Round half up, as the mockup's ``Math.round`` does."""
    return _floor(v + 0.5)


def _hash(s: str) -> int:
    """FNV-1a over the code units: the same for a uid on every run, which ``hash`` is not."""
    h = 2166136261
    for ch in s:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


def fish_len(tokens: float) -> float:
    """A session's fish: 10 columns long when the session is new, 20 at 33M tokens (the square root between)."""
    return _clamp(20 + 20 * _sqrt(max(0.0, tokens or 0) / 33e6), 20.0, 40.0)


def turn_ease(p: float) -> float:
    """A turn: slow out of the side view, quick through the front view, slow into the other side view."""
    return p * p * p * (p * (p * 6 - 15) + 10)


def life_target(rate: float) -> float:
    """Live tokens per minute -> 0..1 on a log scale: about 1M a minute is quiet water, 5.6M is busy."""
    if rate <= 0:
        return 0.05
    return _clamp((math.log10(rate) - 6.0) / 0.75, 0.08, 1.0)


def fish_box(length: float) -> tuple[int, int]:
    """The cells a fish of this length needs to rest in: (wide, high)."""
    return _ceil(length / 2) + 2, max(2, _ceil(length * 0.36 / 4) + 1)


class Fish:
    """A live session's fish. ``x``, ``y`` is the point ``UC`` of the way down its spine, in world units."""

    __slots__ = ("uid", "live", "harness", "plan_name", "plan", "color", "z", "tokens", "length", "x", "y",
                 "tx", "ty", "vy", "sp", "e", "burst", "facing", "psi_h", "psi_t", "turn", "last_turn", "phi",
                 "ph", "amp", "mode", "rest", "work", "seed", "hx", "hy", "pool_ver", "next", "away", "recent")

    def __init__(self, uid: str, harness: str | None, tokens: float) -> None:
        r = random.Random(_hash(uid) ^ 0x51ED).random
        self.uid = uid
        self.live: str | None = uid         # the session's uid, or None once the session ended and it swims out
        self.harness = harness
        self.plan_name = HPLAN.get(harness, "round")
        self.plan = PLANS[self.plan_name]
        self.color = harness_color(harness)
        self.z = 0.3 * r()                  # depth: a far fish is drawn a little smaller and dimmer
        self.tokens = tokens
        self.length = fish_len(tokens)
        self.x, self.y, self.tx, self.ty = -200.0, 0.0, 0.0, 0.0
        self.vy = self.sp = self.e = 0.0
        self.burst = True
        self.facing = 1                     # 1 faces right, -1 left
        self.psi_h = self.psi_t = 0.0       # yaw of the head and of the tail: 0 faces right, pi left
        self.turn: tuple[float, float, float, float] | None = None      # (began, lasts, from yaw, to yaw)
        self.last_turn = -1e9
        self.phi = 0.0                      # pitch
        self.ph = r() * 6.28                # phase of the tail beat
        self.amp = 0.4
        self.mode = "roam"                  # or "out": leaving for good
        self.rest = 0.0                     # the time its rest ends; 0 while it travels
        self.work = 0.0                     # 0..1, how hard the session works
        self.seed = r() * 100
        self.hx = self.hy = 0.0             # the mouth, where bubbles come out; a renderer may set it exactly
        self.pool_ver = -1
        self.next: tuple | None = None      # the place in another water it is leaving for
        self.away = True                    # out of sight, with nowhere to be
        self.recent: list[tuple[float, int]] = []                       # (time, tokens) of its last batches

    @property
    def resting(self) -> bool:
        """At its place and idling there, until the rest runs out."""
        return self.rest > 0 and self.mode == "roam"

    @property
    def draw_length(self) -> float:
        """The length it is drawn at: a far fish is smaller."""
        return self.length * (1 - 0.22 * self.z)


class Minnow:
    __slots__ = ("x", "y", "vx", "vy", "face", "flip", "done", "ph", "k", "wa", "out", "dir")

    def __init__(self, r, x: float, y: float, face: int) -> None:
        self.x, self.y = x, y
        self.vx, self.vy = face * 6.0, 0.0
        self.face = face
        self.flip = 0.0                     # 0, or how far through a turn (0..1); head-on from 0.3 to 0.7
        self.done = False
        self.ph = r() * 6.28                # tail frame: a when sin(ph) > 0, b otherwise
        self.k = 0.85 + 0.3 * r()
        self.wa = r() * 6.28
        self.out = False                    # leaving through a side
        self.dir = 0


class Flock:
    """A school. The near one is bigger, brighter and faster than the far one."""

    __slots__ = ("near", "members", "tx", "ty", "side", "until", "seed", "wc", "hr", "pool_ver")

    def __init__(self, near: bool, seed: float) -> None:
        self.near = near
        self.members: list[Minnow] = []
        self.tx = self.ty = 0.0
        self.side = -1
        self.until = 0.0
        self.seed = seed
        self.wc, self.hr = (32, 4) if near else (18, 2)
        self.pool_ver = -1


class Bubble:
    __slots__ = ("x", "y", "s", "v", "ph", "k", "t0", "life")

    def __init__(self, x: float, y: float, s: int, ph: float, k: float, t0: float, life: float) -> None:
        self.x, self.y, self.s = x, y, s    # s: 0 a dot, 1 a ring, 2 a big ring
        self.v = 2.5
        self.ph, self.k, self.t0, self.life = ph, k, t0, life


class Blade:
    __slots__ = ("dx", "h", "lean", "ph", "k")

    def __init__(self, dx: float, h: float, lean: float, ph: float, k: float) -> None:
        self.dx, self.h, self.lean, self.ph, self.k = dx, h, lean, ph, k


class Tuft:
    __slots__ = ("x", "blades", "a")

    def __init__(self, x: float, blades: list[Blade]) -> None:
        self.x, self.blades, self.a = x, blades, 0.3


def _grass(w: float) -> list[Tuft]:
    """Seagrass along the bottom: tufts of blades, thicker toward the corners."""
    r = random.Random(4242).random
    tufts, x = [], 3.0
    while x < w - 2:
        edge = min(x, w - x) / (w / 2)
        nb = 2 + _floor(r() * 2.4)
        ph = r() * 6.28
        blades = []
        for i in range(nb):
            o = i - (nb - 1) / 2
            h = 4 + r() * (10 if edge < 0.3 else 6)
            lean = o * 2.2 + (r() - 0.5)
            blades.append(Blade(o * 2, h, lean, ph + r() * 0.8, 0.85 + 0.3 * r()))
        tufts.append(Tuft(x, blades))
        x += 12 + r() * (14 if edge < 0.3 else 34)
    return tufts


class World:
    """The water of a ``cols`` x ``rows`` screen. Give it the open cells, the live sessions and the token
    rate, then ``step`` it; ``fish``, ``flocks``, ``bubbles`` and ``grass`` are what to draw.

    The same seed and the same calls give the same water.
    """

    def __init__(self, cols: int, rows: int, gs: str, seed: int = 1618) -> None:
        if gs not in GLYPH_SETS:
            raise ValueError(f"unknown glyph set {gs!r}")
        self.gs = gs
        sx, sy = GLYPH_SETS[gs]
        self.kx, self.ky = sx / 2, sy / 4               # world units -> sub-cell pixels of the glyph set
        self.rng = random.Random(seed)
        self.t = 0.0
        self.rate = 0.0
        self.I = life_target(0.0)                       # 0..1, how busy the water is; eases toward the rate
        self.quiet = 1.0                                # the share of the school on show; the mockup: 0.55 off the dashboard
        self.fish: list[Fish] = []
        self.flocks: list[Flock] = []
        self.bubbles: list[Bubble] = []
        self.grass: list[Tuft] = []
        self.color = C["fish"]                          # the school and the grass
        self.bubble_color = C["bubble"]
        self._started = False
        self._pending: list[tuple[str, int]] = []       # batches since the last step
        self._mask = 0
        self._key: bytes | None = None
        self._pools: dict[tuple[int, int], list] = {}
        self.cols = self.rows = -1                      # no size yet, so the first one always counts
        self._size(cols, rows)
        self._open: list[bytes] = [bytes(self.cols)] * self.rows
        self._osum: list[int] = [0] * ((self.cols + 1) * (self.rows + 1))

    def _size(self, cols: int, rows: int) -> None:
        """A screen with no cells (0 x 0, before the terminal has a size) is a world with nothing in it."""
        cols, rows = max(0, cols), max(0, rows)
        if (cols, rows) != (self.cols, self.rows):
            grow = cols != self.cols
            self.cols, self.rows = cols, rows
            self.w, self.h = cols * 2, rows * 4         # the world, in world units
            self.grass_base = (rows - 1) * 4            # the grass stands on the key bar
            if grow:
                self.grass = _grass(self.w)

    # ------------------------------------------------------------------ open water
    def set_open(self, mask: list[list[bool]]) -> None:
        """Where the water may draw: ``mask[y][x]``, as ``Buffer.open_mask`` gives it. Its size is the screen's."""
        rows = len(mask)
        cols = len(mask[0]) if rows else 0
        op = [bytes(row) for row in mask]
        key = cols.to_bytes(4, "little") + b"".join(op)
        if key == self._key:
            return
        self._key = key
        self._size(cols, rows)
        self._open = op
        w1 = cols + 1
        osum = [0] * w1
        above = osum
        for row in op:                                  # a summed-area table, a row and a column of zeros first
            above = [0] + [a + b for a, b in zip(above[1:], accumulate(row))]
            osum += above
        self._osum = osum
        self._mask += 1
        self._pools.clear()

    def open_at(self, x: float, y: float) -> bool:
        """Whether the cell under a point of the world is open."""
        cx, cy = int(x // 2), int(y // 4)
        return 0 <= cx < self.cols and 0 <= cy < self.rows and bool(self._open[cy][cx])

    def open_frac(self, cx: float, cy: float, w: int, h: int) -> float:
        """The share of open cells in a w x h box of cells centred on (cx, cy); off screen counts as closed."""
        if w <= 0 or h <= 0:
            return 0.0
        cols, rows, s = self.cols, self.rows, self._osum
        x0, y0 = _floor(cx - w / 2 + 0.5), _floor(cy - h / 2 + 0.5)
        a, b = _clamp(x0, 0, cols), _clamp(x0 + w, 0, cols)
        c, d = _clamp(y0, 0, rows) * (cols + 1), _clamp(y0 + h, 0, rows) * (cols + 1)
        return (s[d + b] - s[c + b] - s[d + a] + s[c + a]) / (w * h)

    def side_access(self, x: float, y: float, wc: int, hr: int) -> tuple[float, float]:
        """How clear the way is from a side of the screen to a wc x hr box at (x, y), in cells: (left, right)."""
        a, b = x + wc / 2, self.cols - (x - wc / 2)
        return self.open_frac(a / 2, y, _round(a), hr), self.open_frac(self.cols - b / 2, y, _round(b), hr)

    def _exit_side(self, x: float, y: float, wc: int, hr: int) -> int:
        """The side to leave by from a place in the world: the clearer way, else the nearer side."""
        if x <= 0:
            return -1
        if x >= self.w:
            return 1
        left, right = self.side_access(x / 2, y / 4, wc, hr)
        if abs(left - right) > 0.08:
            return -1 if left > right else 1
        return -1 if x < self.w / 2 else 1

    def _pools_for(self, wc: int, hr: int) -> list:
        """Resting places for something wc x hr cells big, grouped into waters: stretches of open water at
        one height (the tank, the band under the number, a gap in the side column, a nook in a margin).

        A place counts only if the way to it from a side of the screen is clear, so nothing has to cross
        the data. Each water is ``[y0, y1, places]`` and a place ``(x, y, weight, side, both)``, in world units.
        """
        key = (wc, hr)
        bands = self._pools.get(key)
        if bands is not None:
            return bands
        bands = []
        cols, rows, s, op = self.cols, self.rows, self._osum, self._open
        w1, area, need = cols + 1, wc * hr, 0.86 * wc * hr
        wide = _round(wc * 2.5)
        x_first, x_last = 3 + wc / 2, cols - 3 - wc / 2
        y, y_last = 2 + hr / 2, rows - 1 - hr / 2
        while y <= y_last:
            y0 = _floor(y - hr / 2 + 0.5)
            c, d = _clamp(y0, 0, rows) * w1, _clamp(y0 + hr, 0, rows) * w1
            if s[d + cols] - s[c + cols] >= need:
                col = [q - p for p, q in zip(s[c:c + w1], s[d:d + w1])]     # open cells left of a column, in these rows
                mid = op[int(y)]
                places = []
                x = x_first
                while x <= x_last:
                    x0 = _floor(x - wc / 2 + 0.5)
                    f = (col[x0 + wc] - col[x0]) / area
                    if f >= 0.86 and mid[int(x)]:
                        a, b = x + wc / 2, cols - (x - wc / 2)
                        wa, wb = _round(a), _round(b)
                        a0, b0 = _floor(a / 2 - wa / 2 + 0.5), _floor(cols - b / 2 - wb / 2 + 0.5)
                        left = (col[_clamp(a0 + wa, 0, cols)] - col[_clamp(a0, 0, cols)]) / (wa * hr)
                        right = (col[_clamp(b0 + wb, 0, cols)] - col[_clamp(b0, 0, cols)]) / (wb * hr)
                        if left >= 0.9 or right >= 0.9:
                            w0 = _floor(x - wide / 2 + 0.5)
                            room = (col[_clamp(w0 + wide, 0, cols)] - col[_clamp(w0, 0, cols)]) / (wide * hr)
                            places.append((x * 2, y * 4, f * f * (0.5 + 0.5 * room), -1 if left >= right else 1,
                                           left >= 0.9 and right >= 0.9))
                    x += 2
                if places:
                    yw = y * 4
                    if bands and yw - bands[-1][1] <= 4.01:
                        bands[-1][1] = yw
                        bands[-1][2].extend(places)
                    else:
                        bands.append([yw, yw, places])
            y += 0.5
        self._pools[key] = bands
        return bands

    def _pick_pool(self, wc: int, hr: int, fx: float, fy: float, taken: list) -> tuple | None:
        """Picks a water, then a place in it. A big water is likelier, the one it is in is likelier still,
        and one that others already use is less likely, so the fish spread over the screen instead of
        sharing the tank. ``taken`` holds ``(x, y, tx, ty)`` of the others; x is None for a school.
        """
        bands = self._pools_for(wc, hr)
        if not bands:
            return None
        r, W = self.rng.random, self.w
        bw = []
        for y0, y1, places in bands:
            v = min(len(places), 40)
            if y0 - 6 <= fy <= y1 + 6:
                v *= 2.5
            for o in taken:
                if y0 - 6 <= o[3] <= y1 + 6:
                    v *= 0.3
            bw.append(v)
        q, bi = r() * sum(bw), 0
        while bi < len(bw) - 1:
            q -= bw[bi]
            if q <= 0:
                break
            bi += 1
        cand = bands[bi][2]
        weights, tot = [], 0.0
        for p in cand:
            px, py = p[0], p[1]
            dx = abs(px - fx)
            v = p[2] * p[2] * (0.2 + min(1.0, dx / 110))
            if dx < 30 and abs(py - fy) < 10:
                v *= 0.05
            # not onto another's place, and not past another on the way there
            # (from where it is, or from the side it comes in by)
            if abs(py - fy) <= 8:
                start = fx
            else:
                start = 0 if (px < W / 2 if p[4] else p[3] < 0) else W
            for ox, oy, otx, oty in taken:
                near = abs(oty - py) < 14
                if near and abs(otx - px) < 90:
                    v *= 0.03
                if ox is not None and abs(oy - py) < 14 and (ox - start) * (ox - px) < 0:
                    v *= 0.03
                if near and (otx - start) * (otx - px) < 0:
                    v *= 0.03
            tot += v
            weights.append(v)
        q = r() * tot
        for p, v in zip(cand, weights):
            q -= v
            if q <= 0:
                return p
        return cand[-1]

    # ------------------------------------------------------------------ sessions and rate
    def sync_sessions(self, live: list[dict], batches: dict[str, int]) -> None:
        """The live sessions now, as ``{uid, harness, tokens}``, and the tokens each got since the last call.

        A fish arrives for a new session and leaves when its session ends; only the ``MAX_FISH`` largest
        sessions by tokens have one. A batch lets out bubbles at its fish's mouth on the next step.
        """
        keep = {s["uid"] for s in sorted(live, key=lambda s: -(s.get("tokens") or 0))[:MAX_FISH]}
        want = set()
        for s in live:
            uid = s["uid"]
            if uid not in keep or uid in want:
                continue
            want.add(uid)
            tokens = s.get("tokens") or 0
            f = next((q for q in self.fish if q.uid == uid), None)
            if f is None:
                f = Fish(uid, s.get("harness"), tokens)
                self.fish.append(f)
                self._retarget(f)
                if not self._started and not f.away:        # the water opens with its fish in place
                    r = self.rng.random
                    f.x, f.y = f.tx + (r() - 0.5) * 10, f.ty
                    f.facing = 1 if r() < 0.5 else -1
                    f.psi_h = f.psi_t = 0.0 if f.facing == 1 else PI
                    f.hx, f.hy = f.x, f.y
            else:
                f.tokens = tokens
                if f.mode == "out":                         # back before it was gone
                    f.mode, f.live = "roam", uid
                    self._retarget(f)
        for f in self.fish:
            if f.mode != "out" and f.uid not in want:
                left = self._exit_side(f.x, f.y, *fish_box(f.length)) < 0
                f.mode, f.live, f.next, f.rest = "out", None, None, 0.0
                f.tx, f.ty = (-3 * f.length if left else self.w + 3 * f.length), f.y
        for uid, add in (batches or {}).items():
            if add and add > 0:
                self._pending.append((uid, add))
        del self._pending[:-MAX_PENDING]                    # nothing steps in still mode: the list stays short

    def set_rate(self, tokens_per_min: float) -> None:
        """Live tokens per minute. The school eases toward its size and speed for that rate.

        A rate that is not a finite number (or is None) counts as no rate.
        """
        ok = isinstance(tokens_per_min, (int, float)) and math.isfinite(tokens_per_min)
        self.rate = float(tokens_per_min) if ok else 0.0
        if not self._started:
            self.I = life_target(self.rate)

    def school_size(self) -> int:
        """How many fish a school wants now."""
        return _round((5 + 10 * self.I) * self.quiet)

    def blade_x(self, tuft: Tuft, blade: Blade, s: float) -> float:
        """Where a blade of grass is now, ``s`` of the way up it (0 the root, 1 the tip): it sways on a
        slow travelling wave, tips last."""
        return (tuft.x + blade.dx + blade.lean * s * s
                + (1 + 0.14 * blade.h) * s ** 1.4 * _sin(self.t * 0.9 * blade.k - 2.2 * s + blade.ph))

    # ------------------------------------------------------------------ fish
    def _others(self, f: Fish) -> list:
        return [(o.x, o.y, o.tx, o.ty) for o in self.fish if o is not f and o.mode != "out"]

    def _retarget(self, f: Fish) -> None:
        """Where to next. Another place in the same water: swim there. Another water: leave through the
        side of the screen and come back in at the new height, so a fish is cut only by the edge of the
        screen and never swims across the data. With no open water at all it waits out of sight.
        """
        wc, hr = fish_box(f.length)
        p = self._pick_pool(wc, hr, f.x, f.y, self._others(f))
        f.rest, f.pool_ver, f.next = 0.0, self._mask, None
        L, W = f.length, self.w
        if p is None:
            f.tx, f.ty, f.away = (-1.6 * L if f.x < W / 2 else W + 1.6 * L), f.y, True
            return
        on = -L * 0.7 < f.x < W + L * 0.7
        if not on or f.away:                                        # already out of sight
            self._place(f, p)
            return
        if abs(p[1] - f.y) <= 8:
            f.tx, f.ty = p[0], p[1]
            return
        if self.open_frac(f.x / 2, f.y / 4, wc, hr) < 0.3:          # its water got covered: reappear from the side
            self._place(f, p)
            return
        f.next = p
        f.tx, f.ty = (-1.6 * L if self._exit_side(f.x, f.y, wc, hr) < 0 else W + 1.6 * L), f.y

    def _place(self, f: Fish, p: tuple) -> None:
        """Just outside the screen, level with p, heading in."""
        side = (-1 if p[0] < self.w / 2 else 1) if p[4] else p[3]
        L = f.length
        f.x = -0.95 * L if side < 0 else self.w + 0.95 * L
        f.y = p[1] + (self.rng.random() - 0.5) * 3
        f.vy = f.phi = 0.0
        f.facing = -side
        f.psi_h = f.psi_t = 0.0 if side < 0 else PI
        f.turn, f.sp = None, 9.0
        f.tx, f.ty, f.next, f.away, f.rest = p[0], p[1], None, False, 0.0
        f.hx, f.hy = f.x, f.y

    def _fish_step(self, f: Fish, dt: float) -> None:
        t, W, rng = self.t, self.w, self.rng.random
        f.length += (fish_len(f.tokens) - f.length) * min(1.0, dt * 0.5)
        L = f.length
        if f.recent:
            f.recent = [e for e in f.recent if e[0] > t - 4]
        recent = sum(e[1] for e in f.recent)
        f.work += (_clamp(recent / 90e3, 0.0, 1.0) - f.work) * min(1.0, dt * 1.2)
        roam = f.mode == "roam"
        if roam and f.pool_ver != self._mask:                       # the layout changed
            f.pool_ver = self._mask
            if (f.away or (f.next is None and self.open_frac(f.tx / 2, f.ty / 4, *fish_box(L)) < 0.5)
                    or (f.rest and not self.open_at(f.x, f.y))):
                self._retarget(f)
        if roam and f.next is not None and (f.x < -0.9 * L or f.x > W + 0.9 * L):
            self._place(f, f.next)                                  # out of sight: come back in at the new height
        dx, dy = f.tx - f.x, f.ty - f.y
        far = abs(dx) > L * 0.7
        if roam:
            if (not f.rest and not far and f.next is None and not f.away and abs(dy) < 5
                    and self.open_at(f.x, f.y)):
                f.rest = t + (5 + 8 * rng()) * (1 - 0.55 * f.work)
            if f.rest and t > f.rest:
                self._retarget(f)
                dx, dy = f.tx - f.x, f.ty - f.y
                far = abs(dx) > L * 0.7
        # speed: lazy at rest, brisk between pools, and faster the harder the session works
        cruise = 3 + 0.13 * L
        if f.mode == "out":
            vt = cruise * 4.5
        elif f.next is not None:
            vt = cruise * (3 + 1.5 * f.work)
        elif abs(dx) > L * 2.2:
            vt = cruise * (1.5 + 3.2 * f.work)
        else:
            vt = cruise * (0.5 + 1.3 * f.work)
        # turning: the head leads through a head-on view, the tail follows
        if far:
            want = 1 if dx > 0 else -1
        elif f.rest and not self.open_at(f.x + f.facing * (0.15 * L + 2), f.y):
            want = -f.facing                                        # at rest it turns back at the edge of its water
        else:
            want = f.facing
        if f.turn is None and want != f.facing and t - f.last_turn > 1.2:
            f.turn = (t, (0.5 + L * 0.006) / (1 + 0.3 * f.work), f.psi_h, f.psi_h + (PI if rng() < 0.5 else -PI))
            f.facing = want
        if f.turn is not None:
            t0, dur, a, b = f.turn
            p = _clamp((t - t0) / dur, 0.0, 1.0)
            f.psi_h = a + (b - a) * turn_ease(p)
            if p >= 1:
                home = 0.0 if f.facing == 1 else PI
                f.psi_t += home - f.psi_h
                f.psi_h, f.turn, f.last_turn = home, None, t
        f.psi_t += (f.psi_h - f.psi_t) * (1 - _exp(-dt / (0.2 + L / 110)))
        # burst and coast: beat the tail until a little over the speed it wants, then glide
        if f.sp < vt * 0.86:
            f.burst = True
        elif f.sp > vt * 1.14:
            f.burst = False
        f.e += ((1.0 if f.burst else 0.1) - f.e) * min(1.0, dt * 5)
        f.sp += (f.e * vt * 2.2 - f.sp) * 0.6 * dt
        f.amp = 0.2 + 0.5 * f.e
        f.ph += dt * 2 * PI * _clamp(f.sp / (0.55 * L), 0.5, 3.0) * (0.55 + 0.75 * f.e)
        c = _cos(f.psi_h)
        vx = f.sp * c
        lim = 0.4 * f.sp + 0.5
        vy_t = _clamp(dy * 0.55, -lim, lim) + 0.35 * _sin(t * 0.8 + f.seed)
        f.vy += (vy_t - f.vy) * min(1.0, dt * 1.6)
        f.x += vx * dt
        f.y += f.vy * dt
        if f.away:
            f.x = _clamp(f.x, -2 * L, W + 2 * L)
        f.phi += (_clamp(math.atan2(f.vy, max(2.5, abs(vx))), -0.4, 0.4) - f.phi) * min(1.0, dt * 2.5)
        # the mouth, near enough for a bubble: the nose of a body that is never seen end-on
        if abs(c) < 0.3:
            c = -0.3 if c < 0 else 0.3
        nose = UC * L * (1 - 0.22 * f.z)
        f.hx, f.hy = f.x + nose * c * _cos(f.phi), f.y + nose * abs(c) * _sin(f.phi)

    # ------------------------------------------------------------------ the school
    def _flock_target(self, F: Flock, cx: float, cy: float) -> None:
        r, W = self.rng.random, self.w
        taken = [(None, None, o.tx, o.ty) for o in self.flocks if o is not F]
        p = self._pick_pool(F.wc, F.hr, cx, cy, taken)
        if p is None:
            p = (20 + r() * (W - 40), 12 + r() * (self.h - 28), 0.0, -1, True)
        if abs(p[1] - cy) > 10:     # another water: the school leaves through the side and comes in at the new height
            way = self._exit_side(_clamp(cx, 1, W - 1), cy, F.wc, F.hr)
            for a in F.members:
                if not a.out:
                    a.out, a.dir = True, way
        F.side = (-1 if p[0] < W / 2 else 1) if p[4] else p[3]
        F.tx, F.ty = p[0], p[1]
        F.until = self.t + 9 + 10 * r()
        F.pool_ver = self._mask

    def _flock_step(self, F: Flock, dt: float, big: list) -> None:
        """Boids (keep apart, line up, stay together), a place to be, and a wide berth around big fish."""
        t, W, H, I, r = self.t, self.w, self.h, self.I, self.rng.random
        near, m = F.near, F.members
        v0 = 6.5 + 8 * I if near else 3.6 + 4 * I
        school = [a for a in m if not a.out]
        n = len(school)
        if n:
            cx, cy = sum(a.x for a in school) / n, sum(a.y for a in school) / n
        else:
            cx, cy = F.tx, F.ty
        if t > F.until or (F.pool_ver != self._mask and self.open_frac(F.tx / 2, F.ty / 4, F.wc, F.hr) < 0.5):
            self._flock_target(F, cx, cy)
            school = [a for a in m if not a.out]
            n = len(school)
        F.pool_ver = self._mask
        # the school follows the live token rate: more fish come in from the side, or the last ones leave
        want = self.school_size()
        if n < want and r() < dt * 2.5:
            left = F.side < 0
            x = -6 - r() * 10 if left else W + 6 + r() * 10
            y = _clamp(F.ty + (r() - 0.5) * F.hr * 2.4, 12, H - 8)
            a = Minnow(r, x, y, 1 if left else -1)
            m.append(a)
            school.append(a)
        if n > want and r() < dt * 0.8:
            school.pop(0).out = True
        ox, oy = F.tx + _cos(t * 0.45 + F.seed) * 14, F.ty + _sin(t * 0.7 + F.seed) * 3
        r2, sr = (3600.0, 17.0) if near else (1936.0, 11.5)
        sr2 = sr * sr
        xs, ys = [a.x for a in school], [a.y for a in school]
        vxs, vys = [a.vx for a in school], [a.vy for a in school]
        pull0, damp, ease, half_w = v0 * 1.1, 1 - min(1.0, dt * 1.4), min(1.0, dt * 2.5), W / 2
        i = -1
        gone = False
        for a in m:
            x, y = a.x, a.y
            ax = ay = 0.0
            if a.out:
                ax = (a.dir or (-1 if x < half_w else 1)) * v0 * 2
            else:
                i += 1
                sx = sy = svx = svy = 0.0
                k = -1                                  # it meets itself in the lists, which adds only to the count
                for bx, by, bvx, bvy in zip(xs, ys, vxs, vys):
                    dx, dy = bx - x, (by - y) * 2.2
                    d2 = dx * dx + dy * dy
                    if d2 > r2:
                        continue
                    sx += bx; sy += by; svx += bvx; svy += bvy; k += 1
                    if d2 < sr2:
                        d = _sqrt(d2) + 0.01
                        push = (sr - d) / d
                        ax -= dx * push * 9
                        ay -= dy * push * 4
                if k > 0:
                    ax += ((sx - x) / k - x) * 0.22 + ((svx - a.vx) / k - a.vx) * 2.2
                    ay += ((sy - y) / k - y) * 0.22 + ((svy - a.vy) / k - a.vy) * 2.2
                gx, gy = ox - x, oy - y
                gd = _hypot(gx, gy) + 0.01
                pull = pull0 * min(1.0, gd / 40) / gd
                ax += gx * pull
                ay += gy * pull
            for fx, fy, rad in big:                     # big fish part the school
                dx, dy = x - fx, (y - fy) * 1.5
                if -rad < dx < rad and -rad < dy < rad:
                    d = _hypot(dx, dy) + 0.01
                    if d < rad:
                        push = (rad - d) / d
                        ax += dx * push * 8
                        ay += dy * push * 6
            a.wa += (r() - 0.5) * dt * 5
            ax += _cos(a.wa) * 1.6
            ay += _sin(a.wa) * 0.9
            vx, vy = a.vx + ax * dt, (a.vy + ay * dt) * damp
            sp = _hypot(vx, vy) + 0.001
            st = sp + (v0 * a.k * (1.6 if a.out else 1) - sp) * ease
            vx *= st / sp
            vy *= st / sp
            if abs(vy) > 0.5 * st:
                vy = 0.5 * st if vy > 0 else -0.5 * st
            x += vx * dt
            y = _clamp(y + vy * dt, 9, H - 6)
            a.x, a.y, a.vx, a.vy = x, y, vx, vy
            if a.out:
                if x < -14 or x > W + 14:
                    gone = True
            else:
                xs[i], ys[i], vxs[i], vys[i] = x, y, vx, vy
            face = 1 if vx >= 0 else -1
            if not a.flip and face != a.face and abs(vx) > 0.3 * v0:
                a.flip, a.done = 0.0001, False
            if a.flip:
                a.flip += dt / 0.3
                if a.flip >= 0.5 and not a.done:
                    a.face, a.done = -a.face, True
                if a.flip >= 1:
                    a.flip = 0.0
            a.ph += dt * (1.6 + st * 0.22) * 6.283
        if gone:
            F.members = [a for a in m if not (a.out and (a.x < -14 or a.x > W + 14))]

    # ------------------------------------------------------------------ time
    def _begin(self) -> None:
        """The first step: two schools, each already at its place."""
        self._started = True
        r = self.rng.random
        self.flocks = [Flock(False, r() * 100), Flock(True, r() * 100)]
        for F in self.flocks:
            self._flock_target(F, self.w * r(), self.h * r())
            n, face = self.school_size(), (1 if r() < 0.5 else -1)
            for _ in range(n):
                x = F.tx + (r() - 0.5) * (110 if F.near else 70)
                y = F.ty + (r() - 0.5) * (12 if F.near else 6)
                F.members.append(Minnow(r, x, y, face))

    def step(self, dt: float) -> None:
        """Move the water on by ``dt`` seconds.

        A longer step than 0.2 s counts as 0.2 s: after a stall the water goes on from where it was
        instead of jumping. A ``dt`` that is not a finite time above zero does nothing, and neither does
        a step in a world with no cells; batches wait for the next step that counts.
        """
        if not (isinstance(dt, (int, float)) and math.isfinite(dt) and dt > 0) or not (self.cols and self.rows):
            return
        if not self._started:
            self._begin()
        dt = min(dt, 0.2)
        self.t += dt
        t = self.t
        self.I += (life_target(self.rate) - self.I) * (1 - _exp(-dt / 2.5))
        pending, self._pending = self._pending, []
        for uid, add in pending:                        # the batch counts as work from now on
            for f in self.fish:
                if f.uid == uid:
                    f.recent.append((t, add))
        gone = False
        for f in self.fish:
            self._fish_step(f, dt)
            if f.mode == "out" and (f.x < -1.5 * f.length or f.x > self.w + 1.5 * f.length):
                gone = True
        if gone:
            self.fish = [f for f in self.fish
                         if not (f.mode == "out" and (f.x < -1.5 * f.length or f.x > self.w + 1.5 * f.length))]
        big = [(f.x, f.y, f.length * 0.62 + 7) for f in self.fish]
        for F in self.flocks:
            self._flock_step(F, dt, big)
        # every batch of tokens lets out bubbles at the mouth of that session's fish
        r = self.rng.random
        for uid, add in pending:
            f = next((q for q in self.fish if q.uid == uid), None)
            if f is None or f.mode == "out":
                continue
            n = 3 if add > 70e3 else 2 if add > 28e3 else 1
            for i in range(n):
                x = f.hx + f.facing * 1.5 + (r() - 0.5) * 1.5
                s = 0 if i else 2 if add > 70e3 else 1 if add > 28e3 else 0
                ph = r() * 6.28
                k = 0.8 + 0.4 * r()
                self.bubbles.append(Bubble(x, f.hy - 1 - i * 3, s, ph, k, t, 3.2 + 2.2 * r()))
        if self.bubbles:
            ease = min(1.0, dt * 2)
            for b in self.bubbles:
                b.v += ((6.5 + 3 * b.s) * b.k - b.v) * ease
                b.y -= b.v * dt
                b.ph += dt * (3.4 - 0.6 * b.s)
                b.x += _cos(b.ph) * (0.9 + 0.3 * b.s) * dt
            # a bubble thins out and is gone within a few seconds
            self.bubbles = [b for b in self.bubbles if b.y > 3 and t - b.t0 < b.life]

    def warm(self, seconds: float = 6.0) -> None:
        """Let it settle: some seconds of swimming at once. Still mode draws the water after this and stops."""
        if isinstance(seconds, (int, float)) and math.isfinite(seconds) and seconds > 0:
            for _ in range(_round(seconds * FPS)):
                self.step(1 / FPS)
