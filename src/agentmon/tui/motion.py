"""Motion as clocks: how far along something is, from the time since a moment.

Ported from ``mockups/v4/r7-motion/index.html`` (``tw``, ``ent``, ``opn``, ``roll``, ``unfold``). Nothing
here is a tween that has to be advanced or cleaned up. ``UiState`` holds five moments (the opening, a
tab's entrance, a tab switch, an overlay opening, a pull landing per device), and an animation is a pure
function of the time since one of them, so any frame can be drawn for any time.

- ``progress(clock, now, delay_ms, dur_ms, ease)`` is that function: 0 before the animation starts, 1 once
  it has ended, eased in between. Clocks and ``now`` are seconds of one steady clock; delays and durations
  are milliseconds, as the mockup's notes give them.
- ``Motion`` is what a draw function is handed for one frame: the state with its clocks, the frame's time
  and the ``Roller``. Its methods name the clock (``opening``, ``entrance``, ``switch``, ``overlay``,
  ``pull``), and it notes in ``busy`` whether anything it was asked is still under way, which is how the
  app knows to draw another frame.
- ``Roller`` keeps the numbers that are on their way to a new value.
- An entrance has an end: ``ENTRANCE_MS`` after the tab came in, 1.5 s at the opening. ``in_time`` holds
  the late rows of a long cascade to it, and a part that was given longer than that.

Still: with no time (``now=None``) or no clock, everything is at its end state: ``progress`` gives 1.0,
a rolled number is its value, ``busy`` stays false. ``REST`` is that ``Motion``, and the default of every
draw function, so a frame drawn without one is complete. With ``motion = still`` the app passes no time
and starts no clock.
"""

from __future__ import annotations

import math
from collections.abc import Hashable

OPENING_K = 1.5         # at the opening a tab's entrance plays this much slower
ENTRANCE_MS = 1000      # a tab's entrance is over this long after the tab came in: 1.5 s at the opening
ROLL_MS = 450           # a number rolling to a new value
SWITCH_MS = 330         # a tab switch: the body's nudge
ACCENT_MS = 200         # and the accent moving from the tab that was left to the one that is on
NUDGE_COLS = 12         # how far to the side the body of a new tab starts
OVERLAY_MS = 200        # an overlay unfolding
PULSE_MS = 900          # a pulled device's row, lit and decaying
FILL_MS = 1200          # the water filling the tank
RULE_MS = 300           # a section rule drawing itself
RULE_GAP_MS = 50        # between one rule's start and the next one's


def ease_out(p: float) -> float:
    """Cubic ease-out, the default: fast at first, settling."""
    return 1.0 - (1.0 - p) ** 3


def ease_inout(p: float) -> float:
    """Cubic ease-in-out: slow, fast, slow."""
    return 4.0 * p * p * p if p < 0.5 else 1.0 - (-2.0 * p + 2.0) ** 3 / 2.0


def linear(p: float) -> float:
    return p


EASES = {"out": ease_out, "inout": ease_inout, "linear": linear}


def progress(clock: float | None, now: float | None, delay_ms: float = 0.0, dur_ms: float = 300.0,
             ease: str = "out", *, k: float = 1.0) -> float:
    """How far along, 0..1, an animation is at ``now`` that starts ``delay_ms`` after ``clock`` and takes ``dur_ms``.

    1.0 with no clock or no time: nothing was started, or motion is still. ``k`` stretches the delay
    and the duration alike (``OPENING_K`` for an entrance at the opening). ``ease`` is ``"out"``,
    ``"inout"`` or ``"linear"``.
    """
    if clock is None or now is None:
        return 1.0
    span = dur_ms * k
    if span <= 0:
        return 1.0 if (now - clock) * 1000.0 >= delay_ms * k else 0.0
    p = ((now - clock) * 1000.0 - delay_ms * k) / span
    if p >= 1.0:
        return 1.0
    if p <= 0.0:
        return 0.0
    return EASES[ease](p)


