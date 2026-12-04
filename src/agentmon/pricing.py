"""List-price cost estimates (USD per million tokens).

Claude Code on a subscription doesn't bill per token, so for Claude we show what
the same traffic would cost at API list prices ("est."). OpenCode records its own
cost per message, which we use as-is ("reported").

Override or extend in config.toml:

    [pricing."my-model"]
    input = 1.0
    output = 4.0
    cache_read = 0.1
    cache_write = 1.25
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    cache_write_5m: float
    cache_write_1h: float


def _p(inp: float, out: float, read: float | None = None) -> Price:
    return Price(inp, out, read if read is not None else inp * 0.1, inp * 1.25, inp * 2.0)


# Claude: (family, major, minor) -> price. Minor None = any minor.
CLAUDE: dict[tuple[str, int, int | None], Price] = {
    ("fable", 5, 2): _p(8, 40, 0.20),
    ("fable", 5, 1): _p(10, 50, 0.25),
    ("fable", 5, 0): _p(10, 50, 1.0),
    ("mythos", 5, 2): _p(8, 40, 0.20),
    ("mythos", 5, 1): _p(10, 50, 0.25),
    ("mythos", 5, 0): _p(10, 50, 1.0),
    ("opus", 5, 5): _p(4, 20, 0.20),
    ("opus", 5, 0): _p(5, 25),
    ("opus", 4, 8): _p(5, 25),
    ("opus", 4, 7): _p(5, 25),
    ("opus", 4, 6): _p(5, 25),
    ("opus", 4, 5): _p(5, 25),
    ("opus", 4, 1): _p(15, 75),
    ("opus", 4, 0): _p(15, 75),
    ("opus", 3, None): _p(15, 75),
    ("sonnet", 5, 5): _p(2, 10, 0.10),
    ("sonnet", 5, 0): _p(2, 10),
    ("sonnet", 4, None): _p(3, 15),
    ("sonnet", 3, None): _p(3, 15),
    ("haiku", 5, 5): _p(0.10, 0.50, 0.01),
    ("haiku", 4, 5): _p(1, 5),
    ("haiku", 3, 5): _p(0.8, 4),
    ("haiku", 3, None): _p(0.25, 1.25),
}

# Rough OpenAI list prices for Codex estimates (cached input = cache_read).
OPENAI: list[tuple[str, Price]] = [
    ("gpt-5-mini", Price(0.25, 2.0, 0.025, 0.0, 0.0)),
    ("gpt-5-nano", Price(0.05, 0.4, 0.005, 0.0, 0.0)),
    ("gpt-5", Price(1.25, 10.0, 0.125, 0.0, 0.0)),
    ("o3", Price(2.0, 8.0, 0.5, 0.0, 0.0)),
    ("o4-mini", Price(1.1, 4.4, 0.275, 0.0, 0.0)),
    ("gpt-4.1", Price(2.0, 8.0, 0.5, 0.0, 0.0)),
]

_CLAUDE_NEW = re.compile(r"(fable|mythos|opus|sonnet|haiku)-(\d)(?:[-.](\d{1,2}))?(?!\d)")
_CLAUDE_OLD = re.compile(r"claude-(\d+)(?:[-.](\d))?-(opus|sonnet|haiku)")

_overrides: dict[str, Price] = {}


def set_overrides(table: dict[str, dict]) -> None:
    _overrides.clear()
    for name, v in (table or {}).items():
        try:
            inp = float(v.get("input", 0))
            cw = float(v.get("cache_write", inp * 1.25))
            _overrides[name.lower()] = Price(
                inp,
                float(v.get("output", 0)),
                float(v.get("cache_read", inp * 0.1)),
                cw,
                float(v.get("cache_write_1h", cw * 1.6)),
            )
        except (TypeError, ValueError, AttributeError):
            continue


def claude_price(model: str) -> Price | None:
    m = (model or "").lower()
    if m in _overrides:
        return _overrides[m]
    family = major = minor = None
    if mm := _CLAUDE_OLD.search(m):
        major, minor, family = int(mm.group(1)), int(mm.group(2) or 0), mm.group(3)
    elif mm := _CLAUDE_NEW.search(m):
        family, major = mm.group(1), int(mm.group(2))
        minor = int(mm.group(3) or 0)
    if family is None:
        return None
    return CLAUDE.get((family, major, minor)) or CLAUDE.get((family, major, None))


def openai_price(model: str) -> Price | None:
    m = (model or "").lower()
    if m in _overrides:
        return _overrides[m]
    for prefix, price in OPENAI:
        if m.startswith(prefix):
            return price
    return None


def price_for(model: str) -> Price | None:
    m = (model or "").lower()
    if m in _overrides:
        return _overrides[m]
    if "claude" in m or _CLAUDE_NEW.search(m):
        return claude_price(m)
    return openai_price(m)


def cost(
    model: str,
    *,
    input: int = 0,
    output: int = 0,
    cache_read: int = 0,
    cache_write_5m: int = 0,
    cache_write_1h: int = 0,
    fast: bool = False,
) -> float | None:
    """USD at list price, or None if we don't know the model."""
    p = price_for(model)
    if p is None:
        return None
    usd = (
        input * p.input
        + output * p.output
        + cache_read * p.cache_read
        + cache_write_5m * p.cache_write_5m
        + cache_write_1h * p.cache_write_1h
    ) / 1_000_000
    return usd * (2.0 if fast else 1.0)
