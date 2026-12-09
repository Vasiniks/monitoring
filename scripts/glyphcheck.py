#!/usr/bin/env python3
"""Print agentmon's drawing characters so you can see how a terminal shows them.

    python3 scripts/glyphcheck.py            # the normal character set
    python3 scripts/glyphcheck.py --basic    # the set for the old Windows console

Look for gaps between the rows of the big number and the chart, box edges that
do not meet, and boxes or question marks where a symbol should be.

The octant and sextant rows are the sub-cell pixels of the ring, the activity squares
and the water. Every character should be small blocks on one grid shared with its
neighbours. Boxes, question marks, blanks, or characters narrower or shifted against the
rest mean this terminal needs a coarser set: AGENTMON_GLYPHS=sextant, quadrant or half.
Standard library only, so it runs anywhere Python 3.8+ does.
"""
import os
import sys

FONT = {
    "0": [" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "1": ["  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "2": [" ### ", "#   #", "    #", " ### ", "#    ", "#    ", "#####"],
    "3": ["#### ", "    #", "    #", " ### ", "    #", "    #", "#### "],
    "4": ["#   #", "#   #", "#   #", "#####", "    #", "    #", "    #"],
    "5": ["#####", "#    ", "#    ", "#### ", "    #", "    #", "#### "],
    "6": [" ### ", "#    ", "#    ", "#### ", "#   #", "#   #", " ### "],
    "7": ["#####", "    #", "   # ", "  #  ", "  #  ", "  #  ", "  #  "],
    "8": [" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "],
    "9": [" ### ", "#   #", "#   #", " ####", "    #", "    #", " ### "],
    ".": ["  ", "  ", "  ", "  ", "  ", "##", "##"],
    "B": ["#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "],
}

# Line-drawn number for terminals whose fonts leave gaps between block rows (macOS Terminal.app).
LINES = {
    "0": ["┏━┓", "┃ ┃", "┗━┛"], "1": ["╺┓ ", " ┃ ", "╺┻╸"], "2": ["╺━┓", "┏━┛", "┗━╸"], "3": ["╺━┓", " ━┫", "╺━┛"],
    "4": ["╻ ╻", "┗━┫", "  ╹"], "5": ["┏━╸", "┗━┓", "╺━┛"], "6": ["┏━╸", "┣━┓", "┗━┛"], "7": ["╺━┓", "  ┃", "  ╹"],
    "8": ["┏━┓", "┣━┫", "┗━┛"], "9": ["┏━┓", "┗━┫", "╺━┛"], ".": [" ", " ", "•"], "B": ["┳━┓", "┣━┫", "┻━┛"],
}

# The sub-cell characters. Octants are Unicode 16: the block U+1CD00..U+1CDE5, and eight patterns
# encoded outside it that a terminal can get wrong while the block itself is right.
OCTANTS = [chr(c) for c in range(0x1CD00, 0x1CDE6)] + [
    chr(c) for c in (0x1CEA8, 0x1CEAB, 0x1CEA3, 0x1CEA0, 0x1FB82, 0x1FB85, 0x1FBE6, 0x1FBE7)]
SEXTANTS = [chr(c) for c in range(0x1FB00, 0x1FB3C)]  # Unicode 13
GLYPH_SETS = ("octant", "sextant", "quadrant", "half")

UNICODE = {"bar": "━", "track": "─", "spark": "▁▂▃▄▅▆▇█"}
BASIC = {"bar": "█", "track": "░", "spark": " ░░▒▒▓▓█"}  # only characters every Windows console font has


def big(text):
    """4 rows; each cell is two stacked pixels: ▀ top, ▄ bottom, █ both."""
    rows, prev = [""] * 4, None
    for ch in text:
        px = [" " * len(FONT[ch][0])] + FONT[ch]
        gap = "" if prev is None else " " if "." in (ch, prev) else "  "
        for r in range(4):
            top, bot = px[2 * r], px[2 * r + 1]
            rows[r] += gap + "".join(
                "█" if t != " " and b != " " else "▀" if t != " " else "▄" if b != " " else " " for t, b in zip(top, bot))
        prev = ch
    return rows


def big_lines(text):
    return [" ".join(LINES[ch][r] for ch in text) for r in range(3)]


def legacy_console(env, platform):
    """The old Windows console (conhost)."""
    return platform == "win32" and not any(env.get(k) for k in ("WT_SESSION", "TERM_PROGRAM", "TERM", "ConEmuANSI"))


def detect_glyphs(env, platform, encoding, cfg_value="auto"):
    """The sub-cell set agentmon would draw with. A copy of the rules in src/agentmon/tui/glyphs.py."""
    for choice in (cfg_value, env.get("AGENTMON_GLYPHS")):
        choice = str(choice or "").strip().lower()
        if choice in GLYPH_SETS:
            return choice
    term = env.get("TERM") or ""
    program = env.get("TERM_PROGRAM") or ""
    if (legacy_console(env, platform) or "utf" not in (encoding or "").lower()
            or program == "Apple_Terminal" or term.startswith("rxvt")):
        return "half"
    try:
        vte = int(env.get("VTE_VERSION") or 0)
    except ValueError:
        vte = 0
    if (program in ("ghostty", "WezTerm", "rio") or term == "xterm-kitty" or env.get("KITTY_WINDOW_ID")
            or term.startswith("foot") or vte >= 7800):
        return "octant"
    if term.startswith("xterm") and not program:
        return "half"
    return "sextant"


def detect_hero_font(env, platform):
    """How agentmon would draw the big number. A copy of the rule in src/agentmon/tui/glyphs.py."""
    if (env.get("TERM_PROGRAM") == "Apple_Terminal" or env.get("AGENTMON_HERO") == "lines"
            or legacy_console(env, platform)):
        return "lines"
    return "blocks"


def auto_choice(env, platform, encoding):
    """What agentmon would pick on its own: (number style, character set)."""
    plain = legacy_console(env, platform) or "utf" not in (encoding or "").lower()
    return detect_hero_font(env, platform), "basic" if plain else "unicode"


def main():
    basic = "--basic" in sys.argv
    g = BASIC if basic else UNICODE
    if os.name == "nt":
        os.system("")  # makes the Windows console process colour codes
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    def c(n):
        return f"\033[38;5;{n}m"

    X, WHITE, ORANGE, DIM, MUTED, GREEN = "\033[0m", c(255), c(209), c(239), c(245), c(78)
    SERIES = [c(209), c(75), c(141), c(42), c(69)]
    W = 64

    def row(text="", visible=None):
        n = len(visible if visible is not None else text)
        return f"{DIM}│{X} {text}{' ' * (W - 3 - n)}{DIM}│{X}"

    def title(name, first=False):
        left = "┌" if first else "├"
        right = "┐" if first else "┤"
        return f"{DIM}{left} {X}{ORANGE}{name}{X}{DIM} {'─' * (W - 4 - len(name))}{right}{X}"

    out = [title("ALL-TIME TOKENS", first=True), row()]
    for line in big("48.7B"):
        digits, unit = line[:-5], line[-5:]
        out.append(row(f" {WHITE}{digits}{ORANGE}{unit}{X}", " " + line))
    out.append(row())
    out.append(row(f"{MUTED}line version, used in macOS Terminal.app:{X}", "line version, used in macOS Terminal.app:"))
    for line in big_lines("48.7B"):
        out.append(row(f" {WHITE}{line[:-4]}{ORANGE}{line[-4:]}{X}", " " + line))
    out.append(row())
    widths = [36, 12, 6, 3, 2]
    bar = "".join(f"{SERIES[i]}{'█' * w}" for i, w in enumerate(widths))
    out.append(row(f" {bar}{X}", " " + "█" * sum(widths)))
    out.append(title("Activity · tokens per day"))
    heights = [3, 5, 4, 2, 6, 5, 7, 6, 4, 8, 7, 5, 6, 8, 7, 3, 6]
    for level in range(8, 0, -1):
        cells = "".join(f"{SERIES[0] if h - level < 3 else SERIES[1]}██{X} " if h >= level else "   " for h in heights)
        out.append(row(f" {DIM}│{X} {cells}", "  │ " + "   " * len(heights)))
    out.append(row(f" {DIM}┼{'─' * 52}{X}", " ┼" + "─" * 52))
    out.append(title("Quotas and trends"))
    for name, pct, col in [("5h window", 18, c(203)), ("weekly", 59, GREEN)]:
        n = round(pct / 100 * 24)
        out.append(row(f"{name:<11}{col}{g['bar'] * n}{DIM}{g['track'] * (24 - n)}{X}  {col}{pct:>3}%{X}",
                       f"{name:<11}" + "x" * 24 + f"  {pct:>3}%"))
    levels = [0, 1, 2, 3, 4, 5, 6, 7, 6, 5, 4, 3, 2, 1, 0, 2, 4, 6, 7, 5, 3]
    spark = "".join(g["spark"][i] for i in levels)
    out.append(row(f"30 days    {c(75)}{spark}{X}", f"30 days    {spark}"))
    sym = "● ■ ▲ ▼ ↑ ↓ · × …  ─ │ ┌ ┐ └ ┘ ├ ┤ ┼"
    out.append(row(f"symbols    {sym}", f"symbols    {sym}"))
    out.append(title("Octants · U+1CD00-U+1CDE5, Unicode 16"))
    block, extra = "".join(OCTANTS[:230]), "".join(OCTANTS[230:])
    for i in range(0, 230, 58):
        line = block[i:i + 58]
        out.append(row(f" {c(75)}{line}{X}", " " + line))
    out.append(row(f" {c(75)}{extra}{X}  {MUTED}the eight octants outside that block{X}",
                   f" {extra}  the eight octants outside that block"))
    out.append(title("Sextants · U+1FB00-U+1FB3B, Unicode 13"))
    for i in range(0, 60, 30):
        line = "".join(SEXTANTS[i:i + 30])
        out.append(row(f" {c(75)}{line}{X}", " " + line))
    out.append(f"{DIM}└{'─' * (W - 2)}┘{X}")

    env = {k: os.environ.get(k, "") for k in ("TERM_PROGRAM", "TERM", "WT_SESSION")}
    number, chars = auto_choice(os.environ, sys.platform, sys.stdout.encoding)
    glyphs = detect_glyphs(os.environ, sys.platform, sys.stdout.encoding)
    print("\n".join(out))
    print(f"{MUTED}agentmon would use here: {glyphs} glyphs, {number} number, {chars} characters{X}")
    print(f"{MUTED}set: {'basic' if basic else 'unicode'} · encoding: {sys.stdout.encoding} · "
          f"TERM_PROGRAM={env['TERM_PROGRAM'] or '-'} TERM={env['TERM'] or '-'} "
          f"WT_SESSION={'yes' if env['WT_SESSION'] else '-'}{X}")


if __name__ == "__main__":
    main()
