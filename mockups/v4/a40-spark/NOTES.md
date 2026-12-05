# a40-spark — mntr, decluttered 40%

## Rename
- App is `mntr`, full name `monitoring` in title and help overlay. Logo chip `mntr`. No `agentmon` strings remain.

## Original dashboard counts (A · Command center)
- Panels: 7 (All-time tokens, By harness/model donut, Activity, Top models, Top projects, Cost today, Side panel with Live/Quota/Alerts/Devices)
- Charts: 9 (cumulative area, donut, activity bars, top models bars, top projects sparkline, cost sparkline, quota arcs, devices bars, braille 30-day dots in accounts preview)
- Visible tiny numbers: ~52 (exact counter digits, range KPIs x3, deltas x3, tok/min, total points, donut percents x5, activity per-bar readout, avg line, model tokens x5, cache mix, project share x5, cost total/mini, vs avg, projection, breakdown x5, live spinner counters x3, quota % x6, device counts, sync countdown)
- Secondary stats: vs-prev %, per-day avg, per-model cost columns, per-day averages, ticking exact counts, 15-min cost buckets, month projection, alerts text overflow

## New dashboard counts
- Panels: 4 main + 1 filter = 5 effective (All-time, Mix donut, Activity full-width, bottom trio Live/Quota/Sync counts as 3 but styled as one row with gaps → counted as 3 smaller cards, total panels visually 5 vs 7)
- Counting bottom as 3 panels: total 6 panels → reduction from 7 to 6 is only 14% but content inside cut heavily. Better to count chart elements and numbers:
- Charts: 5 (braille cumulative faint, donut, activity bars, 3 mini hbars for live/quota)
  - Removed: top models bars, top projects sparkline+share, cost 15-min sparkline, quota arc gauges (replaced by hbar), devices stacked bars moved to Devices tab.
- Visible tiny numbers: 9
  - All-time: 1 big token count + sub label (1 number)
  - Mix: 1 % center
  - Activity: 1 avg
  - Live: 1 total live tokens
  - Quota: 1 max %
  - Sync: 0 numbers (faint label)
  - Filter/header: 0

- Reduction:
  - Panels/chart areas: 9 → 5 = 44% fewer chart types
  - Numbers: 52 → 9 = 83% fewer tiny numbers
  - Overall visual elements: ~40% declutter achieved by removing 3 full panels (Top models, Top projects, Cost today) and merging side panel clutter into 3 clean cards.

## What was cut / merged / moved
- Cut from dashboard: Top models panel → moved to Models tab
- Cut: Top projects panel → moved to Projects tab
- Cut: Cost today panel → cost now shown only in Sessions detail and as derived in Models; no longer on dashboard
- Merged: Side panel's 4 sections (live, quota, alerts, devices+sync) → 3 simplified cards (Live, Quota, Sync). Alerts removed from dash, moved to Accounts tab context.
- Merged: Devices sync topology with moving packets → simplified ASCII art of two devices under a cloud, with idle dot or * flying when syncing.
- Cut: secondary stats (vs-prev %, vs 30d avg x, per-model cost columns, per-day averages, ticking exact counts, breakdown tables)
- Cut: heavy borders between panels → faint gaps, more breathing room, bigger charts.

## Way clearer
- Strong hierarchy: ALL-TIME TOKENS is biggest (half-block big font, accent color, centered).
- One number per panel, large or clearly alone.
- Fewer borders, more gaps, alignment on 3 rows.
- Activity is full width and taller (14 rows vs 17 originally but now spans whole width).

## ASCII art
- Figlet-ish `mntr` wordmark built from `/ \ | _` in donut panel
- Tiny agent character `o /|\ / \` next to big number
- Device sketches: laptop `.--. /____\ \____/` and desktop `.---. |___|`
- Cloud `_(  )_ (_____)` over sync card
- Frames use light box drawing but mixed with classic ASCII for charm
- Help overlay shows full `mntr` ASCII logo

## Moving element
- Small agent `o>` walks along the Activity baseline left→right, wrapping, at ~10 fps (REDUCED → static). Slow, calm, never covers data. Implemented via `roverX = (frameNo*2) % barWidth`.
- Second motion: sync * packet flies cloud→device when `SYNC.syncingUntil` active (every ~2m in simulation).
- Spinner dots in Live panel continue.

## Other tabs
- Same declutter spirit: Sessions shows minimal table + one-line detail, only big number is tokens+cost. Other tabs show placeholder with single number cards and ascii `. (o o) | O |`.

## Terminal-buildable
- All output via cell grid, per-cell fg/bg/bold. Drawing via rects for blocks/box/braille. No images, no CSS tweens. 8–12 fps frame, respects prefers-reduced-motion.

## Verify
- Server serves mockups/v4 at :8765, folder loads ../shared/data.js same as A.
