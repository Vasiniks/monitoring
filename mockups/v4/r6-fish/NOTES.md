# mntr · round 6 · aquarium (r6-fish)

Built from `r5-rain`. Three changes: a new main column (number and ring, activity squares, one chart per
model), a ring with hard edges drawn in octants, and an aquarium in place of the rain. The side column
(live, quotas, sync), the hero digits and the night colours are as they were. The sodium palette and the
`p` key are gone.

The page is a fake terminal: a 180 x 52 character grid on a canvas. Every cell holds one character, one
foreground, one background and a bold flag, so everything on screen can be drawn by a real terminal. Demo
data only (`../shared/data.js`).

## Colour tokens

One table (`C` in `index.html`), one job per token.

| token | value | job |
|---|---|---|
| bg0 | #0A0F14 | ground, and the water at depth |
| bg1 | #11161D | top bar, key bar, overlays, selected row |
| bg2 | #1B2129 | empty part of a meter, an empty day, the number's shadow |
| bg3 | #272E38 | data outside the range |
| fg0 / fg1 / fg2 | #E9EDF2 / #AFB8C4 / #6F7A88 | key numbers and names / text and titles / labels, axes, hints |
| rule | #2F3742 | section rules |
| accent | #F4A9B6 | what is selected, the unit letter B, today |
| claude, opencode, codex, muse, gemini | #BE5F04 #5480DE #83A64A #A65CAB #00ACB8 | harness data only, including the fish of a live session |
| warn / over | #F4CD4B / #E0364A | a quota at 75% / at 90% |
| water | #0D1B27 | new: the water under the top bars; fades to bg0 toward the bottom |
| fish | #86A7BD | new: life with no harness (the school, the seagrass) |
| bubble | #C6D7E6 | new: bubbles |

Everything else on screen is a blend of two tokens: the water gradient, life dimmed toward the water with
depth, the digit shading, the five calendar steps, and the steps that tell one harness's models apart.
Removed with sodium: the second palette, the texture table and the rain tokens.

## Main column

One grid: content from col 4 to col 131; the calendar and the model charts share an 18-column label
gutter, so both plots start at col 22.

| rows | section |
|---|---|
| 3-16 | all time: the number (rows 5-14), the ring (cols 83-107), its legend (col 112) |
| 15-18 | water (under the number) |
| 19-27 | activity: rule, month labels, seven rows of squares |
| 28 | gap |
| 29-45 | models: rule, one empty row, five charts of three rows, one time axis |
| 46-50 | water: the tank, across the whole width, on every tab |

**Activity.** One square per day, weeks as columns, Monday on top, 55 weeks (a year and three weeks).
A day is two cells by one row. The square is drawn smaller than its box, so each day has a gap to the
right and above: `▆` plus the octant that fills the left column's lower three pixels (13.2 px square,
4.4 px gaps at 1x). Fallbacks: two sextants, then `■` and a space. Five steps of one hue: bg2 toward fg1
for all harnesses, bg2 toward the harness colour under a filter; thresholds are the quintiles of the days
shown; a day with nothing is plain bg2, which still differs from the water. `← →` move a week, `↑ ↓` a
day; the selected day turns accent and the rule shows its date and total. `Esc` clears it.

**Models.** Small multiples on one time axis: the top five models of the current range (30 days by
default; `t` changes the range, `d` switches to hourly). Each row: swatch and name, peak, an area in the
harness colour (eighth blocks over two rows, 16 levels, interpolated between points), total and share.
Each row is scaled to its own peak, and says so in the rule; the models tab keeps one scale for all five.
Rows are told apart by position, not colour. Days outside the range are bg3.

## The ring

Drawn in sub-cell pixels with hard edges: a pixel belongs to a slice or it does not. No blending, so the
outline is crisp at 1x.

Every slice is an annular sector: cut by the inner radius, the outer radius and two straight gaps. No
slice is ever trimmed to make room for another.

A cell has two colours, so a ring cell is one slice and the water. That sets the gaps:

1. A gap is a straight band of water along the radius between two slices, the same number of pixels wide
   along its whole length.
2. It is as thin as it can be while no cell holds a slice on each side of it: one pixel near upright or
   level, up to three on a diagonal, where a cell (2 x 4 pixels) straddles the cut.
