# mntr · round 7 · devices first, motion (r7-motion)

Built from `r6-fish`. The grid, palette, hero digits, octant ring and aquarium are r6's. Three changes:

1. **Device first, then account.** Every place usage is grouped now reads device, then account, and every
   total is the sum of its devices.
2. **The bare panels are filled in** (list below).
3. **Motion with a job**: an opening, rings that sweep, numbers that roll, bars and charts that grow, a tab
   switch, and a pulse when a linked device's data lands. Each has a still equivalent.

The page is still a fake terminal, 180 x 52 cells on a canvas, demo data only (`../shared/data.js`, not
edited; devices and accounts are remapped in the page). Shots are in `shots/`.

Open `index.html`. Keys: `r` replays the opening, `p` pulls now, `v` cycles the device, `M` switches motion
full / still, `1`-`6` tabs, `enter` details, `?` help. A pull from `win-desk` lands 4 s after load and then
every 30 s, so the pulse can be seen without waiting.

## Why /usage shows more than this machine

A quota belongs to the account, not the machine: it counts every device signed in to that account, linked
or not. The numbers mntr had were this machine's. r7 says which is which everywhere:

- **Totals** say their scope in words: `all time · all 3 devices`, or `all time · mac-mini · this machine`
  with `v`. Under the big number a strip splits it: `mac-mini · this machine 31.4B │ win-desk 13.1B │
  laptop 4.2B`. The three add up to the number.
- **Quota bars are two-tone.** The lit part is what came from this machine (or the device in scope), the
  dim part is what came from elsewhere. The headline reads `88% work · weekly` then `▄ 52 from mac-mini
  ▄ 36 from elsewhere`. The panel title says `account-wide`.
- **Quotas are grouped by device**: `on mac-mini · this machine`, then `only on other devices` (accounts
  this machine never used but that still appear in /usage-style totals).
- **Accounts tab, bottom table** `every account, across its devices`: one row per account, a bar split by
  device, a column per device, the sum over linked devices, and the 5-hour and weekly quota.

Demo names only. Devices: `mac-mini` (this machine), `win-desk` (linked, online), `laptop` (linked, asleep).
Accounts: claude `work`, `personal`, `team`; one account each on opencode, muse, codex, gemini.

## Device-first layout, tab by tab

| tab | layout |
|---|---|
| filter bar (all tabs) | Device scope comes first: `all devices █ mac-mini █ win-desk █ laptop │ all harnesses █ claude …`. `v` cycles, click selects, `esc` clears. |
| 1 dashboard | Hero rule names the scope. Device strip under the number. Side column: **live** grouped by device (`mac-mini · this machine · 2 running`, `win-desk · pulled 29s ago · 1 running`), **quotas** account-wide and grouped by device, **devices** (small device-share ring, a row per device with state and total, `tailnet · pulled every 30 s`). Inspecting a day adds the device split: `Fri 20 Nov 2026 220M mac-mini 61% · win-desk 29% · laptop 10%`. |
| details (`enter`) | Left: the range's figures. Right: a tree, `by device, then account`, each device with its accounts, tokens and share. |
| 2 sessions | Grouped by device, a header line per device (`mac-mini · this machine … 27 sessions · 2 live · 574M`). The device column became an account column. |
| 3 devices | Device-share ring; a row per device (system, state, last pull, today, range, all time, share) with that device's account split as a bar and legend under it; tokens per day stacked by device; a pulls log with the countdown to the next pull. |
| 4 accounts | One card per device, this machine first: account-share ring, totals, the accounts on that device with their quota windows, tokens per day stacked by account. Below: every account across its devices. |
| 5 models | Model-share ring and ranked list with a `by device` split bar per model; one chart per top model on one scale. |
| 6 projects | Treemap with each tile's harness split along its bottom edge; table gains a `by device` split bar. |

**Proposed tab order change:** devices is now tab 3 and accounts tab 4 (r6 and the app have accounts
first). Say if you want the old order back; nothing else depends on it.

**Colour rule kept:** a harness colour only means that harness. Accounts are steps of their harness colour.
Devices are three steps of the neutral grey, this machine brightest, because no hue is free. With one
device in scope it alone is lit and the others drop to `bg3`.

## Bare spots and what went in

Found by rendering the real screens (`src/agentmon/tui/views`) from the demo fixtures.

| where | was | now |
|---|---|---|
| dashboard, under the number | empty water | device strip that adds up to the number |
| side · sync | three lines of text | devices panel: ring, device rows, live pull state |
| side · quotas | bars per account, no device | two-tone bars, grouped by device, headline with the split |
| side · live | flat list | grouped by device, account and harness on each row |
| accounts | six equal cards, a thin line each | device cards with ring, stats, quota windows, stacked chart; cross-device table |
| devices | three-row table and a texture-only chart | ring, per-device account split, tone-stacked chart, pulls log |
| models | flat lines in the lower half | share ring, filled small multiples, by-device column |
| projects | flat grey tiles | harness split strip on every tile, by-device column |
| sessions | plain list, thin grey bars | device groups with counts, bars in harness colour |
| details overlay | one column of figures | second column: device, then account |

