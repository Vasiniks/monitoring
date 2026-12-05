# A · Command center

One dense screen: 180×52 cell grid drawn on a canvas (one glyph per cell; blocks, box lines, braille and symbols are drawn as rects, so cells join with no gaps). Scales to fit with a letterbox. Data comes from `../shared/data.js`; extra splits (models per day, devices, projects, accounts, cost buckets) are derived in `index.html`.

## Dashboard layout (cols × rows)

| Panel | x,y | w×h | Content |
|---|---|---|---|
| All-time tokens | 0,2 | 90×15 | 8×12 px block odometer (rolls on every live event, unit in accent), exact counter with flashing digits, range KPIs with ▲▼ deltas, live tok/min sparkline, cumulative stacked area since first day |
| By harness / by model | 91,2 | 44×15 | braille donut (sweep-in, focused slice pops, auto-cycles; click legend to focus) |
| Activity | 0,17 | 135×17 | stacked bars; `d` daily ↔ hourly; 90d = 120 one-col days, all = monthly; avg line, ←→ cursor with per-segment readout |
| Top models | 0,34 | 45×17 | list bars, token mix (cache read/write/in/out); by-account when one harness |
| Top projects | 46,34 | 44×17 | 14-day sparkline, share, top project split |
| Cost today | 91,34 | 44×17 | mini-font total, × vs 30d avg, 15-min sparkline, month projection, breakdown |
| Side panel | 136,2 | 44×49 | Live now (spinners, typewriter last action), quota arc gauges (or a budget gauge for per-token harnesses), alerts, devices + sync countdown |

One harness selected → every split (donut, bars, cost, area) switches to that harness's models.

## Other tabs
Sessions (table + detail panel with big counter, activity, tools, live stream, resume command) · Accounts (6 cards: tokens, quota windows, 30-day braille, models) · Devices (OneDrive sync topology with moving packets, per-device stacked bars, device mix) · Models (ranked table + sparklines, braille line chart top 5, price × volume scatter) · Projects (squarified treemap coloured by week-over-week trend, details table).

## Keys
`1-6` tabs · `h`/`H` harness · `a` all · `t`/`T` range · `d` daily/hourly · `v` device · `←→` select bar · `↑↓ j k` select session · `enter` details · `y` copy resume · `?` help · `q`/`esc` close. Everything is clickable (tabs, chips, legend, bars, sessions, devices).

URL state: `?tab=sessions&harness=claude&range=90d&view=hourly&device=win-desk&help=1&sel=3` (query or hash).

## Glyphs beyond box drawing and blocks
- Braille U+2800–28FF: spinners, donut, arc gauges, line chart, scatter, 30-day dot charts.
- Quadrants: only `▐ ▌` on the logo chip; the full quadrant and shade sets (`▖▗▘▝▚▞▙▛▜▟ ░▒▓`) appear only as a sample row in the `?` help overlay.
- Half blocks `▀▄` for the big/mini fonts and treemap; eighths ▁–█ / ▏–▉ for bars and sparklines; `▔` gridlines.
- Box: rounded light `╭╮╰╯`, double `═║` (help overlay), heavy `━ ╸` list bars, dashes `┄ ┈ ┊ ┆`.
- Symbols: `● • ○ ◆ ◇ ▲ ▼ ▸ ▾ ■ · × ⇅ ← → ↑ ↓ ⇄ … Σ ≈ ▌`.

## Textual build notes
- Each panel maps to a widget whose `render()` returns Rich `Text` from a cell buffer; the same raster helpers (half-block, braille, eighths stacks) port directly.
- Odometer: render the digit strip at half-row resolution (`▀▄`) and offset per digit; floor the target to the last shown place so digits rest crisp.
- Animations at 12 fps via `set_interval`; skip all of them when `TEXTUAL_ANIMATIONS=none`.
- Braille needs a font with the full block; Windows Terminal + Cascadia Mono and macOS Terminal/iTerm/Ghostty all render it.

## Known issues
- Treemap labels in tiles narrower than 8 cols are cut to `o…`.
- Hourly view at `range=all` still shows the last 120 hours (by design, but unlabelled).
- Session titles in the table repeat (demo data has 12 titles).