3. A gap within 8.6 degrees of upright or level is drawn exactly upright or level, one pixel wide. Over
   the ring's width the true radius drifts under two thirds of a pixel from that, so the step it would
   have is rounding noise. This is hinting, as in fonts.
4. Thin slices sit where edges are cleanest: the longest run of thin slices (each under about 7% of the
   ring) is centred on 12 o'clock. With no thin slice the ring starts at 12 o'clock.
5. Minimum slice: room for two pixels of colour between its gaps at mid radius, which is 11.6 degrees.
   The 3 degrees asked for is one pixel at this radius, the width of a gap, so it would not survive. The
   legend has the true share.

`?pietest=1` draws 21 rings at different splits and rotations, with the gap widths under each.

| glyph set | pixels per cell | result |
|---|---|---|
| octants (default) | 2 x 4, square | round; gaps one pixel wide near upright or level, two or three on diagonals; the only set with square pixels |
| sextants | 2 x 3 | round enough; pixels are 4.4 x 5.9 px, so gaps differ a little by direction |
| quadrants | 2 x 2 | visibly stepped; small slices lose their shape |
| half blocks | 1 x 2 | coarse; kept only as the last fallback |
| two colours per cell (fg slice, bg slice) | | tried and dropped: no gap between slices, and three-colour cells still need a rule |

`?glyphs=octant|sextant|quadrant|half` switches the whole page (ring, squares, water), so the four can
be compared side by side.

**Glyphs needed**

- Octants: U+1CD00-U+1CDE5 (230 characters, Unicode 16).
- Octant patterns that live elsewhere: U+1CEA8, U+1CEAB, U+1CEA3, U+1CEA0 (corner pixels), U+1FB82,
  U+1FB85 (upper quarter, upper three quarters), U+1FBE6, U+1FBE7 (middle pixels), and from the old block
  elements: `▘ ▝ ▀ ▖ ▌ ▞ ▛ ▗ ▚ ▐ ▜ ▄ ▙ ▟ ▂ ▆ █` (U+2580-U+259F).
- Sextant fallback: U+1FB00-U+1FB3B plus `▌ ▐ █`.
- The mapping from pattern to character is in `OCT` and `SEX` in `index.html`; it was checked against
  UnicodeData 16.0.0 (no mismatches).

**Terminals.** From release notes and issue trackers, not tested here; check each before relying on it.
Octants are drawn by the terminal itself (no font needed) in kitty, Ghostty, foot, WezTerm (recent
builds), VTE-based terminals, mintty, and Rio. Sextants are drawn natively by nearly every current
terminal; xterm, urxvt and QTerminal are the exceptions. Windows Terminal: octants unconfirmed. If a
terminal takes octants from a font instead, they will not line up. The four corner characters and the
four from U+1FB82-U+1FBE7 sit outside the octant block and have been wrong in at least one terminal while
the block itself was right, so a start-up test has to include them.

Fallback order for the app: octants, then sextants, then half blocks. The choice should be a setting with
a detected default, not a guess from `TERM` alone.

`scripts/glyphcheck.py` does not know these ranges. It would need U+1CD00-U+1CDE5, the eight extra
characters above and U+1FB00-U+1FB3B added. Not edited in this round.

## The water

**What it means**

- A fish in a harness colour is a live session. Its length follows the session's tokens (10 columns for a
  new session, 20 at 33M, square root in between). It swims faster while the session works. Every batch of
  tokens lets out bubbles at its mouth. It swims in from the side when the session starts, or when a filter
  lets it through, and out when the session ends.
- The school, in the fish token, follows live tokens per minute: more fish and faster as the rate rises
  (about 1M a minute is quiet, 5.6M is busy). Two schools: a near one, and a far one that is smaller,
  dimmer and slower.
- Seagrass along the bottom sways slowly. It carries no data.

**How a fish is made.** A body plan is a few fractions of the body length (back and belly profile, fins,
tail fork). There is one plan per harness, so shape backs up colour. The fish is built along its spine:
every point has a yaw, the head's leads, the tail's follows, and a wave of yaw runs down the body as it
swims. The view is a side view from slightly above, so the wave shows as the tail lifting and dropping.
A turn is a squash: over about three frames the body shortens to 30% of its length while the fins and tail
fold flat, then it widens again facing the other way. At its narrowest it is still a short fish with an eye
and a tail, never an end-on view. Speed is burst and coast:
it beats the tail up to a little over the speed it wants, then glides. The paired fin opens and closes at
half the tail's pace. Details are holes (an eye, the edge of the gill cover), so they work with one colour
per fish.

