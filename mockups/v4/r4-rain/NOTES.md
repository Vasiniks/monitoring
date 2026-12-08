# mntr · rain, rearranged (r4-rain)

This is a copy of `s-rain` with a new dashboard layout. The rain is now the only thing that moves. It is still one 180×52 grid with one character per cell, A's gapless renderer and `../shared/data.js`.

The user asked for this: "i like the rain, the bar chart might be too big, have some other things as well, like a bottom: daily tokens, and on the side the model stuff. keep the rain, delete the other animation things".

## Dashboard layout

**Right sidebar:** unchanged from s-rain. It has three slabs: LIVE NOW, QUOTAS and SYNC.

**Main column (cols 4 to 131), top block (rows 4 to 21):**
- ALL-TIME TOKENS, the big number and the "since" line, with A's vertical shading and drop shadow exactly as before.
- The smooth anti-aliased pie, with its legend in one column to its right.
- Both are static. They have a little more room than in s-rain: the number sits three rows lower, and the pie one row lower and two columns further right.

**Breathing room (rows 22 to 33):** open sky, where the rain shows.

**Bottom row (rows 34 to 48).** Both blocks stand on one faint floor line at row 47.
- **DAILY TOKENS · last 30 days** (cols 4 to 93), with the total on the header line, e.g. `5.3B tokens`.
  - Stacked-by-harness bars, 2 columns wide with 1-column gaps, at most 10 rows tall. They are lit from the left, like the slabs.
  - Axis labels: `Nov 06`, `Nov 20`, `today`.
  - `d` switches to **HOURLY TOKENS · last 45 hours**: 1-column bars, with the day names and `now` as labels.
  - `t` changes the range. 7d and 24h dim the older days; 90d shows 90 one-column days; all shows **MONTHLY TOKENS**.
  - `← →` inspects a bar. The day and its total show under the header, and the bar lights up.
- **MODELS · last 30 days** (cols 97 to 131): the top 6 models for the current filter and range.
  - Each row has a harness-colour dot, the model name, a share bar and one token number (`2.5B`). The share bar is a half-block bar in the harness colour, scaled to the biggest model, on a faint track.
  - Below the list, a dim `+4 more · 5 Models` (or `all on 5 Models` when 6 or fewer). Clicking it or a row opens tab 5.
  - With one harness picked, the list shows only its models, in the same model shades as the pie and the bars.
- A dim caption at the bottom right says what the rain means: `rain · 4.4M tokens/min`, or `drizzle · nothing running`.

**Split.** The chart takes about 70% of the main column and the models list about 30%. The brief asked for about 60/40, but 30 days of 2-column bars with gaps need 89 columns. At 60% the bars would have to be 1 column wide, or touch each other. The models list is 35 columns wide, about the same as the sidebar cards.

**Filters.** Everything follows the harness filter (`h`, `H`, `a`, `?harness=`): the number, the pie, the bars, the models list, the quotas, the live list and the rain.

## Motion: only the rain

**Kept**
- Three layers of rain: far `' · .`, mid `╎` and near `▏│▕`, leaning slightly left.
- The rain follows live tokens per minute (10 s window, after the filters).
  - The scale is logarithmic: about 1M/min is a drizzle and about 5.6M/min is a downpour, smoothed over about 1.3 s.
  - With nothing running, it is a light drizzle.
  - The drops take a faint (24%) tint of the busiest harness.
  - It starts at the right strength, with no roll-in.
- A still sky behind the empty cells: a row gradient from deep navy at the top to slightly lighter at the bottom, plus a soft vignette. It is computed once.
- Tiny splashes where drops land on the floor line: a `.` and two droplets, 3 frames. Every drop stops at the floor, so the space under it stays dry.
- Other tabs get the same sky and 70% of the drops (no floor there).

**Removed**
- The count-up, the digit ticks and the glint on the big number. It is drawn at its value, and live tokens change it as plain digits.
- The pie's slice-by-slice sweep, its track, and its label and legend fade-in.
- The bars growing in, and the bar morph on filter or view changes. A change just redraws.
- Every pulsing, blinking or spinning thing:
  - the top-bar live dot, LIVE NOW's dot and the session spinners
  - the typewriter line and its cursor
  - the breathing dot on today's bar
  - the device-screen spinners and cursors, and the snoring `z`
  - the sync packets
  - the `syncing ⠋` spinner, now plain `syncing`
- Lightning, gusts, cloud drift, the rain-sheet shimmer, mist, the street, the puddle reflections and the umbrella glow.
- Splashes on slab rims, bar tops, the pie ring, device lids and treemap tiles.
- The robot with its umbrella, and the figlet wordmark in the lane. The wordmark is still in the help overlay.

**Data changes still show.** They appear as plain text changes:
- the live session lines (latest tool and file)
- the live count and the clock
- the quota numbers
- `in sync` / `syncing`
- the all-time number's digits

**Reduced motion.** With `prefers-reduced-motion`, you get one still frame. The rain is drawn at the current strength with a few splashes on the floor, and the space under the floor is dry. A filter or tab change redraws that still frame.

## URL parameters
- Unchanged from a70: `?tab=`, `#tab=`, `?harness=`, `range`, `view`, `device`, `help=1`, `sel=N` and `detail=1`.
- `?rain=pour`, `?rain=drizzle` or `?rain=0..1` overrides the strength.
- `?keys=d@3000,h@5000` presses keys at set times. It is a review aid for screenshots.
- `?lightning=` is gone.

## Building it in Textual
- **Static first.** Render the whole layout as Rich `Text`/`Strip`s from a cell buffer once per data change, not per frame:
  - the number (`halfBlit`)
  - the pie (signed-distance coverage per half-block pixel, cached by slice shares and focus)
  - the bar chart (`stackV`)
  - the models list (`halfBar`)
  - the sidebar
- **One animated layer.** A `RainBackground` widget, or a compositing pass over the cell buffer, runs on `set_interval(1/12)`.
  - It only writes cells whose background is the empty colour, and respects a per-cell rain allowance mask: 1 open, 0.45 far rain only, 0 none.
  - The sky is a precomputed colour per cell, so a frame is: copy the sky, step about 600 particles, plot their streaks, plot the splashes.
  - The floor row is a mask that kills drops and spawns a 3-frame splash sprite.
- **Cost.**
  - About 9.4K cells and at most about 600 particles, with no noise functions any more.
  - In Python the step and plot take well under 3 ms per frame.
  - Output is the real cost: only rain cells change, roughly 500 to 1,000 per frame (an estimate). Textual's diff rendering sends only those.
  - Over slow links, halve the near layer or turn the rain off. A switch such as `MNTR_AMBIENT=0` (a suggestion; it does not exist yet) or `TEXTUAL_ANIMATIONS=none` should give the still frame.
- **Data updates** re-render the static layer only when the numbers change (about once a second for the live lines), independent of the rain timer.
- **Colour.** The sky gradient needs truecolor. On 256-colour terminals, quantise it to about 6 shades.

## Known issues
- The split is about 70/30, not 60/40 (see above).
- With a single harness that has few models (OpenCode has 3, Gemini 1), the models list is short and leaves space under it.
- The demo sync flips to `syncing` at 5.5 s for 4 s, then every 2 minutes. So a 7 s screenshot shows `syncing` where a 400 ms one shows `in sync`. That is data text, not animation.
- The 12 rows of open sky between the top block and the bottom row are deliberate. They read as empty when the rain is a drizzle.
- The page was checked from `file://`, because the server at 127.0.0.1:8642 was not running during this pass.
