# mntr · the aquarium

This builds on `a70-opus`, which is left unchanged. The layout, content, tabs, keys, URL params (`?tab=`, `#tab=`, `?harness=`, `range`, `view`, `device`, `help=1`, `sel=N`, `detail=1`), the name **mntr** and the gapless 180×52 canvas cell renderer are all kept.

The ALL-TIME TOKENS number is the same HUGE font, with the same top-to-bottom shading and drop shadow. Two things changed:
- A glint passes over it now and then.
- The count-up shows whole digits on every frame. The old odometer showed half-rolled glyphs mid-count, such as "31.2?B".

Everything behind the content is now water.

## Background: the tank

All of it is cell backgrounds and ASCII, drawn every frame at 12 fps.

**Water**
- Every cell's background is a vertical gradient: slightly teal and lit near the surface (`19,43,55`), deep blue-black at the floor (`5,10,17`).
- A vignette darkens the corners.
- Four light shafts, each with a brighter core, lean down from the surface and sway slowly. They are clearly visible behind the number and the chart.
- Caustics ripple over the sand rows (43–50).
- The top 4 rows shimmer.

**Floor**
- A dune line of sand in two tones, with grains (`.` `,` `·`).
- 26 seaweed stalks in clumps along the strip above the sand, in three greens (kelp, sea and olive).
- The stalks are zigzags of `(` `)` at 34–54% strength. The zigzag flips in a wave that ripples up each stalk, and the upper stalk bends a column either way.

**Glass card (NOW panel and the other panels)**
- A slightly lighter vertical gradient.
- A `▔` rim along the top.
- Quadrant-block corners.
- A soft drop shadow, darkened into the water cells below and to the right.

**Life**
- Fish: `><>` `<><`, `><(((°>` `<°)))><`, and a 3-row big fish:
  ```
  \  ,---.        .---,  /
   >(   o >      < o   )<
  /  `---'        '---`  \
  ```
- Session fish are bold, at 42–55% strength, with a brighter eye.
- A school of nine tiny `<·` fish, dimmer at about 20%.
- Two jellyfish (`.-.` `(   )` `)|(`) in lavender and pale blue. They pulse up a row, sink back and trail their tentacles. One drifts through the band between the number and the chart, one above the right-hand bars.
- Bubbles (`.` → `o` / `°`, 30–48% strength) rise from eight vents. Some are in open water; others sit in the gaps between panels:
  - dashboard: col 131 between the chart and NOW, and col 178 at the right edge
  - Accounts: cols 59 and 118 between the cards
- Fish also let out bubbles.

**Rules for ambient life**
- It is mixed into the water colour: about 20% for the school, up to 55% for session fish.
- It is never drawn on a cell the content claimed. Every `setc` and `pane()` marks an occupancy mask, which is widened by two columns next to text, so a bubble never reads as part of a label.
- So fish swim *behind* the number, pie, bars and cards and come out the other side.
- A column of a tall fish is drawn only when the whole column is in open water. Fish slip behind the *side* of a panel, but a panel's top or bottom edge never leaves a strip of fish in a gap.
- A fish that is mostly hidden fades out. It is fully drawn at 90% visible and gone at 50%, so a narrow gap never shows a stray fragment.
- Fish and jellyfish bodies are filled, so a bubble never shows through them.

## The fish are the live sessions

- **One fish per live session**, coloured by its harness (Claude is coral, OpenCode is blue, and so on).
- **Size follows the session's tokens:**
  - under 8M is `><>`
  - 8M to 20M is `><(((°>`
  - over 20M is the 3-row fish
- **Busy fish swim faster.** A fish that has had an event in the last 3.5 s eases up from about 1.3 to about 6 cols/s, then slows back down.
- **Every response lets out a bubble.** It is a big `o` if the response was over 30K tokens.
- **A new session swims in from the left.** In the demo, an OpenCode `web-app` session starts at 4.2 s:
  - the top bar goes from "3 live" to "4 live"
  - LIVE NOW gets "+1 more" and a soft highlight on the new row
  - a blue fish enters