def in_time(delay_ms: float, dur_ms: float) -> tuple[float, float]:
    """The delay and the duration of one part of an entrance, so that it ends with the entrance.

    The rows of a cascade start a step after one another, however many there are. A row whose turn
    would end after ``ENTRANCE_MS`` starts as late as still ends by then, together with every row
    after it. A part that would take longer than the whole entrance starts at once and takes all of
    it, no more. So delay plus duration is never past ``ENTRANCE_MS``: an entrance is over by then
    whatever the data and whatever it was asked for, and the opening in ``OPENING_K`` times that, 1.5 s.
    """
    dur = min(max(0.0, dur_ms), ENTRANCE_MS)
    return min(max(0.0, delay_ms), ENTRANCE_MS - dur), dur


def unfold(y: int, h: int, p: float) -> tuple[int, int]:
    """The rows an overlay of ``h`` rows at row ``y`` has open at progress ``p``, as ``(top, height)``.

    It unfolds from its middle row and is never less than its two borders and a row between them.
    """
    if p >= 1.0:
        return y, h
    open_ = min(h, max(3, math.floor(h * p + 0.5)))
    return y + ((h - open_) >> 1), open_


class Roller:
    """Numbers on their way to a new value, by key.

    A key first seen with ``since`` (the clock of its tab's entrance) counts up from 0. After that,
    whenever its value changes, it rolls from where it is to the new value in ``ROLL_MS``: a filter,
    a batch of tokens, a pull. What ``roll`` gives is never outside ``[from, to]``.
    """

    def __init__(self) -> None:
        self._rolls: dict[Hashable, list] = {}      # key -> [from, to, start (s), duration (s), keep]

    def __len__(self) -> int:
        return len(self._rolls)

    @staticmethod
    def _at(r: list, now: float) -> float:
        a, b, start, dur = r[0], r[1], r[2], r[3]
        if a == b or now >= start + dur:
            return b
        if now <= start:
            return a
        v = a + (b - a) * ease_out((now - start) / dur)
        return min(max(v, min(a, b)), max(a, b))

    def roll(self, key: Hashable, value: float, now: float | None, *, since: float | None = None,
             delay_ms: float = 0.0, dur_ms: float = ROLL_MS, k: float = 1.0, keep: bool = False) -> float:
        """The number to show for ``key`` at ``now``, whose value is ``value``.

        With no time (still) that is ``value``, and nothing is remembered. A key seen for the first
        time is at rest at ``value``, unless ``since`` is given: then it counts up from 0, starting
        ``delay_ms`` after ``since`` and taking ``dur_ms`` (both stretched by ``k``), or is at rest
        if that time has passed. A value that changed rolls from the number now shown, in
        ``ROLL_MS``. ``keep`` is for a figure that is on every tab: ``enter`` leaves it alone.
        """
        if now is None:
            return value
        r = self._rolls.get(key)
        if r is None:
            if since is None:
                r = [value, value, now, 0.0, keep]
            else:
                start, dur = since + delay_ms * k / 1000.0, dur_ms * k / 1000.0
                r = [value if now - start > dur else 0.0, value, start, dur, keep]
            self._rolls[key] = r
        elif value != r[1]:
            r[0], r[1], r[2], r[3] = self._at(r, now), value, now, ROLL_MS / 1000.0
        return self._at(r, now)

    def rolling(self, key: Hashable, now: float | None) -> bool:
        """Whether ``key`` is on its way at ``now``."""
        r = self._rolls.get(key)
        return r is not None and now is not None and r[0] != r[1] and now < r[2] + r[3]

    def moving(self, now: float | None) -> bool:
        """Whether any number is on its way at ``now``."""
        return now is not None and any(r[0] != r[1] and now < r[2] + r[3] for r in self._rolls.values())

    def enter(self) -> None:
        """Another tab comes in: its figures count up again. The kept ones go on as they are."""
        self._rolls = {key: r for key, r in self._rolls.items() if r[4]}

    def clear(self) -> None:
        """The opening again: every figure counts up from 0."""
        self._rolls.clear()


