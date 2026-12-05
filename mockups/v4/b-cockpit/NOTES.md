# B · Cockpit

agentmon drawn as an instrument cluster. Open `index.html` (works from file:// too), press `?` for keys.

## Dashboard
- **Odometer**: all-time tokens as big drum digits (5x5 cells, quadrant pixels), `48.766…B`. The last
  three drums are warm-tinted and roll like a geneva-drive odometer: the last drum (1K tokens) spins,
  higher drums turn only when everything to their right rolls 9→0.
- **Trip meters** A–D (24h, 7d, 30d, 90d) with delta vs previous period and a braille shape line; the
  selected range is highlighted. Spend today and session count below.
- **Tell-tale lamps** QUOTA, SPEND, SYNC, RATE, LIVE, ERR. Active warnings blink between lit and a dim
  glow; all lamps light for ~1 s at start (bulb check).
- **Split bar** under the odometer: by harness, or by model when one harness is selected.
- **Burn rate speedometer** (tokens/min, ×100K) and **spend tachometer** ($/h, redline above $15/h).
  Braille rims fill green→amber→red up to the needle. Needles follow a damped spring, so they step and
  settle. Blue and amber rim marks show the 24h average and the 1-minute peak. At start the needles sweep to
  full scale and back (ignition self-test).
- **Oscilloscope**: one lane per live session (CH1–CH3), tokens/sec, scrolling with phosphor fade and a
  bright write head. Shows NO SIGNAL when the filter has no live sessions.
- **Fuel strip**: one semicircle fuel gauge per quota window (left %, E/F, LOW blink, ↻ countdown that ticks).
- **Flight recorder**: stacked bars (eighth blocks, segment boundaries via fg/bg), daily or hourly (`d`),
  outlier days clipped with a ▲ label, hover or ←/→ to inspect a bar.
- **Mix**: two donuts (models, accounts) that sweep in, then cycle a highlighted slice.
- **Side panel**: live sessions (spinner, tokens and cost counting up, sparkline), alerts with lamp chips,
  devices and the OneDrive sync countdown, flight log of live events.

## Other tabs
Sessions (table + session detail with two mini dials, token mix, tool calls, activity, resume command),
Accounts (one card per account with quota dials, 60-day braille area, model split), Devices (OneDrive hub,
animated sync packets on the bus, device cards with donuts, 12h sync timeline), Models (large donut, table,
60-day braille line chart), Projects (VU meter bank with peak hold; live projects bounce; ranking table).

## Keys
`1-6` tabs · `h`/`H` next/prev harness · `a` all · `t` range · `d` daily/hourly · `v` device ·
`↑↓ j k` select session · `←→` recorder cursor · `enter` open · `?` help · `q`/`esc` close.
Mouse: tabs, filter chips, trip rows, device rows, chart bars (hover), session rows, lamps (opens help).

URL params for screenshots: `?tab=sessions&harness=claude&range=7d&view=hourly&device=win-desk&help=1&static=1`
(also as `#tab=…`). `static=1` forces the reduced-motion path.

## Terminal notes
- Grid 180x52, cell aspect 1:2. Rendered on a canvas: blocks, quadrants, box lines (light, heavy, double,
  rounded, dashed) and braille are rectangles computed from the cell box, so nothing has gaps.
- Unicode beyond box drawing and blocks: braille (U+2800–28FF, dials, scope, sparklines, spinner),
  `● ○ ◆ ▲ ▼ ▸ ▶ ↻ ↑ ↓ ← → ⇄ · × … ½ ≥ ✓`.
- Animation is a discrete redraw at 12 fps; with `prefers-reduced-motion` the screen draws once and only
  redraws on input (lamps steady, drums on whole digits).
- Textual mapping: one widget per box; braille canvas for dials and scope; a quadrant-pixel canvas for the
  donuts and odometer drums; colors per cell only.

## Known issues
- Demo data has all three live sessions on Claude, so the gauges, scope and odometer are idle for the other
  harness filters (they show IDLE / NO SIGNAL).
- Per-model, per-account and per-project daily splits, device harness mixes, token mix and tool-call
  counts are derived in this file with a seeded RNG; the device filter scales totals by device share.
- The last odometer drum spins about 5 times a second; a screenshot may catch one or two drums mid-roll.