## Motion

Clocks, not tweens: each animation is a pure function of the time since one of five moments (the opening,
a tab's entrance, a tab switch, an overlay opening, a pull landing), so any frame can be drawn for any time
and nothing needs cleaning up. Default easing is cubic ease-out. Entrance times below are for a tab
switch; at the opening the same entrance plays 1.5x slower. With `motion = still` every one of them
returns its end state on the first frame.

| # | animation | trigger | duration | easing | still |
|---|---|---|---|---|---|
| 1 | Water fills the tank from the bottom, an eighth of a row at a time; fish and grass show only below the surface | opening (load, `r`) | 1200 ms | cubic in-out | tank is full |
| 2 | Chrome arrives: tab names wipe in left to right, clock, filter bar and key bar fade in | opening | 400 ms wipe; fades 330 ms at 130 / 200 / 650 ms | ease-out | all there |
| 3 | Section rules draw left to right, one after another in reading order | entrance | 300 ms each, 50 ms apart | ease-out | drawn |
| 4 | Hero number counts up as an odometer: the last digit wheel turns with the value, higher wheels turn during a carry | entrance | 800 ms after 160 ms (1.2 s at the opening) | ease-out | final number |
| 5 | Device strip fills left to right in step with the count; each label appears as its segment starts | same clock as 4 | same | same | full |
| 6 | Rings sweep clockwise from 12 o'clock (hero, side devices, devices tab, three account cards, models) | entrance | 480-560 ms after 120-480 ms | ease-out | whole ring |
| 7 | Ring centre label and legend rows fade in behind the sweep | entrance | 300 ms, rows 60 ms apart | ease-out | there |
| 8 | Calendar floods: squares take their colour week by week from the oldest | entrance | 260 ms a week, 7 ms apart (0.6 s in all) | ease-out | coloured |
| 9 | Charts rise from their baseline: model rows, stacked device columns, account areas, model small multiples | entrance | 400-440 ms, rows 70 ms apart, columns 12 ms apart | ease-out | full height |
| 10 | Bars grow and their percentages count with them: quotas, share bars, project bars, session bars | entrance | 380-400 ms, rows 35-80 ms apart | ease-out | full |
| 11 | Rows cascade in: live groups, session rows, device rows, account rows, treemap tiles | entrance | 240-380 ms, 9-110 ms apart | ease-out | there |
| 12 | Tab switch: the body starts 12 columns toward the side the new tab is on and settles while fading in; the tab name's accent cross-fades; then that tab's entrance plays | `1`-`6`, `tab`, click | 330 ms nudge, 200 ms accent | ease-out | new tab, complete |
| 13 | Rolling numbers: any figure whose value changes rolls from where it is to the new value | filter, range, device scope, live tokens, pull | 450 ms | ease-out | new value |
| 14 | Digit tick (r6): a hero digit that changes is lit briefly | live tokens | 180 ms | ease-out | none |
| 15 | Pull in flight: a short bright dash travels along the devices rule, title reads `pulling win-desk`; devices tab shows a progress bar | every 30 s, `p` | 600 ms | linear | title only |
| 16 | Pull arrived: the device's row is lit and decays (side panel, hero strip segment, devices tab row, new log line); a `+340K` chip replaces its total for 3 s; `pulled now`; totals roll (13) | pull lands | 900 ms pulse, 3 s chip | ease-out | chip and `pulled now`, no pulse |
| 17 | Overlays unfold from their middle row; the veil behind deepens with it | `enter`, `?` | 200 ms | ease-out | open |

Not animated on purpose: text never slides on its own, nothing loops except the water, and nothing replays
on a data refresh. Remote tokens are credited only when a pull lands, so the hero only jumps for a reason.

### Cost

Everything is bounded: once the last clock has run out, a frame is the same work as r6. Ring rasters are
cached per ring and reused during a sweep. Measured in the page (`?perf=1&at=…&dump=1`, headless Chrome):
about 4.5 ms a frame during the opening, 1.0-1.4 ms a frame afterwards, at 15 frames a second. That is the
mock's JavaScript, not the app; it shows the motion adds no steady cost, not what Textual will spend.

## Ring glyphs

- **Raster**: r6's, unchanged. Each cell is 2 x 4 pixels and is written as one octant character (Unicode 16),
  or a block element where the pattern is a half or a quarter. Gaps between slices are cut on pixel edges,
  1 to 3 pixels wide, so edges stay hard.
- **Sizes**: hero ring as r6; devices and models tabs, outer radius 24 px, inner 15.4; account cards 13 and
  8.5; side panel 8. Below 8 the gaps eat the slices, so nothing smaller is used. `?pietest=1` shows a sheet,
  bottom row is the small sizes.
- **Sweep**: the raster also stores each pixel's clock angle. A sweep at progress p shows pixels whose angle
  is under p x 360°, so the leading edge is a radial cut and each frame is a compare per pixel, not a new
  raster.
- **Slices under 1%** keep r6's minimum angle. In the models ring, everything after the top five is one
  `bg3` slice.
- **Bars** next to the rings are lower half blocks: `▄` for a full cell, `▖` for a half, so a bar resolves to
  half a cell. Two-tone quota bars and split bars are the same glyphs in two colours.
- **Fallback**: `glyphs.py` already picks octant, sextant, quadrant or half per terminal; the sweep mask
  works on whichever pixel grid the raster used.

## Build notes

All paths under `src/agentmon/tui/`. Nothing here was built; this is a mockup.

| item | module | note |
|---|---|---|
| Device x account data | `model.py`, `../query.py` | One query grouped by device and account for a range, plus per day for the stacked charts. `query.py` already sums per device. Everything in r7 derives from that one matrix. |
| Device scope filter | `state.py`, `side.py` (`draw_filter_bar`), `app.py` (key `v`) | `UiState.device` is already a query filter and is drawn as a chip. r7 draws the devices as a fixed row before the harnesses and adds `v` to cycle. |
| Motion clocks | `app.py`, `state.py` | Five timestamps on `UiState` (open, entrance, tab switch, overlay, pull per device). The short motion timer that already runs only while something moves keeps running until the latest clock ends. `motion = still` makes every helper return 1. |
| Wipe, fade, rolling number | `cells.py` | `wipe(rect, p)`, `fade(rect, p)` on a buffer region; `roll(key, value)` keeps from/to/start per key. |
| Rule draw-in | `cells.py` | Rule helper takes a progress; draw order gives the stagger. |
| Odometer count-up | `hero.py` (`draw_hero`, `DigitFlash`) | Draw two glyphs offset vertically for a turning wheel. |
| Device strip | `hero.py` or `views/dashboard.py` | One row of half blocks and one row of labels, width of the number. |
| Ring sweep, small rings | `ring.py` (`_raster`, `draw_ring`) | Return the per-pixel angle with the cached raster; `draw_ring` takes a progress. |
| Calendar flood, device split on a day | `calendar.py` (`draw_calendar`) | Progress per week column; the day line needs per-device day totals. |
| Model rows rising | `modelchart.py` | Scale heights by a per-row progress. |
| Live by device, two-tone quotas, devices panel | `side.py` (`draw_live`, `draw_quotas`, `draw_sync`) | `draw_sync` becomes the devices panel. Pull pulse reads the per-device pull time. |
| Pull events | `app.py`, `model.py` | The puller already knows when a pull lands; record time and token delta per device for the pulse, chip and log. |
| Sessions by device | `views/tabs.py` (`draw_sessions`) | Sort by device then start; header rows are not selectable. |
| Devices tab | `views/tabs.py` (`draw_devices`) | Ring, account split per device, tone-stacked columns in place of `device_texture`, pulls log. |
| Accounts tab | `views/tabs.py` (`draw_accounts`, `accounts_grid`) | Cards per device instead of per account; new cross-device table. |
| Models, projects | `views/tabs.py` (`draw_models`, treemap) | Ring, by-device split bars, split strip on tiles. |
| Tab switch nudge, overlay unfold | `views/__init__.py` (`draw_screen`) | Shift the body rows of the finished buffer; clip an overlay to a growing row band. |
| Water fill | `water/render.py` | A surface row for the opening; life drawn only below it. |
| Details overlay | `views/dashboard.py` | Wider box, second column from the device x account matrix. |

## Open questions

1. **Quota split by device is an estimate.** A provider reports one percentage per window. "52 from
   mac-mini, 36 from elsewhere" needs this machine's share of the window's tokens; the rest, including
   devices that are not linked, is "elsewhere". The mock has exact numbers; the app would estimate from
   tokens in the window. If that is too loose, the fallback is one tone and the words `account-wide`.
2. **Tab order** changed (devices before accounts), see above.
3. **The water under the big number is gone** on the dashboard: the device strip took that space. The fish
   keep the tank at the bottom and the gaps in the side column.
4. **Short account labels.** Where there is no room for `personal  opencode · api`, an account on a harness
   with a single account is labelled by the harness (`opencode`, `codex`), and Claude accounts by name
   (`work`, `personal`, `team`).
5. **The mock pulls 4 s after load** so the pulse is easy to see; the app would keep its own schedule.
6. **The opening takes about 1.5 s** end to end. `r` replays it; say if it should be shorter.

## Review switches

`?tab=devices` `?device=win-desk` `?harness=claude` `?range=7d` `?still=1` `?help=1` `?pietest=1` as in r6,
plus:

- `?at=800` draws every frame up to that time and stops there (how the shots were made)
- `?keys=3@2000,p@3000` presses keys at those times
- `?bump=5200` a batch of tokens on `win-desk`, pulled at that time
- `?dump=1` with `?at` writes the grid as text into the DOM; `?perf=1` adds the frame time

Shots: `01`-`02` opening at 0.2 s and 0.8 s, `03` settled, `04` and `09` a pull landing, `05` one device in
scope, `06` details, `07`-`14` the tabs and two mid-transition frames, `15` still, `16` help, `17`-`19` the
same opening taken in real time at 0.2 s, 0.8 s and 3 s.