- **The harness filter empties the tank.** Fish of other harnesses fade out over about 0.4 s and come back when the filter is cleared.

## The pie, redone

**Shape and drawing (anti-aliased half blocks)**
- A true circle in pixel space: R1 16.5, R0 12. One column by half a row is one square pixel, and every cell is `▀`, with the top pixel as fg and the bottom pixel as bg. That gives two fully free colours per cell, the most a terminal allows.
- Each pixel is sampled 5×5 for how much of it is covered by each slice, the unrevealed track and the drop shadow.
- Every frame, those colours are blended with the water under the pixel by coverage. Edge pixels fade into the water over one pixel instead of stepping, and the ring reads round at 1x.
- The coverage is cached until a value, the sweep, the selection or the pull-out changes. Composing it with the live water is about 1,300 pixel blends per frame.

**Slices**
- 0.8 px grooves separate the slices and show the water through them.
- Each slice has the number's top-to-bottom shading.
- A soft drop shadow runs down and to the right: full under the first pixel, about half beyond it.
- The selected slice moves out along its mid-angle by 1.1 px, as a whole arc.
- A slice over half the ring stays in place, because moving it pushes the whole ring off-centre and makes the small slices stick out. It is set apart by grooves about 2 px wider at its two ends instead. This is the default case (Claude 80%), so every slice stays inside one circular outline.
- Every slice gets at least a 3.4 px arc, so Codex and Gemini at about 1% read as small wedges.

**Centre label**
- The percentage is drawn in **SMALL**, a new 6×8 px font with 2 px strokes, made as a smaller sibling of the HUGE font.
- It uses the same shading and shadow, with a superscript `%`.
- It sits inside R0 with a clear margin.
- The slice name goes underneath.

**Legend**
- One column, with a square in each slice's colour and the name truncated to 10.
- Each name fades in with its slice.

The quota headline ("88%") uses SMALL too, so the screen has one type family for numbers: HUGE, then SMALL, then text.

## Animation (12 fps, all per-frame redraw)

**Entrance**
- The number counts up in whole digits: every frame is a real, readable number. A glint then sweeps across it at 2.15 s.
- Later, when live tokens change a digit, that digit brightens and fades back over about 0.5 s instead of rolling.
- The pie track fades in. The slices sweep in **one after another**, each eased, with bigger slices taking longer (300 ms to about 2 s). Then the largest slice eases out.
- Bars grow from the baseline with a left-to-right stagger.
- Labels, ticks and the NOW card fade in by zone.
- The quota number counts up and its bars grow, staggered by account.

**Glint**
- A diagonal Gaussian band passes over the number and the pie every 8 s and lasts 1.15 s.

**Breathing**
- The live dot in the top bar, the LIVE NOW dot, today's bar marker and the sync cursor all fade in and out slowly.
- Nothing blinks.

**Changes**
- Changing the filter, the range or daily/hourly *tweens* the bars from their old heights, with a stagger, using ease-in-out.
- When the bar count changes, the bars grow in instead.
- The number tweens from the value it showed.
- The pie re-sweeps.
- Quotas glide from what was on screen. They do not recount from zero.

**Removed**
- The robot.

**Reduced motion** (`prefers-reduced-motion`)
- The frame timer does not run. One still frame is drawn:
  - fish placed in their lanes
  - bubbles caught mid-rise
  - the pie fully drawn with the largest slice out
  - full values
  - "reduced motion" in the key bar

## Other tabs

Every tab is drawn over the same tank:
- **Sessions**: the detail opens as a glass card.
- **Accounts**: six glass cards with shadows.
- **Devices** and **Models**: open water.
- **Projects**: the treemap and table.

These tabs get the same fades, breathing and staggered bars, in a lighter version without a per-tab entrance. The help overlay gains a short "THE AQUARIUM" section explaining the fish.