class Motion:
    """One frame's time and the clocks it is measured from.

    ``st`` is the ``UiState`` (or anything with its clocks: ``opened_at``, ``entered_at``,
    ``switched_at``, ``switch_dir``, ``switch_from``, ``overlay_at``, ``pulled_at``), ``now`` the
    frame's time on the clock they were taken from, ``roller`` the app's ``Roller``. With no
    state or no time the frame is at rest. A new one is made for every frame: ``busy`` is true
    once anything it was asked for was not at its end, and rules are counted in drawing order.
    """

    __slots__ = ("st", "now", "roller", "busy", "_rules")

    def __init__(self, st=None, now: float | None = None, roller: Roller | None = None) -> None:
        self.st = st
        self.now = now if st is not None else None
        self.roller = roller
        self.busy = False
        self._rules = 0

    @property
    def still(self) -> bool:
        """Nothing moves in this frame: every progress is 1.0."""
        return self.now is None

    @property
    def k(self) -> float:
        """What stretches the entrance: ``OPENING_K`` while it is the opening's, else 1."""
        st = self.st
        return OPENING_K if st is not None and st.entered_at is not None and st.entered_at == st.opened_at else 1.0

    def at(self, clock: float | None, delay_ms: float = 0.0, dur_ms: float = 300.0, ease: str = "out",
           k: float = 1.0) -> float:
        """``progress`` from ``clock`` at this frame's time. Anything short of 1.0 makes the frame ``busy``."""
        now = self.now
        if now is None or clock is None:
            return 1.0
        p = progress(clock, now, delay_ms, dur_ms, ease, k=k)
        if p < 1.0:
            self.busy = True
        return p

    def opening(self, delay_ms: float = 0.0, dur_ms: float = 300.0, ease: str = "out") -> float:
        """Since the opening (the start, or ``r``): the water fills, the chrome arrives."""
        return 1.0 if self.now is None else self.at(self.st.opened_at, delay_ms, dur_ms, ease)

    def entrance(self, delay_ms: float = 0.0, dur_ms: float = 300.0, ease: str = "out") -> float:
        """Since the tab on screen came in, at the opening or by a switch. At the opening it plays 1.5x slower.
        Whatever the delay, it has ended ``ENTRANCE_MS`` after the tab came in (``in_time``)."""
        if self.now is None:
            return 1.0
        return self.at(self.st.entered_at, *in_time(delay_ms, dur_ms), ease, self.k)

    def switch(self, delay_ms: float = 0.0, dur_ms: float = SWITCH_MS, ease: str = "out") -> float:
        """Since the tab was switched."""
        return 1.0 if self.now is None else self.at(self.st.switched_at, delay_ms, dur_ms, ease)

    def overlay(self, delay_ms: float = 0.0, dur_ms: float = OVERLAY_MS, ease: str = "out") -> float:
        """Since an overlay opened."""
        return 1.0 if self.now is None else self.at(self.st.overlay_at, delay_ms, dur_ms, ease)

    def pull(self, device: str, delay_ms: float = 0.0, dur_ms: float = PULSE_MS, ease: str = "out") -> float:
        """Since a pull from ``device`` landed; 1.0 for a device nothing was pulled from."""
        return 1.0 if self.now is None else self.at(self.st.pulled_at.get(device), delay_ms, dur_ms, ease)

    def rule(self) -> float:
        """The progress of the next section rule: each starts ``RULE_GAP_MS`` after the one drawn before it."""
        if self.now is None:
            return 1.0
        n = self._rules
        self._rules = n + 1
        return self.entrance(n * RULE_GAP_MS, RULE_MS)

    def roll(self, key: Hashable, value: float, delay_ms: float = 0.0, dur_ms: float = ROLL_MS, *,
             keep: bool = False) -> float:
        """The number to show for ``key``: it counts up with the tab's entrance, then rolls to every new value."""
        now, roller = self.now, self.roller
        if now is None or roller is None:
            return value
        delay_ms, dur_ms = in_time(delay_ms, dur_ms)
        v = roller.roll(key, value, now, since=self.st.entered_at, delay_ms=delay_ms, dur_ms=dur_ms, k=self.k, keep=keep)
        if roller.rolling(key, now):
            self.busy = True
        return v


REST = Motion()
"""The frame at rest: every progress 1.0, every number its value. The default of the draw functions."""
