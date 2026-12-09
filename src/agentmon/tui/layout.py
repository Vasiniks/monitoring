"""Where the dashboard's sections go at a terminal size.

At 180 x 52 this is the mockup: the rows of the table in mockups/v4/r6-fish/NOTES.md ("Main
column") and the columns of its constants (``LX``, ``LW``, ``PIE``, ``SX`` at
mockups/v4/r6-fish/index.html lines 827-829 and 855).

    rows 0-1    the top bar and the filter bar
    rows 3-16   all time: the rule, the number on rows 5-14, the ring on rows 4-16
    rows 15-18  water under the number
    rows 19-27  activity
    rows 29-45  models: the rule, an empty row, five charts of three rows
    rows 46-50  the tank, across the whole width
    row 51      the key bar

A shorter terminal gives up, in this order: the tank; the water under the number (never the
rows the ring stands on); the model charts, from five down to two; the ring, and its legend
with it; the block digits of the number, for the three rows of line digits and an empty row
under them; and, under 30 rows, the calendar. While the calendar shows there are two charts
at least. Under 18 rows two charts do not fit: then the number keeps its block digits while
they fit, with one chart if there is room for it, and under nine rows nothing is shown.

What comes later in that order is kept first: the number in blocks if two charts fit under
it, then the ring, then as many charts as fit. Rows left over go to the water under the
number, then to the tank, which takes all there are in a taller terminal.

The side column is the last 46 columns, from 140 columns up, and the main column stops two
cells before it. The ring needs a main column of 100 and its legend one of 128. Under 100
columns the margins are two cells instead of four.
"""

from __future__ import annotations

Rect = tuple[int, int, int, int]    # x, y, width, height

SECTIONS = ("hero", "ring", "legend", "calendar", "models", "side", "tank")

SIDE_W = 46             # the side column with its margins: the text is 42 wide, two cells in
SIDE_MIN_COLS = 140     # the terminal width from which the side column shows
MAIN_MIN = 24           # a main column narrower than this shows nothing
RING_MIN = 100          # the main column's width from which the ring shows: 74 for 48.71B, a cell, 25
LEGEND_MIN = 128        # and from which its legend does: the mockup's main column

TOP = 3                             # the row of the first rule
HERO_ROWS = 12                      # the rule, an empty row, the number in blocks and its shadow
HERO_LINES_ROWS = 6                 # the rule, an empty row, three rows of line digits, an empty row
HERO_LEAST = 5                      # the same without the last empty row: under this nothing shows
RING_AT, RING_W, RING_H = 79, 25, 13    # the ring's box, from the main column's left edge, one row under the rule
LEGEND_AT, LEGEND_W, LEGEND_H = 108, 20, 9
WATER_ROWS = 4                      # open rows under the number, at most
CALENDAR_ROWS = 9
CALENDAR_MIN_ROWS = 30              # the terminal height under which the calendar goes
MODELS_MOST, MODELS_LEAST = 5, 2


def main_span(cols: int) -> tuple[int, int]:
    """The main column at this terminal width: its first column and its width."""
    if cols >= SIDE_MIN_COLS:
        return 4, cols - SIDE_W - 6
    margin = 4 if cols >= 100 else 2
    return margin, cols - 2 * margin


def models_rows(n: int) -> int:
    """The rows ``n`` model charts take: the rule, an empty row and three rows each (the axis is on the last)."""
    return 2 + 3 * n


def dashboard_layout(cols: int, rows: int) -> dict[str, Rect | None]:
    """The rectangle of each section of the dashboard, or ``None`` for one that is not shown.

    ``hero`` is the title rule and the number under it; the rule itself is drawn across the
    whole main column (``main_span``). ``side`` holds live, quotas and sync. ``tank`` is water
    with nothing in it. No two rectangles share a cell, and all lie between the filter bar and
    the key bar.
    """
    out: dict[str, Rect | None] = dict.fromkeys(SECTIONS)
    lx, width = main_span(cols)
    foot = rows - 1                                     # the key bar's row
    if width < MAIN_MIN or foot - TOP < HERO_LEAST:
        return out

    blocks_fit = foot - TOP >= HERO_ROWS
    ring_fits = blocks_fit and width >= RING_MIN and foot >= TOP + 1 + RING_H
    calendar = rows >= CALENDAR_MIN_ROWS

    def fits(blocks: bool, ring: bool, n: int, water: int = 0) -> int | None:
        """The row after everything, if it all fits above the key bar."""
        y = TOP + (HERO_ROWS if blocks else HERO_LINES_ROWS) + water
        y = max(y, TOP + 1 + RING_H) if ring else y     # the ring ends two rows under the number
        y += CALENDAR_ROWS if calendar else 0
        y += (1 if calendar else 0) + models_rows(n) if n else 0
        return y if y <= foot else None

    # what is kept first comes first: the blocks, then the ring, then the most charts
    plans = [(blocks, ring, n)
             for blocks in ((True, False) if blocks_fit else (False,))
             for ring in ((True, False) if blocks and ring_fits else (False,))
             for n in range(MODELS_MOST, MODELS_LEAST - 1, -1)]
    blocks, ring, n = next((plan for plan in plans if fits(*plan)), (blocks_fit, ring_fits, 0))
    if not n:                                           # two charts fit in no way (under 18 rows): one, or none
        n = 1 if fits(blocks, ring, 1) else 0
    hero_h = HERO_ROWS if blocks else min(HERO_LINES_ROWS, foot - TOP)
    water = max((w for w in range(WATER_ROWS + 1) if fits(blocks, ring, n, w)), default=0)

    ring_x = lx + (RING_AT if width >= LEGEND_MIN else width - RING_W)
    out["hero"] = (lx, TOP, ring_x - lx - 1 if ring else width, hero_h)
    if ring:
        out["ring"] = (ring_x, TOP + 1, RING_W, RING_H)
        if width >= LEGEND_MIN:
            out["legend"] = (lx + LEGEND_AT, TOP + 3, LEGEND_W, LEGEND_H)
    y = TOP + hero_h + water
    y = max(y, TOP + 1 + RING_H) if ring else y
    if calendar:
        out["calendar"] = (lx, y, width, CALENDAR_ROWS)
        y += CALENDAR_ROWS
    if n:
        y += 1 if calendar else 0
        out["models"] = (lx, y, width, models_rows(n))
        y += models_rows(n)
    end = min(y, foot)

    if cols >= SIDE_MIN_COLS:
        out["side"] = (cols - SIDE_W, TOP - 1, SIDE_W, end - (TOP - 1))
    if foot > end:
        out["tank"] = (0, end, cols, foot - end)
    return out
