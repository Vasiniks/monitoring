# mntr · rain

This is a70 (direction A, decluttered about 70%) with a night-rain background, a new pie and a new motion pass. The layout, content, tabs, keys and URL state are all a70's. It still draws one 180×52 grid with one character per cell, using A's gapless renderer and `../shared/data.js`.

The ALL-TIME TOKENS number is unchanged: same HUGE font, vertical shading and drop shadow. Two additions: a light glint that sweeps across it now and then, and a brief brightening of each digit as it changes.

## What changed from a70

**Background: night rain**
- Every cell the data leaves empty becomes sky. It has a visible per-row gradient from deep navy at the top to a lighter horizon, a soft city glow low behind the bars, a soft vignette, slow cloud drift in the top rows, drifting mist banks at street level and a faint "rain sheet" shimmer.
- Rain falls in three depth layers, all leaning slightly left:
  - **far**: `'` `·` `.` with motion finer than one cell, kept faint
  - **mid**: dashed `╎` streaks, 3 cells long
  - **near**: long bright `▏│▕` streaks, 5 cells long with a fading tail. The left, middle or right line places the drop at third-of-a-cell steps.
- **The street.** Below the kerb, two rows of dark wet asphalt with fixed puddles.
  - Each puddle mirrors the colours standing above it: the bars, the umbrella, the wordmark and the lit sky. The reflection is blurred sideways and wobbles from frame to frame like disturbed water.
  - Drops that hit the kerb splash, and send a ripple of light through the puddle.
- Drops never cover text, numbers or chart cells. Within one column of text there is no rain, and within two columns there is only the far layer, so labels keep a clean margin. Tables (Sessions, Models, Projects) let only the faint far layer through.
- Drops splash on surfaces:
  - the lit rims of the NOW slabs, the bar tops, the pie ring and the robot's umbrella (an impact, droplets thrown up, then falling back wider)
  - the street kerb (a small crown and a ripple of light along the wet kerb)
  - on Devices, the device lids and bar tops
  - on Projects, the treemap tile tops
- **Lightning**: a distant flicker in six frames, first at 15.5 s and then every 26 to 50 s. The sky lifts, the slab rims catch the light, the robot's eyes go `O O`, and the glint runs across the number 170 ms later.

**How the rain follows the data**
- Intensity follows live **tokens per minute** over a 10 s window, after the harness filter.
  - The mapping is logarithmic: about 1M/min is a drizzle and about 5.6M/min is a downpour.
  - It is smoothed over about 1.3 s, so the rain swells and eases instead of jumping.
  - In the demo, work comes in a 58 s wave (about 1.6M to 4.4M/min), so the rain visibly pours and eases about every half minute.
  - In the real build, scale the range to the user's own history (for example the 10th to 90th percentile of their tokens/min over 7 days), so the rain always uses its full range.
- **Gusts.** When a big response lands (over about 24K tokens), the rain gusts: about 30% more and brighter drops, falling from the top for a second or two. The rate in the street caption lights up at the same moment.
- Heavier rain also means brighter near streaks, more splashes and slightly thicker mist.
- The drops take a 24% tint of the busiest harness in that window. With one harness picked, they take the tint of its busiest model, so a Claude-heavy minute rains faintly warm and an OpenCode minute faintly blue.
- With nothing running, the rain falls to a light drizzle and the robot naps under its umbrella. A small caption at the right end of the street reads `rain 2.3M tokens/min`, or `drizzle · nothing running`.
- Other tabs get the same sky with 70% of the drops.

**Pie**
- The pie is now a true-circle ring drawn in half-block pixels, which are square.
- **Anti-aliasing a terminal can do.** For each half-block pixel, compute its signed distance to the ring's outer and inner edges and to the slice's two radial cuts. That distance gives the pixel's coverage, and the pixel's colour is blended toward whatever is behind it (sky, mist, a lightning flash) by that coverage. Edge pixels fade instead of stepping, so the ring reads as round at 1x.
- Thin gaps (0.8 px) separate the slices. They are anti-aliased the same way.
- Each slice is shaded top to bottom, with a rim light on the outer edge and a soft drop shadow one pixel down and right.
- Every slice gets at least 3% of the ring, so the 1% harnesses stay visible.
- The selected slice (the largest by default) is pulled out by lifting its outer edge about 1 px. It stays concentric, so the ring never shifts, and every other slice stays inside the ring's outline.
- The centre shows the percentage in a 3×5 pixel font with a superscript `%`, and the slice name underneath.
- The legend is one tidy column to the right of the ring.
- Raindrops bead and splash on the ring.

**NOW column**
- The three zones are now slabs: a vertical gradient, a lit `▔` rim along the top that rain lands on, and the title set into the rim.

**History lane**
- The robot carries an umbrella. It walks while an agent is live, startles at lightning and naps when nothing runs.
- The figlet wordmark stands on the kerb.

## Motion (12 fps, all time-based)

