# A · 40% less (Opus 5.5)

Direction A ("Command center"), decluttered by about 40%, renamed **mntr** (full name "monitoring" in the page title, help overlay and the signature). Same renderer as A: a 180×52 canvas cell grid, one glyph per cell with fg, bg and bold, and blocks, box lines and braille drawn as rectangles, so there are still no gaps. Same palette, same data (`../shared/data.js`), same key handling. What changed is the layout and the content.

## Counts (Dashboard)

Measured from a text dump of the cell grid at t = 3.5 s. "Numbers" means tokens in the content area (rows 2–50) that start with a digit, `$` or `~`. Big-font numbers are counted separately.

| | A | 40% less | change |
|---|---|---|---|
| Panels | 10 | 6 | −40% |
| Charts | 15 | 4 | −73% |
| Big-font numbers | 2 (odometer, cost today) | 2 (odometer, fullest quota) | same |
| Small numbers on screen | 168 | 17 | −90% |
| Panel borders | 10 boxes | 0 (a dotted header rule each) | −100% |

Panels, A → new: hero, pie, activity, top models, top projects, cost today, live, quotas, alerts, devices → **hero, pie, activity, live, quotas, sync**.

A's 15 charts: live tok/min sparkline, cumulative area, donut, activity bars, model bar list, token-mix bar, project sparklines, project share bars, top-project split bar, cost 15-min sparkline, cost breakdown bars, 3 live-session sparklines, 6 quota arc gauges, device bars, sync countdown bar. Kept 4: **pie, stacked bars, quota bars, ASCII sync scene**. The sync scene is a picture, but it carries status: which machines are online and asleep, and when a sync happens.

Small numbers per panel, A → new: hero 18 → 4, pie 19 → 1, activity 13 → 7 (four of those are date ticks), models 26 → 0, projects 25 → 0, cost 15 → 0, live 12 → 1, quotas 18 → 4 (three are "5h" window labels), alerts 7 → 0, devices 15 → 1.

Panels are cut by exactly 40%. Numbers went much further because rule 3 caps every panel at one or two numbers that matter, and the user asked for "way fewer tiny numbers".

The other tabs got a lighter touch. Their small numbers (whole content area, rail included), A → new: Sessions 256 → 145, Accounts 119 → 36, Devices 97 → 32, Models 125 → 42, Projects 122 → 34.

## What was cut, merged or moved

