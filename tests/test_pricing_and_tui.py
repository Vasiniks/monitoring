import pytest

from agentmon import pricing
from agentmon.query import fmt_cost, fmt_tokens


@pytest.mark.parametrize("model,inp,out", [
    ("claude-opus-5-5", 4, 20),
    ("claude-fable-5-2", 8, 40),
    ("claude-sonnet-5-5", 2, 10),
    ("claude-haiku-5-5", 0.10, 0.50),
    ("claude-opus-4-5-20251101", 5, 25),
    ("claude-opus-4-20250514", 15, 75),
    ("claude-3-5-sonnet-20241022", 3, 15),
    ("claude-opus-4-6[1m]", 5, 25),
])
def test_claude_prices(model, inp, out):
    p = pricing.claude_price(model)
    assert p is not None and (p.input, p.output) == (inp, out)


def test_cost_math_and_unknown():
    assert pricing.cost("claude-opus-5-5", input=1_000_000, output=1_000_000) == pytest.approx(24.0)
    assert pricing.cost("claude-opus-5-5", output=1_000_000, fast=True) == pytest.approx(40.0)
    assert pricing.cost("claude-opus-5-5", cache_read=1_000_000) == pytest.approx(0.20)
    assert pricing.cost("<synthetic>") is None
    assert pricing.cost("totally-unknown-model", input=5) is None


def test_overrides():
    pricing.set_overrides({"my-model": {"input": 1, "output": 2}})
    try:
        assert pricing.cost("my-model", input=1_000_000, output=1_000_000) == pytest.approx(3.0)
    finally:
        pricing.set_overrides({})


def test_formatters():
    # as the mockup's fmtTokens (mockups/v4/shared/data.js): B, M, K; one decimal below 100, none from 100 up
    assert fmt_tokens(1234) == "1.2K"
    assert fmt_tokens(99_940) == "99.9K"
    assert fmt_tokens(100_000) == "100K"
    assert fmt_tokens(812_400) == "812K"
    assert fmt_tokens(244_300_000) == "244M"
    assert fmt_tokens(12_500_000_000) == "12.5B"
    assert fmt_tokens(999) == "999"
    assert fmt_tokens(0) == "0" and fmt_tokens(None) == "0"
    assert fmt_cost(0) == "–"
    assert fmt_cost(1234.5) == "$1,234"


async def test_tui_demo_smoke():
    """Every tab renders, filters apply and the detail modal opens."""
    from agentmon.tui.app import AgentMon
    from agentmon.tui.screens import SessionDetail

    app = AgentMon(demo=True)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause(0.2)
        for key in "123456":
            await pilot.press(key)
            await pilot.pause(0.05)
        await pilot.press("1")
        await pilot.press("t")  # 30d -> 90d
        assert app.filters.range == "90d"
        await pilot.press("m")
        assert app.metric == "cost"
        await pilot.click("#top-models", offset=(6, 1))
        await pilot.pause(0.1)
        assert app.filters.models and len(app.filters.models) == 1
        await pilot.press("c")
        assert app.filters.models is None
        await pilot.press("2")
        await pilot.pause(0.1)
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert isinstance(app.screen, SessionDetail)
        await pilot.press("escape")
