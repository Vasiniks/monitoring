"""The colour tokens of the r6 design: one table, one job per token.

Every colour on screen is a token from ``C`` or ``mix(a, b, t)`` of two tokens.
"""

from __future__ import annotations

from functools import lru_cache

# Harness data only, including the fish of a live session. Any pair can touch.
HARNESS: dict[str, str] = {
    "claude": "#BE5F04",
    "opencode": "#5480DE",
    "codex": "#83A64A",
    "muse": "#A65CAB",
    "gemini": "#00ACB8",
}

C: dict = {
    "bg0": "#0A0F14",     # ground, and the water at depth
    "bg1": "#11161D",     # top bar, key bar, overlays, selected row
    "bg2": "#1B2129",     # empty part of a meter, an empty day, the number's shadow
    "bg3": "#272E38",     # data outside the range
    "fg0": "#E9EDF2",     # key numbers and names
    "fg1": "#AFB8C4",     # text and titles
    "fg2": "#6F7A88",     # labels, axes, hints
    "rule": "#2F3742",    # section rules
    "accent": "#F4A9B6",  # what is selected, the unit letter, today
    **HARNESS,
    "warn": "#F4CD4B",    # a quota at 75%
    "over": "#E0364A",    # a quota at 90%
    "water": "#0D1B27",   # the water under the top bars; fades to bg0 toward the bottom
    "fish": "#86A7BD",    # life with no harness
    "bubble": "#C6D7E6",  # bubbles
    "harness": HARNESS,
}

_MIX: dict[tuple[str, str, int], str] = {}
_MIX_MAX = 30000


@lru_cache(maxsize=4096)
def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def mix(a: str, b: str, t: float) -> str:
    """Blend ``a`` toward ``b`` by ``t`` (0..1), linear in sRGB. ``t`` snaps to hundredths."""
    step = int(min(1.0, max(0.0, t)) * 100 + 0.5)
    if step <= 0:
        return a
    if step >= 100:
        return b
    key = (a, b, step)
    v = _MIX.get(key)
    if v is None:
        t = step / 100
        v = "#%02X%02X%02X" % tuple(int(p + (q - p) * t + 0.5) for p, q in zip(_rgb(a), _rgb(b)))
        if len(_MIX) >= _MIX_MAX:
            _MIX.clear()
        _MIX[key] = v
    return v


def harness_color(h: str | None) -> str:
    """The colour of a harness; one outside the five is plain text colour."""
    return HARNESS.get(h, C["fg1"])