## Terminal-buildable

- **Cells:** one character per cell, with fg, bg and bold only. The only new characters are `°` (Latin-1) and `▔` (U+2594).
- **Sub-cell detail:** eighth blocks, quadrants, half blocks, braille and box drawing only. There are no images, CSS effects or alpha. The pie's anti-aliasing is just a per-cell fg/bg colour on `▀`.
- **Fading:** "dim" means the colour is mixed toward the cell's water colour, which is computed per cell. A terminal would do exactly the same.
- **Glint and shading:** these are per-cell fg colours, so they port directly.

## Textual: how the ambient layer would work, and what it costs

**Use one compositor widget, not a background widget under panels.**
- Textual blends an alpha background with the widget's parent or Screen, not with a widget on a lower layer.
- So a panel widget on top of an `Aquarium` widget would hide the water completely: no gradient between bars, and no fish passing between the digits.
- Build the dashboard as one Line-API widget that owns a `cells[52][180]` buffer, the same way this mockup works:
  1. Each zone becomes a draw function, not a widget. It writes cells and marks an occupancy mask.
  2. Dilate the mask by one column next to text.
  3. The ambient pass writes only where the mask is clear.
  4. `render_line(y)` turns a row into a `Strip` of segments, merging runs with the same style.
- Keep input, focus and hit regions in a small table. This mockup already has them.

**Compute: cheap if you vectorise.**
- Precompute gradient × vignette when the size changes, as a numpy `(52, 180, 3)` array.
- Per frame, add the shafts and caustics only on the rows that move (about 12 rows). Shafts can update at 4 fps.
- The sprites are tiny: 5 fish of 3–27 cells, the school of 18, two 15-cell jellyfish, a few dozen visible bubbles and about 90 seaweed cells.
- The pie's coverage is computed only while it animates, at 34k samples per frame. In Python, use numpy or precompute the sweep frames.
- Expect about 1 ms per frame in numpy. Pure Python over all 9,360 cells would be 30–60 ms, so avoid it.

**Output: the real cost is bytes to the terminal.**
- Each changed cell can need a true-colour SGR (`\e[48;2;r;g;bm`, about 20 bytes).
- A full repaint is 9,360 cells × 20–40 bytes, which is 200–350 KB per frame, or 2.5–4 MB/s at 12 fps. That is too much over SSH.
- To reduce it:
  - quantise the water to about 24 levels so most cells do not change between frames
  - redraw shafts slowly
  - call `refresh()` only on dirty rows
- Then a typical frame changes 300–600 cells, which is about 10–20 KB, or about 150–250 KB/s. That is fine locally and acceptable over SSH.

**Fallbacks**
- On 256-colour terminals, the water should step every few rows to avoid banding.
- Under `TEXTUAL_ANIMATIONS=none`, or when the app is unfocused, draw the still frame and stop the 12 fps interval.
- Drive all motion from `monotonic() - t0` so that a dropped frame never desyncs anything.

## Known issues

- **Pie resolution:** the ring is 33 px across. At 2x you can see the pixels, and the 1% slices are 2–3 px wedges.
- **Large slices:** a slice over half the ring is marked by wider grooves, not a pull-out, so the "selected" look differs between big and small slices.
- **Caustics:** on the sand they are cell-sized, so they read as soft blocks rather than lines.
- **Contrast:** the light shafts lift the water behind labels a little. Dim labels such as "since 11 Mar 2025" lose some contrast while a shaft passes.
- **Demo timing:** the new session at 4.2 s is much sooner than real life. The simulator also sends 30% of events to it so that its fish is visibly busy.
- **Fish shape:** fish change shape abruptly when a session crosses 8M or 20M tokens. The thresholds are arbitrary.
- **Data:** the pie's minimum arc slightly overstates slices of about 1%. The centre label still shows the true share.
- **Copied from a70:** session titles repeat, because the demo data only has 12 titles.