**Never over data.** After the data has drawn, a mask marks the cells that are empty, not claimed by a
section and not next to text. Life is drawn only there. Fish rest only where they fit in open water, and
only in places they can reach from a side of the screen without crossing a section. To change waters a
fish leaves through the side and comes back in at the new height, so it is cut only by the screen edge.
Two fish in one water avoid passing each other. The ring keeps its whole column, so a claude fish never ends
up against the claude slice.

**Rendering.** World units are octant pixels (360 x 208). Shapes are stamped as rectangles into a small
3 x 3 supersampled buffer and thresholded to the sub-cell pixels of the glyph set, so the same code draws
octants, sextants, quadrants or half blocks. Per cell, the nearest thing takes the foreground; the water is
the background. Motion is sub-cell: a fish moves 4.4 px at a time at 1x, at 15 frames a second.

**Reduced motion.** One complete still frame: the water is run for six seconds before the first frame, so
the fish are placed, then nothing moves. `?still=1` forces it.

**Other motion.** As before: a changed digit brightens, and today's end of the model charts grows, both
180 ms ease-out. Nothing else animates.

## Textual mapping

- **Layer.** Put a `Water` widget on the lowest layer of the screen (`layers: water data;`) at full size,
  and the sections on the layer above, with the waters as real layout gaps between section widgets. Then
  the gaps show the water with no per-cell masking. The mask in the mock becomes: the union of the section
  widgets' regions, plus one column around text. To verify in Textual: whether a section widget can leave
  its own unused cells see-through. If it cannot, margins inside a widget (the strip left of the squares)
  stay closed, and nothing else changes.
- **Drawing.** `Water` uses the line API: `render_line(y)` returns a `Strip` built from that row of the
  cell buffer. A timer (`set_interval(1 / 15, ...)`) steps the simulation and calls `refresh(region)` for
  the rows that changed, not the whole widget.
- **Update cost.** Three fish, about 25 school fish, the grass and a few bubbles change roughly 300 to 500
  of 9,360 cells per frame, on about 12 rows. The data layer does not repaint.
- **CPU.** Estimate, not measured: with fish poses cached as pre-rasterised cell sprites (16 tail phases
  per facing and size) the per-frame work is the simulation, blitting and about 12 strips, 2 to 4 ms in
  Python, so 3 to 6% of one core at 15 fps, plus the terminal's own drawing. Rasterising every fish every
  frame in pure Python would cost several times that. Fall back to 8 fps, or to the still frame, on slow
  terminals or over SSH.
- **Size.** Pool finding is driven by the mask, so it adapts to any terminal size; with no room, fish wait
  out of sight.

## Keys and URL parameters

Keys: `1`-`6` tabs, `h` harness filter, `t` range, `d` daily or hourly, arrows inspect a day, `enter`
details, `?` help, `q` or `Esc` quit.

Parameters: `?tab=`, `?harness=`, `?range=`, `?view=hourly`, `?day=YYYY-MM-DD`, `?glyphs=`, `?still=1`.
Review aids: `?pietest=1` (the ring at 21 splits and rotations), `?fishtest=1` (every body plan at four
sizes, a turn, a tail beat, the schools),
`?life=0..1` (fix the activity level), `?leave=ms` and `?arrive=ms` (end or start the first live session),
`?keys=`, `?bump=ms`, `?fixdt=1` (fixed time step for film strips).

## Known issues

- A fish that changes waters is off screen for a second or two. That can read as a session ending; the
  live list is the source of truth.
- The largest fish (about 20 columns) fits only the tank and the gaps of the side column, so the water
  under the number only ever holds the smaller ones.
- Diagonal ring gaps are two or three pixels wide and upright ones are one, so gaps are not all equal.
- The ring no longer always starts at 12 o'clock: it rotates to put its thin slices at the top.
- All three demo sessions are claude, so only the claude body plan shows on the dashboard; the others are
  on the `?fishtest=1` sheet.
- Far school fish fade out for a moment when they cross text on their way to another water.
- fg2 labels on the water token are about 4.0:1, a little under r5's 4.4:1 on bg0.
- Under a harness filter, the darkest model step (the fourth model) is faint in the ring.
- Octant support differs by terminal and was not tested on real terminals in this round.
