# mntr · A, decluttered about 70%

This is direction A ("Command center") with about 70% of the dashboard taken out. The page is still one 180×52 cell grid drawn on a canvas, with one character per cell. It uses A's renderer unchanged:
- box lines, blocks, braille and symbols drawn as rects, so cells join with no gaps
- the palette, hit regions and diff-based `present()`
- input handling

Data comes from `../shared/data.js`. The only renderer change is that `_` is now drawn as a full-width line, so ASCII ground lines and figlet strokes join up.

The product is called **mntr** in the UI (logo chip, key bar, toast). The page title and the help overlay call it **monitoring**.

## Counts (dashboard)

| | A | a70 | cut |
|---|---|---|---|
| Panels / zones | 10 (6 panels plus 4 boxes in the side panel) | 3 zones, no borders: ALL TIME · HISTORY · NOW | 70% |
| Charts / graphic widgets | 15 (about 54 small graphics counting sparklines, gauges and deltas) | 4: pie, bars, quota bars, sync drawing | 73% |
| Numbers on screen | about 166 (about 147 data values plus 19 axis labels) | 7 data values plus 2 date ticks | about 95% |

The 7 values are `3 live`, `14:55`, `48.71B`, `since 11 Mar 2025`, `80%`, `5.3B` and `88%`. The 2 ticks are `Nov 06` and `Nov 20`. "today" is a word. No panel shows more than two numbers. ALL-TIME TOKENS is a 12×18 px block number about 90 cells wide, by far the biggest thing on screen.

## What was cut, merged or moved

**Cut from the dashboard**
- the exact token counter with flashing digits
- the live tok/min sparkline
- the cumulative stacked area
- the average line and y-axis labels on the bar chart
- the token-mix bars
- the 14-day project sparkline
- the 15-minute cost sparkline
- the cost breakdown
- the alerts box
- the sync countdown
- the per-device token numbers in the side panel
- the quota percentages on every row except the worst one
- the donut's auto-cycle and pop
- the legend percentages

**Merged**
- The 3 range KPIs with ▲▼ deltas, COST TODAY with its × vs 30-day average, the month projection, TOP MODEL and TOP PROJECT now share one **details** overlay. Press `enter`, or use `?detail=1`.
- The quota arc gauges are now one big "worst window" number with its reset time in words, plus plain half-block bars per account.
- Devices and sync are now one ASCII drawing.

**Moved**
- Top models with token mix → **5 Models**.
- Top projects → **6 Projects**.
- Per-device numbers and exact sync times → **4 Devices**.
- Per-session tokens and cost → **2 Sessions** detail.
- The per-bar readout only appears while `←→` is inspecting a bar.

**Other tabs (lighter pass)**
- **Sessions**: the table drops from 11 columns to 6 plus a token bar. Model, account, duration, tools and cost are gone. The detail panel shows one big number, cost, activity, live stream or files touched, and resume.
- **Accounts**: 6 cards without borders. Each has a MID-font token total, a 30-day braille area and quota bars with one % each. The model lists are gone.
- **Devices**: a large cloud with three big device drawings, one number each, and a 30-day stacked chart. The device-mix chart is gone.
- **Models**: a ranked list with long bars, tokens and cost, plus a top-5 braille line chart. The sparklines and the price × volume scatter are gone.
- **Projects**: the treemap plus a table that drops from 8 columns to 5. Sessions, the 14-day sparkline and the top model are gone.

## ASCII art
- **Wordmark**: figlet "standard" `mntr`, in a warm dim gradient at the start of the history lane. It appears again in the help overlay.
- **Robot** (6 rows): antenna `o`, head `.-'-.`, eyes `| oo|`, body `/|=|\`, and a 4-frame leg cycle.
- **OneDrive cloud** built from `.~-( )'_`. A small one is in the sidebar, a large one on Devices.
- **Devices**: two laptops and a desktop with a stand. Their screens show `> ⠋` while an agent runs there, a blinking `_` cursor when idle, and `z` when asleep.
- **Sync tree**: dashed `-` and `:` lines for the asleep device.

## Motion (12 fps, time-based)
- **The robot walks the history lane** under the chart, at 4 cols/s, from the end of the wordmark to "today". It waves for 3.5 s, rests for 2.5 s, then walks again. Its eyes look the way it walks. It lives in its own rows and never covers data.
- When the harness filter has no live session, the robot sits down and naps (`- -`, `(|=|)`, rising `z z Z`), with "no live sessions in X" beside it.
- **Packets** (`o`) climb from the devices to the cloud while a sync runs. The first sync is demoed at 5.5 s, then one every 2 min.
- Smaller motion:
  - braille spinners on live sessions
  - a typewriter `└ Tool arg▌` line per session
  - a blinking dot on today's bar
  - the odometer rolls up from zero on load, then its last digit rolls every few minutes from live tokens
- **`prefers-reduced-motion`** stops the frame timer:
  - the robot stands still at "today"
  - spinners become `·`
  - the odometer shows its final value
  - the key bar says "reduced motion"

## Kept from A
- Tab bar, filter bar and the range chip. `d` (daily or hourly) appears on the dashboard only.
- `h`/`H` and `a` re-filter every split:
  - With one harness selected, the pie, bars and odometer split by model.
  - Quotas show only that harness's accounts.
  - Harnesses billed per token show "No quota windows".
- Keys:
  - `1-6`, `tab`, `t`/`T`, `v`
  - `←→` inspects a bar
  - `↑↓ j k` select a session, and `enter` opens details
  - `y` copies the resume command
  - `?` toggles help
  - `q`/`esc` close overlays in order: details, cursor, session detail. After that they show the toast "q quits mntr".
  - Everything is clickable.
- URL state, in the query or the hash: `?tab=`, `#tab=`, `?harness=`, plus `range`, `view`, `device`, `help=1`, `sel=N` and `detail=1`. A `hashchange` re-reads the hash.

## Fonts
- **HUGE**: A's 8×12 BIG font scaled to 12×18 px, with uneven column and row widths so every stroke is exactly 3 px. Only the all-time total uses it.
- **MID**: a 5×7 dot-matrix font, 5 cols × 4 rows in half blocks, for the one or two numbers a panel keeps. It replaces A's muddy 3×5 MINI font, which is removed.

## Textual build notes
- Each zone is a widget that renders Rich `Text` from a cell buffer. `halfBlit`, `quadBlit` (the pie), `brailleBlit` and `halfBar` port directly.
- The robot, cloud, devices and wordmark are string arrays. Draw them as plain text into their own rows, with no overlap logic.
- Base all motion on `monotonic() - t0` so that a dropped frame never desyncs anything. Use `set_interval(1/12)` and skip it when `TEXTUAL_ANIMATIONS=none`.
- Most terminals draw `_` at the cell baseline with small gaps. Use `▁` or a bottom border if the ground line has to join.

## Known issues
- The pie is drawn with quadrant blocks, so the ring is stair-stepped.
- The smallest slices (Codex, Gemini at about 1%) are barely visible.
- The NOW column is denser than the left side.
- A single-model harness shows a full ring at "100%", which carries little information.
- The demo sync fires at 5.5 s, which is faster than the real 2 min cadence, so screenshots show it.
- Session titles repeat, because the demo data only has 12 titles.