**Entrance**
1. The number counts up over 1.9 s (quartic ease-out). Every frame shows whole, clean digits. A digit lights up briefly when it changes, so the high digits visibly settle first.
2. The glint sweeps across it.
3. Meanwhile the pie sweeps in one slice at a time, each easing into place, over about 1.2 s.
4. The bars grow from zero, left to right, with a 0.76 s stagger across the chart.
5. The storm rolls in over 2.6 s.

**Recurring**
- A glint about every 8 s, and one right after each lightning flicker.
- The live dots and spinners breathe with an eased brightness instead of a hard blink.

**Transitions**
- Changing the harness, the range or daily/hourly morphs every bar column from its old height and colour to its new one (0.54 s, ease-in-out, short stagger).
- The pie re-sweeps.
- The number ticks to its new value, with whole digits.

**Reduced motion**
- With `prefers-reduced-motion`, the frame timer is off. You get one composed still frame instead:
  - rain at the current intensity, with a few splashes caught mid-air
  - every entrance finished, no glint or lightning
  - the robot under its umbrella at "today"
  - "reduced motion" in the key bar

## URL parameters (new)
- `?rain=pour`, `?rain=drizzle` or `?rain=0..1` overrides the live intensity.
- `?lightning=ms` sets when the first flicker comes (default 15500).
- `?keys=d@3000,h@5000` is a review aid that presses keys at set times after load, so screenshots can catch transitions.

Everything from a70 still works: `?tab=`, `#tab=`, `?harness=`, `range`, `view`, `device`, `help=1`, `sel=N` and `detail=1`.

## Terminal rules kept
- Every effect is a character, a foreground colour, a background colour or bold in one cell. The glyphs are blocks `▀▄█▏▕▔`, box lines `│╎─`, braille and ASCII `' . · o ~`.
- There are no images, CSS gradients, blur or tweens. Gradients are per-cell background colours, and anti-aliasing is per-half-block colour.
- Glyphs from the "avoid" list in `docs/mockups-v3.md` (◆ ○ ⟳ ▾ ▶) are not used.

## Building it in Textual

**Where it goes**
- Draw the data first, as now, into a cell buffer: a char, fg, bg and bold per cell, plus two small masks.
  - `RA` holds the rain allowance per cell: 1 for open sky, 0.45 for far rain only, 0 for none.
  - `LAND` marks the surfaces drops can land on.
- Then run one ambient pass over the same buffer. It only touches cells whose background is still the empty colour.
- In Textual, the simplest form is one full-screen widget with a `render_line()` that builds `Strip`s from that buffer. The panels are part of the buffer, not separate widgets.
- If the panels must stay separate widgets, put a `RainBackground` widget on a lower layer, make the panels' backgrounds transparent, and give it the panel rectangles as the mask.

**State and timing**
- The rain is a list of particles, each with x, y, speed and layer. They are stepped by `monotonic()` time, so dropped frames never change the speed.
- The splashes are short-lived (x, y, kind, t0) records. Each one is 4 frames of a small sprite.
- Lightning is a 6-entry level table, indexed by frame.

**Cost**
- About 9.4K cells and at most about 600 particles, with 40% of them in the far layer.
- Per frame: one pass over the cells for sky, clouds and mist, plus one pass over the particles. The noise for the clouds and the sheets is a cheap value-noise lookup.
- In Python this is roughly 3 to 6 ms per frame at 12 fps.
  - Cache the sky gradient and vignette per resize. Only the cloud, mist and sheet terms change over time, and slowly, so update them every 3rd frame.
  - Keep the particles in parallel arrays (or numpy) if they ever reach thousands.
- **Output is the real cost.** Textual's diff rendering only sends changed segments, and rain changes roughly 600 to 1,200 cells a frame (an estimate). That is fine locally, but over SSH:
  - Halve the near layer when `TERM` or the frame time says it is slow.
  - Turn the rain off with `MNTR_AMBIENT=0` or when `TEXTUAL_ANIMATIONS=none`, and show the reduced-motion still instead.
- **Colour:** the sky needs truecolor. On 256-colour terminals, quantise to about 6 sky shades and drop the sheet shimmer. Otherwise the gradient bands.

## Known issues
- The street reflection and the mist are per-cell background colours, so at 1x their edges are visibly cell-shaped (horizontal banding in the mist, blocks in the puddles). That is the honest terminal look, but it is coarser than the rest of the page.
- The pie is still made of half-block pixels. It is round and soft-edged at 1x, but at 2x and above you can see the pixels.
- On the lower Accounts cards the quota track is close to the card colour, because the cards now take a little of the sky's lighter colour.
- The first lightning (15.5 s) and the first sync come earlier than they would in real use, so they show up in demos.
- Session titles still repeat, because the demo data has only 12 titles.
- The tint is subtle by design (24%). When Claude is the only live harness, the rain reads warm-grey rather than orange.
