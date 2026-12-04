"""Colors shared by every view, so a harness always looks the same."""

from __future__ import annotations

from textual.theme import Theme

HARNESS_COLORS = {
    "claude": "#E8875F",
    "opencode": "#5AB0F6",
    "codex": "#19C39B",
    "muse": "#B392FF",
    "gemini": "#4C8DF6",
    "qwen": "#8C7CFF",
    "antigravity": "#2BD4A8",
}
FALLBACK = ["#F7768E", "#E0AF68", "#9ECE6A", "#73DACA", "#FF9E64", "#7DCFFF"]

HARNESS_NAMES = {
    "claude": "Claude Code",
    "opencode": "OpenCode",
    "codex": "Codex",
    "muse": "Muse",
    "gemini": "Gemini CLI",
    "qwen": "Qwen Code",
    "antigravity": "Antigravity",
}

HARNESS_ORDER = list(HARNESS_COLORS)

# Heatmap / intensity scale (dark → hot).
HEAT = ["#1E2230", "#2B2A57", "#4B2F8F", "#7E3BAA", "#B9468F", "#EB6272", "#FF9459", "#FFC857"]

ACCENT = "#FF7A59"
MUTED = "#6B7394"
DIM = "#3A4057"
GOOD = "#5EE3A1"
WARN = "#FFC857"
BAD = "#FF5F7E"

AGENTMON_THEME = Theme(
    name="agentmon",
    primary="#7AA2F7",
    secondary="#B392FF",
    accent=ACCENT,
    foreground="#D8DEF5",
    background="#0D1017",
    surface="#141925",
    panel="#1B2130",
    success=GOOD,
    warning=WARN,
    error=BAD,
    dark=True,
    variables={
        "footer-key-foreground": ACCENT,
        "block-cursor-background": "#2A3350",
        "block-cursor-foreground": "#FFFFFF",
        "block-cursor-text-style": "none",
        "datatable--header-background": "#141925",
    },
)


def hcolor(harness: str | None) -> str:
    if not harness:
        return MUTED
    if harness in HARNESS_COLORS:
        return HARNESS_COLORS[harness]
    return FALLBACK[sum(map(ord, harness)) % len(FALLBACK)]


def color_for_key(key: str) -> str:
    """Stable color for arbitrary keys (models, projects)."""
    palette = ["#7AA2F7", "#B392FF", "#E8875F", "#19C39B", "#F7768E", "#E0AF68", "#73DACA", "#FF9E64",
               "#7DCFFF", "#C0CAF5", "#9ECE6A", "#FF7AB6"]
    return palette[sum(map(ord, key or "")) % len(palette)]


def lighten(hex_color: str, amount: float = 0.35) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
    return f"#{r:02X}{g:02X}{b:02X}"


def blend(a: str, b: str, t: float) -> str:
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i : i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i : i + 2], 16) for i in (0, 2, 4)]
    c = [int(x + (y - x) * t) for x, y in zip(ca, cb)]
    return "#" + "".join(f"{v:02X}" for v in c)


def heat(fraction: float) -> str:
    if fraction <= 0:
        return HEAT[0]
    idx = 1 + min(len(HEAT) - 2, int(fraction * (len(HEAT) - 1)))
    return HEAT[idx]