| A item | Now |
|---|---|
| Range KPI block (tokens, cost, sessions, per day, live rate, 3 vs-prev deltas) | **cut**; range tokens and cost survive as one hero subline. Deltas are gone; the drill-in shows "× the average day". |
| Exact counter `48,712,897,350` + est. cost + sessions + devices | **cut** (it ticked constantly) |
| Live tok/min sparkline, cumulative growth area | **cut**; range `all` shows the monthly bars |
| Pie legend tokens and cost per slice, Σ footer | **cut**; legend shows names only, and the focused slice shows its % in the centre |
| Activity readout (per-harness values), y-axis labels, Daily/Hourly chips, gridlines | readout **moved** to the Enter drill-in; chips **moved** to the filter bar; y labels **cut** (bars fill the plot, one `avg` line keeps one number) |
| Top models panel | **moved** to Models (already had it) |
| Token mix | **moved** to Models (a row under the table) and to the session detail |
| Top projects panel | **moved** to Projects (treemap + details with 14-day sparklines) |
| Cost today panel (mini total, × 30-day avg, 15-min sparkline, month projection, breakdown) | **moved** to the drill-in (Enter on today's bar: tokens, $ cost, × average, per-harness tokens/cost/share); sparkline and projection **cut** |
| Alerts panel | **merged**: the quota alert is the QUOTAS headline, the sync alert is the sleeping laptop in the sync scene, the spend alert is in the drill-in |
| Devices panel (bars, sessions, harness counts, countdown) | **merged** into the ASCII sync scene; per-device numbers stay on the Devices tab |
| Live sessions: tokens, cost, model, device, seconds-ago, sparkline, footer | **cut** to title + project + the typed last action; model, device and cost are in the Sessions detail panel |
| 6 quota arc gauges with %, account, window and reset each | **merged** into 6 thin bars coloured green/yellow/red, plus one headline: the fullest window in the mini font, and when it resets |
| Search box, device chip | search **cut** (it was fake); the device chip only shows while a device filter is set (`v` or a click on a machine) |
| Top-bar sync text and seconds on the clock | **cut**; sync lives in the rail on every tab, and the clock shows HH:MM |

## Dashboard layout (cols × rows)

| Block | x,y | Content |
|---|---|---|
| Hero | 3,3 | `ALL-TIME TOKENS · since Mar 2025`; odometer in a 12×18 px font (A's 8×12 bitmap scaled 1.5×, 3 px strokes, rolls on live events), 9 rows tall and 82 cols wide; one subline: range tokens + est. cost |
| Pie | 93,3 | braille donut, sweep-in, auto-cycling focus, click the legend to focus; by model when one harness is selected |
| Activity | 3,19 | stacked bars; `d` daily ↔ hourly, 90d = 120 one-col days, all = months; the header shows the picked bar and its total; `avg` dashed line; the agent walks on the bars |
| Rail: live | 138,3 | spinner (harness colour), title, project; last action typed out |
| Rail: quotas | 138,15 | headline: fullest window in the mini font + reset; then one bar per window. Per-token harnesses get a December budget bar instead. |
| Rail: sync | 138,29 | ASCII OneDrive cloud over three ASCII machines; click a machine to filter by device |
| Rail: signature | 138,46 | figlet "small" `mntr`, dim, + "monitoring" |

No boxes: every panel is a bold label, a dotted ASCII leader (`. . . .`) and its one meta item on the right. The left half is history (number, pie, bars); the rail is "right now" (live, quotas, sync). The rail sits in the same place on every tab except Sessions, where the session detail panel takes its column.

## ASCII art
- **Wordmark**: figlet "standard" `mntr` at the top of the help overlay, figlet "small" as the signature under the rail.
- **The agent**: a 5×4 robot (`_|_` / `[o_o]` / `/|=|\` / `/ \`), eyes in accent, `=` belt in orange, antenna tip blinks. It takes the selected harness's colour.
- **Sync scene**: a classic `.-(    )(   )-.` cloud labelled `OneDrive/mntr`; dotted `.'` and `:` paths; an open laptop (macbook) and a monitor on a `_|__|_` stand (win-desk), each showing a `>_` prompt plus a spinner when a live session runs on that machine; win-laptop is drawn shut with `z z Z` rising over it.
- **Frames and dividers**: dotted leaders on every header; the help overlay, the Enter drill-in and the toast use `.---.` / `|` / `'---'` ASCII frames; a `. : . :` rule closes the help.
- The ASCII art is plain text glyphs. Pie, bars, odometer and quota bars stay block, braille and box drawing, so the two kinds sit side by side.

## What moves (12 fps, discrete steps)
1. **The agent walks the bar chart's skyline** at about 3 cols/s, back and forth. It stands on the bars and never inside them: the ground is the highest bar cell under its 5 columns. It hops up onto taller bars (jump pose `\|=|/`, `O_O`) and falls off with gravity. Steps of one row are taken without a jump. It walks only in the empty space above the bars, the header row stays clear, and the axis, ticks and `avg` label lie outside its path. `←→` picks a bar; the robot trots over (about 12 cols/s), waits about 6 s, then resumes patrolling.
2. **Sync packet**: an `o` climbs from the macbook to the cloud, the cloud glows while it merges, and the packet drops into win-desk. Each sync takes 3.6 s. The first sync fires 2.6 s after load so the demo shows one, then every 2 min.
3. Small things: odometer rolls, typed last actions, spinners, snoring z's, the pie's focus cycling, the antenna blink.

With `prefers-reduced-motion` all of it stops: the robot stands on a bar near "today", the z's are static, no sync runs. Two frames taken 4 s apart are pixel-identical.

## Other tabs (lighter touch, same rename)
- **Sessions**: 7 columns instead of 12 (model, account, tools and cost moved to the detail panel). Tokens are a bar plus one number. The detail panel's token mix is one stacked bar without numbers; tool bars have no counts; touched files have no `+/−`.
- **Accounts**: one mini-font number per card; quota bars keep % and reset; the 30-day braille line has no total or peak; model bars have no numbers; the sessions and est. cost lines are cut.
- **Devices**: the topology keeps framed nodes (the one place where boxes stay); the hub drops its tokens column and the nodes drop session counts; the device chart keeps one y label; device mix drops paths and session lines.
- **Models**: share % and $/M columns cut; token mix moved here; the scatter axes say `cheap/pricey` and `less/more` instead of numbers; the line chart keeps 3 y labels.
- **Projects**: treemap tiles show name + share only (colour carries the trend); the details table drops the sessions and last-active columns.
- Tab content starts one row lower than in A (via a single `DY` offset in `setc`/`hit`), so headers get air under the filter bar.

## Keys and URL
Same as A: `1-6` tabs, `tab`, `h`/`H`, `a`, `t`/`T`, `d`, `v`, `←→` pick a bar (the robot follows), `enter` details (Dashboard) or detail panel (Sessions), `↑↓ j k`, `y`, `?`, `q`/`esc`. Everything is clickable; a second click on the picked bar opens the drill-in.
URL: `?tab=…&harness=…&range=…&view=hourly&device=…&help=1&drill=1&sel=3`, also accepted in the `#hash`.

## Textual build notes
- Each block is a widget whose `render()` returns Rich `Text` from a cell buffer; the ASCII art is literal strings with per-character colours (`sprite()`), where spaces are transparent.
- The robot needs the bar widget's cell buffer to find its ground: compose bars first, then the sprite, in the same widget.
- The odometer font is generated, not drawn: `scaleGlyph(BIG, 1.5)`.
- Animations run at 12 fps via `set_interval`; skip all of them when `TEXTUAL_ANIMATIONS=none`.

## Known issues
- The robot can hover up to 7/8 of a row above a bar whose top cell is a thin partial block (`▁▂`): one glyph per cell means its feet cannot share that cell.
- In hourly view the skyline is jagged, so the robot climbs and drops a lot. Big hops only show the jump pose, but it is busier than in the daily view.
- The quota headline `%` is a small bold `%` next to the mini-font digits; a 3×5 pixel `%` was unreadable.
- Sessions stays the densest tab (145 small numbers): it is a table, and only columns were cut.
- The Devices tab keeps A's framed topology nodes, so it has more lines than the other tabs.
- With harness = OpenCode or Muse, the rail has empty space under the budget bar. No quota windows exist there, so I left the air.
