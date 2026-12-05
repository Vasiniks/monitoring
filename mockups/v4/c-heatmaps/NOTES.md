# C · Heatmaps and maps

An analytics take on agentmon built from density visuals: when did tokens happen (calendar, punch card),
where did they go (treemap, sunburst), and how fast (braille area chart). Calm palette, one accent, every
chart linked to one time cursor.

Open `index.html` (works from the server or `file://`). Press `?` for keys.

## Dashboard layout (180 x 52 cells)

```
row 0   logo chip · tabs 1-6 · ● live · ⇅ synced · clock
row 1   HARNESS chips · RANGE · DEVICE · VIEW Daily/Hourly
        ┌ ALL-TIME TOKENS (big digits) ┐┌ MIX sunburst ┐┌ LIVE NOW ┐
        ├ ACTIVITY braille area+crosshair┤│ + legend     │├ QUOTAS   ┤
        ├ CALENDAR 53 weeks (daily)  or  PUNCH CARD big (hourly) ┤├ ALERTS ┤
        ├ PUNCH CARD small (daily) or    ┤├ PROJECTS treemap ┤   ├ DEVICES ┤
        │ HISTORY 1px/day (hourly)       ││                  │   ├ FEED    ┤
row 51  key hints
```

- **All-time tokens**: 6x10 pixel font drawn with half blocks (5 rows), white digits, unit letter in accent.
  Counts up on load. Next to it: exact count that ticks with live usage, days, sessions, cost, 30d/7d/24h with
  change, and a braille sparkline of the current token rate. Under it a stacked share bar (eighth-block
  boundaries) by harness, or by model when one harness is selected.
- **Activity**: braille area + line (2x4 dots per cell), dotted braille gridlines, dashed average line,
  y ticks on `┤`. The crosshair is a `│` column (tinted background where it crosses data), a `┄` guide to
  the axis, accent tags on both axes, and a readout in the header. When idle it walks one point every 0.45 s.
- **Calendar** (daily view): 53 weeks x 7 days, weeks as columns. Each day is two cells; default glyph pair
  `█▊` leaves a thin gutter between weeks. 9-step quantile ramp (navy → plum → coral → peach; harness colour
  ramp when filtered). Cells fill in week by week on load, a scan column sweeps every 15 s, today pulses.
  Right column: last-365-days summary. Legend row doubles as the cursor readout.
  `c` cycles glyphs: columns `█▊`, tiles `▇▇`, bars (eighth heights `▁…█`), shades `░▒▓█`.
- **Punch card**: weekday x hour, average tokens per hour over the range (min 28 days). Small version uses
  `· • ●` dot sizes plus colour; the big hourly version adds a tinted tile (`▐███▌`) per hour, a weekday
  meter column, the current hour pulsing and the cursor hour highlighted.
- **History** (hourly view): every day since Mar 2025, one half-block pixel per day, one 4-row strip per year.
- **Mix**: sunburst drawn as a half-block raster (34 x 34 px, square pixels). Inner ring harness, outer ring
  model; with one harness selected inner ring is model and outer ring token type (cache read / write / input /
  output). The selected segment's children stick out 1 px; the selection auto-cycles when idle.
- **Projects**: squarified treemap with half-cell gutters (`▌ ▀ ▘ ▛`), each tile sliced by harness (or by model
  when filtered), labels inside the tiles.
- **Side panel**: live sessions (braille spinner, seconds since last event, token sparkline), quotas (thin
  `━╸─` meters), alerts, devices (weekly eighth-block sparklines, OneDrive sync countdown, lock holder), live
  event feed (fades with age). With nothing live for a filter it lists the most recent finished sessions.

Daily/hourly (`d`) swaps which heatmap gets the big band (calendar vs punch card) and changes the activity
chart resolution (days vs hours). The calendar cursor, the punch-card cursor and the chart crosshair are the
same cursor.

## Other tabs

- **Sessions**: table with a per-session activity strip (eighth-block sparkline); right panel shows the
  selected session: token-type donut, braille rate chart, tool-call meters, first prompt, resume command, cost.
- **Accounts**: 6 cards: tokens and cost, quota donut gauges (half-block rings), a 17-week mini calendar,
  braille spend chart for accounts without a quota.
- **Devices**: 3 device cards (harness donut, mini calendar), plus the shared OneDrive folder as a tree,
  recent syncs, a 24 h sync timeline per device, files written per hour, next-sync meter, merge/stale rules.
- **Models**: treemap of models (labels, cost, $/M, braille trend inside big tiles), table with eighth-block
  trends, cost-share donut.
- **Projects**: big projects x harness treemap with per-tile legends and braille trends, table with split bar,
  26-week heat strip, sessions, cost, top model.

## Keys

`1`-`6` tabs (or click) · `h`/`H` next/prev harness · `a` all · `t` range · `v` device · `d` daily/hourly ·
`←→` day or hour · `↑↓` week or day · `tab` focus activity/mix/projects (arrows then move the sunburst or
treemap selection) · `c` calendar glyphs · `?` help · `q`/`esc` close. Clicks work on tabs, chips, calendar
cells, chart columns, punch-card cells, sunburst legend rows, treemap tiles and device rows.

URL params for screenshots: `?tab=sessions&harness=claude&mode=hourly&range=30d&device=win-desk&cal=bars&focus=mix&help=1`
(also accepted after `#`).

## Building it in Textual

The page is a 180x52 cell grid with per-cell fg/bg/bold, redrawn at 10 fps with a diff (only changed cells
are repainted), the same model as a Textual `Strip`/`Segment` render. Every chart is a pure function from data
to cells, so each maps to a custom widget with `render_line`:

- braille: set bits per 2x4 dot block, `chr(0x2800 + bits)`, one colour per cell (line cells win over area).
- half-block raster (sunburst, donuts, history, big digits): two pixels per cell → `▀` with fg=top, bg=bottom.
- eighth blocks for bar boundaries and sparklines; quadrants for treemap gutters.
- `prefers-reduced-motion` ↔ a setting that renders the finished frame and only redraws on input.

## Unicode used beyond box drawing and blocks

Box drawing: light `─│╭╮╰╯├┤┬┴`, heavy `━╸`, double `═║╔╗╚╝` (help), dashed `┄`, half `╵`.
Blocks: `▀▄█ ▁▂▃▄▅▆▇ ▏▎▍▌▋▊▉ ▐ ▖▗▘▝▛ ░▒▓`.
Braille: full range `⠁…⣿` (charts, sparklines, spinner `⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏`).
Other symbols: `· • ● ○ ◆ ◇ ◔ ◴ ▦ ▚ ⁘ ≡ ⇅ ▲ ▼ ▸ ▾ ◂ › ■ ▪ ✓ Σ ↑ ↓ ← → ↔ ↻ … ×`. All are single-width in
common monospace fonts; `⁘` (U+2058) and `◴` (U+25F4) are the least common and only appear as panel icons.

## Known issues / limits

- The sunburst and donuts are 1-cell-per-pixel rasters, so edges are stair-stepped by design.
- Calendar tiles only get a gutter in one direction (between weeks); a real gap on both axes needs glyphs
  outside the standard block set.
- Shades `░▒▓` are drawn as alpha fills, like Ghostty/kitty; some terminals draw them as dither patterns.
- Project x harness and device x harness splits, punch-card profiles, token-type mixes and per-account
  series are derived in this file from the shared demo data (seeded), not from `data.js` directly.
