# D · Live timeline

Built around sessions and kept moving. The centre of the Dashboard is a swimlane timeline of the last 6 hours (or 7 days). Above it is a throughput strip, below it a streaming event log, and next to that a drill-in panel for the selected session. ALL-TIME TOKENS is pinned at the top in 6-row block digits and ticks up with the live feed.

## Dashboard (180 x 52)
- **Hero:** `48.7036B` in 12x12-pixel quadrant digits. A digit flashes when it changes. Beside it: the exact counter, est. cost, sessions/devices/accounts, a braille throughput sparkline, range stats with deltas, and a half-block share bar with a legend (split by harness, or by model when one harness is selected).
- **Timeline:**
  - One lane per device x harness (x model when filtered). Concurrent sessions get sub-lanes, and device groups are separated by a blank row.
  - Bar ends are drawn in 1/8 cells using the fg/bg swap. Titles and token counts show inside a bar when they fit.
  - Live bars grow and flash white on each event. The now line is drawn with ▏│▕ at sub-cell positions. Time still to come is hatched ╱.
  - A stacked throughput strip (eighths) sits on top. A selected-span marker `├──┤` sits underneath.
  - `d` switches to 7 days, with day labels and weekend shading.
- **Event stream:** fed by `nextEvent()` plus a synthetic session that starts and ends every ~20 s (other harnesses) and OneDrive sync events. New rows flash. With a filter that has nothing live, the stream is backfilled from recent sessions.
- **Drill-in:** title and meta, stats, a per-turn token waterfall (cache / in / out), a braille tool-mix donut that pulses the slice of the latest tool call, and a cost-so-far braille area.
- **Right panel:** live now (spinner, eighth-block activity sparkline, ticking tokens), cost-by-account braille donut (the highlight cycles and the slice pops out, by model when filtered), quota meters, alerts (with a transient BURST alert), and devices with a OneDrive countdown.

## Other tabs
- **Sessions:** a table grouped by day, plus a tall drill-in with recent activity and a resume command.
- **Accounts:** six cards with braille ring gauges, a 30-day area chart, model split and last activity.
- **Devices:** sync topology with animated packets, sync health, files, per-device stacked braille activity on one scale, and a sync log.
- **Models:** table with 30-day trend and token vs cost share, a half-block raster pie, and 90-day braille lines on a √ scale.
- **Projects:** a treemap coloured by tokens in the last 24h, plus a ranking.

## Keys
`1-6` tabs · `h` harness · `a` all · `t` range · `v` device · `d` daily/hourly · `←→` session in lane · `↑↓`/`jk` lane (list on Sessions) · `enter` open in Sessions · `space` pause · `f` demo speed ×1/×12/×60 · `y` copy resume · `?` help · `q`/`esc` close. Clicks work on tabs, filter chips, bars, live rows, event rows and device rows.
URL params (query or hash): `tab=sessions`, `harness=claude`, `range=7d`, `device=win-desk`, `scale=daily`, `sel=s8998`, `help=1`, `static=1`, `speed=1`.

## Rendering
A canvas grid with integer cell edges. Backgrounds, block elements, box drawing (light, heavy, double, rounded, dashed, ╱) and braille are drawn as rectangles from the cell box, so nothing has seams. Only letters and digits come from `fillText`; geometric shapes ● ◆ ▲ ▼ ▶ ◀ ▸ ■ • are drawn as shapes. Painting is diffed per cell and runs at about 10 fps. `prefers-reduced-motion` (or `static=1`) renders static frames that still respond to keys.

## Unicode beyond box drawing and blocks
Braille U+2800–28FF; quadrants ▖▗▘▝▚▞▙▛▜▟; ● • ◆ ▲ ▼ ▶ ◀ ▸ ■; ← → ↑ ↓ ↕; · × … Σ √ ‖; ╱ (U+2571).

## Known issues / choices
- The demo clock runs at ×12 by default so the now line and bars visibly move; press `f` for real time. The top bar shows `×12`.
- Live turns from the shared feed (2–60K) are much smaller than the seeded turns, so new waterfall steps are thin.
- Braille pies colour each cell by majority vote, so slices under about 2% can disappear (the legends carry the values). The same applies to small harness bands in the Devices activity chart.
- Box lines are 1 device px at 1x (2px on Retina), so they are subtle on low-DPI screens.
- Session s9000 has 32.7M tokens in 2 minutes; that comes from the shared data.
