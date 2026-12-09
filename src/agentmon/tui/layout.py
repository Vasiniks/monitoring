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

A smaller terminal gives up, in this order: the tank; the water under the number (never the
rows the ring stands on); the model charts, from five down to two; and, under 30 rows, the
calendar. If the charts still do not fit they go down to one, without the empty row above
it, and then go. Rows left over go to the charts first, then to the water under the number,
then to the tank, which takes all there are in a taller terminal.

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
HERO_ROWS = 12                      # the rule, an empty row, the number and its shadow
HERO_LEAST = 5                      # the rule, an empty row and three rows of line digits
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

    hero_h = min(HERO_ROWS, foot - TOP)
    ring = width >= RING_MIN and foot >= TOP + 1 + RING_H
    ring_x = lx + (RING_AT if width >= LEGEND_MIN else width - RING_W)
    out["hero"] = (lx, TOP, ring_x - lx - 1 if ring else width, hero_h)
    if ring:
        out["ring"] = (ring_x, TOP + 1, RING_W, RING_H)
        if width >= LEGEND_MIN:
            out["legend"] = (lx + LEGEND_AT, TOP + 3, LEGEND_W, LEGEND_H)
    end = TOP + hero_h                                  # the first row under what is placed so far

    if hero_h == HERO_ROWS:
        under = TOP + 1 + RING_H if ring else end       # the first row under the number and the ring
        calendar = rows >= CALENDAR_MIN_ROWS

        def fits(n: int, water: int, gap: int = 1) -> int | None:
            """The row after everything with ``n`` charts and ``water`` rows under the number, if it fits."""
            y = max(end + water, under)
            y += CALENDAR_ROWS if calendar else 0
            y += (gap if calendar else 0) + models_rows(n) if n else 0
            return y if y <= foot else None

        n, gap = next(((n, 1) for n in range(MODELS_MOST, MODELS_LEAST - 1, -1) if fits(n, 0)), (0, 1))
        if not n:
            n, gap = next(((1, gap) for gap in (1, 0) if fits(1, 0, gap)), (0, 1))
        water = max(w for w in range(WATER_ROWS + 1) if fits(n, w, gap)) if fits(n, 0, gap) else 0
        y = max(end + water, under)
        if calendar and y + CALENDAR_ROWS <= foot:
            out["calendar"] = (lx, y, width, CALENDAR_ROWS)
            y += CALENDAR_ROWS
        if n:
            y += gap if calendar else 0
            out["models"] = (lx, y, width, models_rows(n))
            y += models_rows(n)
        end = min(y, foot)

    if cols >= SIDE_MIN_COLS:
        out["side"] = (cols - SIDE_W, TOP - 1, SIDE_W, end - (TOP - 1))
    if foot > end:
        out["tank"] = (0, end, cols, foot - end)
    return out
