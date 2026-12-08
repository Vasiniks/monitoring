# mntr · rain, round 5 (r5-rain)

This is a copy of `r4-rain`, redone with one colour system, better rain and a less generic look. The user asked for "a consistent color scheme, better animations, non ai looking ui". It is still one 180×52 grid with one character per cell, the same renderer and `../shared/data.js`. The data, the keys and the big number's shape and shading are unchanged.

`?palette=night` (the default) or `?palette=sodium`. Press `p` to switch.

## Colour: one token table

Every colour comes from `PALETTES` at the top of the script. No hex or rgb value appears anywhere else; a check of the built file finds hex values only on the ten lines of that table. The only other colours on screen are blends between two tokens:
- the sky's gradient from bg0 down to bg1
- rain fading into the sky
- the anti-aliased edges of the ring
- the big number's top-to-bottom shading (fg0 to fg1, and the accent toward bg0 for the unit letter)
- the 66% veil behind overlays

| token | job | night | sodium |
|---|---|---|---|
| bg0 | the ground: the canvas and the sky | `#0A0F14` | `#0F0A06` |
| bg1 | bands: the top bar, the key bar, overlays, the selected row | `#11161D` | `#17110C` |
| bg2 | tracks (the empty part of a meter or share line), the big number's shadow | `#1B2129` | `#221B14` |
| bg3 | inactive data: days outside the range, leading zeros, the other devices | `#272E38` | `#32281F` |
| fg0 | bright: key numbers and names, the hero digits, keys | `#E9EDF2` | `#F0E5D2` |
| fg1 | text: body text, section titles, tool names, "this device" | `#AFB8C4` | `#BEB09E` |
| fg2 | dim: labels, axes, hints, the "since" line | `#6F7A88` | `#837565` |
| rule | section rules, the floor line, overlay borders | `#2F3742` | `#3E3328` |
| accent | the selected tab, filter and view, the unit letter B, the inspected bar, "today" | `#F4A9B6` rose | `#FBDE46` lamp yellow |
| claude | harness data only | `#BE5F04` | `#C58132` █ |
| opencode | harness data only | `#5480DE` | `#CE944A` ▓ |
| codex | harness data only | `#83A64A` | `#D7A861` ▌ |
| muse | harness data only | `#A65CAB` | `#E1BA79` ▒ |
| gemini | harness data only | `#00ACB8` | `#EBCD90` ░ |
| warn | a quota at 75% or more | `#F4CD4B` | `#F27636` |
| over | a quota at 90% or more | `#E0364A` | `#E0383B` |
| rain | the light the drops catch (an extra token; see below) | `#C6D7E6` | `#EFC283` |

That is 4 bg, 3 text, 1 rule, 1 accent, 5 harness, warn and over, as asked, plus a 17th token: **rain**. The drops need a colour of their own. Using fg0 made them read as text, and a harness colour would give them a meaning they do not have. Rain is neutral in both palettes: a cool grey-blue in night, lamp-lit amber in sodium. It is never tinted by a harness any more.

**Contrast on bg0.** In night: fg0 16.4, fg1 9.6, fg2 4.4, accent 10.3 and warn 12.5. In sodium: fg0 15.8, fg1 9.3, fg2 4.4 and accent 14.7. Every harness colour is at least 4.3 (night's muse; Claude is 4.4).

**Rules for using the tokens**
- Harness colours appear only on harness data: bars, the ring, swatches, legends, share lines, the account sparklines and the sessions colour strip. Chrome never uses them. Tool names, the "claude" label on live sessions, "this device" and section titles are text tokens.
- The accent marks only:
  - the selected tab, harness filter and daily/hourly view
  - the unit letter
  - the inspected bar
  - "today" / "now" on the chart axis
  - the ▌ marker on the selected session
- Quotas are fg2 (neutral) below 75%, warn from 75% and over from 90%. There is no green.
- **Night's accent is a warm rose.** Claude is the warm orange among the harnesses, and gold, amber and red were already taken by Claude, warn and over. Rose is warm, is not a harness colour, and sits 24.5 ΔE from Claude and 17.4 from warn.

### Night harnesses: validator result

`node validate_palette.js "#BE5F04,#5480DE,#83A64A,#A65CAB,#00ACB8" --mode dark --surface "#0A0F14"`

| check | adjacent (series order, with wrap for the ring) | `--pairs all` |
|---|---|---|
| Lightness band, L 0.48 to 0.70 | PASS (L 0.59 to 0.68) | PASS |
| Chroma floor 0.10 | PASS (C 0.12 to 0.15) | PASS |
| CVD separation (protan/deutan) | PASS, worst 8.8 (gemini–muse, deutan) | PASS, worst 8.7 (muse–opencode and claude–codex, deutan) |
| Normal-vision floor 15 | PASS, worst 24.2 | PASS, worst 15.1 (gemini–codex, gemini–opencode, opencode–muse) |
| Contrast vs surface, 3:1 | PASS (4.3 to 7.0) | PASS |

**The palette changed during this round.** The first set (`#CF754E #48A1DB #6FAA62 #9082D7 #32ADA7`) passed on adjacent pairs, but `--pairs all` found opencode–muse at **2.5** under deutan. In the stacked bars, codex is often absent, so opencode and muse touch on most days. The adjacent check does not see that.

The current set was found by a search that required every pair to stay apart. It gives up a little matching: L spans 0.09 and C spans 0.03. In return, any two harnesses can sit next to each other in a stack. Lightness is the one channel that survives colour blindness, so a small spread is what buys the separation.

### Sodium: validator result

`node validate_palette.js "#C58132,#CE944A,#D7A861,#E1BA79,#EBCD90" --mode dark --surface "#0F0A06"` gives:
- Lightness band: FAIL. Four colours sit above 0.70.
- Chroma floor: FAIL for muse and gemini (C 0.094 and 0.085).
- CVD separation: FAIL, worst 4.8.
- Normal-vision floor: FAIL, worst 5.0.
- Contrast: PASS.

**The failures are by design.** In sodium, colour does not carry identity; texture does. The five harnesses are one narrow amber-to-umber ramp, ordered by lightness. Each has a texture:

| claude | opencode | codex | muse | gemini |
|---|---|---|---|---|
| █ solid | ▓ dense | ▌ stripes | ▒ medium | ░ sparse |

The texture is used the same way in the stacked bars, the ring (any cell inside a slice takes the slice's character), the legend swatches, the models list, the filter bar, the live list and the account cards. The ramp's lightness order gives a second, weaker cue. Sodium is therefore also the palette to recommend for colour-blind users.

Within one harness, in either palette (`?harness=claude`), models keep the harness colour and differ by texture, in rank order: █ ▓ ▌ ▒ ░.

## What was removed, and why

| removed | why |
|---|---|
| The mid-size and small display numerals: the ring's centre, the quota headline, the account totals and the device totals | One display numeral (the hero) is a focal point. Five of them make a template. They are now plain bold fg0 text. |
| Filled cards and slabs, lit from the left, with rims | They were the most "dashboard kit" element. Now every section has the same thin title rule, `── live ─────── 3 running ──`, and grouping comes from spacing. |
| Upper-case eyebrows and tracked letters (`LIVE NOW`, `DAILY TOKENS · last 30 days`) | One title style, lower case, no qualifier unless it differs from the global range. "last 30 days" is gone because the filter bar already says `range 30d`. Hourly keeps "last 45 hours" because that differs from the range. |
| The ASCII art: the laptops in sync, the packets, the figlet wordmark in the help overlay | The rain is the only illustration. Sync is now one line per device (name, state, last sync) plus a dim `OneDrive/mntr · merged every 2 min`. Help starts with a plain `mntr monitoring`. |
| Harness-tinted rain | The rain had no harness meaning, so the tint broke the rule that harness colour means harness. |
| The green, yellow and red quota bars | Green made "fine" loud. Neutral until 75% keeps attention for what needs it. |
| Coloured tool names and harness-coloured labels in the live list | Text tokens only. The swatch beside each line carries the harness. |
| The accent on tab numbers, keys, the clock and "this device" | The accent now has four jobs, so it reads as "selected". |
| Gradient and lit bar faces, and gradient pie slices | Flat colour, one per series. |

## Layout

The layout is the same: the hero and the ring on top, tokens per day and models on the bottom row, and live, quotas and sync in the side column. Within it:
- **Band.** The empty band between the top block and the bottom row is now **4 rows**: rows 27 to 30 under the ring, and 5 rows under the legend on the left. In r4 it was 12.
- **Chart.** The chart is **13 rows** tall (rows 35 to 47); r4's was 10. The models list sits on the same rows, at 2 rows per model (name, then share line), top-aligned with the plot.
- **The ring and its legend.** The ring grew a little (20 rows, from 18) so that the top block reaches the band. Its legend moved from beside the ring to two rows of three under the number: swatch, name and share. A legend beside the bigger ring would have had to cut "opencode" short.

  This is the one real layout change. It also fills the open area that sat under the number. The coordinator's brief said "keep the layout", so call this out if it is not wanted.
- **Section gaps.** Main-column sections leave the same gap under their title rule: 3 rows from the rule to the ring and from the rule to the bars.

## Motion

**Rain: three depth layers under one wind.** Speeds are in rows per second.

| layer | look | speed | at full strength |
|---|---|---|---|
| far | dim (20%), half a cell long, drawn with ╵ and ╷, so it steps by half a cell | 5 to 8 | 760 drops |
| mid | 38%, 2 cells long, fading tail | 12 to 17 | 300 drops |
| near | 88% at the head, 4.5 cells long, a tail that fades 85% to its end | 26 to 34 | 130 drops |

- **Wind.** The slant is about 1 column per 4 to 5 rows (0.22 columns per row), leaning left. It drifts on two slow sines with periods of about 57 s and 23 s, so it never jumps. Every layer shares the same slant.
- **Sub-cell motion.**
  - Far drops move in half cells.
  - In mid and near drops, the head and tail cells are lit by how much of the drop is inside them, so drops glide rather than step.
  - The column within a cell is one of three (`▏ │ ▕`), so the slant is smooth too.
  - Each drop has its own brightness (0.7 to 1.2×), which breaks up the regular look.
- **Intensity.** It follows live tokens per minute on a log scale: about 1M/min is a drizzle and about 5.6M/min pours. It eases toward its target with τ = 2 s, and new drops spawn smoothly, never in a burst.
- **Splashes.** They appear only on the floor line: `.` then `· ·` then `. .`, 60 ms each. Near drops always splash; mid drops splash half the time. They are drawn in the rain token at 55% or less.
- **Rain stays off the content.** It falls only on cells the content left on bg0, with a one-cell halo around words. Behind the bars it is softer, and behind the number, the models list and the live list only far rain falls. Under the floor it is dry. Other tabs get the same sky and 70% of the drops.

**Two functional motions**, both 180 ms ease-out (cubic):
1. When the all-time number changes, the digits that changed draw in flat fg0 (unshaded) and ease back to the normal shading.
2. When tokens land, today's bar grows from its old height to its new one. A filter, range or view change simply redraws.

`?bump=3000` adds 24M tokens at 3 s, so both can be seen. Nothing else animates: no spinners, pulses, blinks or count-ups.

**Reduced motion.** With `prefers-reduced-motion`, you get one complete still frame. It has the rain at its current strength, a dozen splashes caught on the floor and no motion at all. A key press or filter change redraws the still frame. The key bar says `reduced motion`.

## Building it in Textual

- **Tokens.** Two `dict`s (or Textual `Theme`s with custom variables) with exactly these names. `p` swaps the dict and forces a full redraw. Never write a literal colour in a widget.
- **Static layers.** Render the content into a cell buffer only when data changes, then emit Rich `Strip`s:
  - the hero (its block font drawn in half blocks, with the shading and shadow)
  - the ring (signed-distance coverage per half-block pixel, cached by shares, focus and palette)
  - the bars (`▁`…`█` eighth blocks in night, whole texture cells in sodium)
  - the lists and rules
- **One rain layer at 24 fps.**
  - It composites over the buffer and writes only cells whose background is bg0. It respects a rain mask per cell: 1 open, 0.45 far rain only, 0 none. The floor row is a mask that kills drops and spawns the splash.
  - At 4.4M tokens/min, about 1,000 particles are live.
  - Stepping and plotting take a few ms in Python. The real cost is output: only rain cells change, an estimated 600 to 1,200 per frame, and Textual's diff sends only those.
  - Over slow links, drop to 12 fps or halve the far layer. `TEXTUAL_ANIMATIONS=none` should give the still frame.
- **The two functional motions** are Textual `animate()` calls (`duration=0.18`, `easing="out_cubic"`) on a digit-highlight value and on today's bar height.
- **Glyphs.**
  - **Sodium's textures work in any terminal.** `scripts/glyphcheck.py` defines `BASIC = {"bar": "█", "track": "░", "spark": " ░░▒▒▓▓█"}`, described as "only characters every Windows console font has", so █ ▓ ▒ ░ are all in the safe set. ▌ is not in BASIC, though it is in CP437 (0xDD), which the classic console fonts cover. I did not test it on a real Windows console. If it fails there, give codex another pattern.
  - Some terminals draw block elements themselves and may render ░ ▒ ▓ as flat tints rather than dot patterns. The textures still differ in density, so they stay apart, but less crisply. ▌ stays a half block either way. This mockup draws the shades as dot patterns, as most fonts do.
  - The rain uses `╵ ╷ │ ▏ ▕` and the splashes use `. ·`. On a BASIC-only console, fall back to `│` and `'` for the rain.
- **Colour depth.**
  - The sky gradient and the rain fade need truecolor. On 256-colour terminals, quantise the sky to about 6 steps and the rain to 3 brightness steps.
  - The night harness hues survive xterm-256 quantisation only roughly. Re-run the validator on the quantised values if 256-colour support matters.
  - In sodium, identity is in the characters, so it survives any colour depth, and even monochrome.

## URL parameters
- `?palette=night|sodium`, plus all of r4's: `tab`, `harness`, `range`, `view`, `device`, `help=1`, `sel=N`, `detail=1`, `rain=pour|drizzle|0..1`, `keys=k@ms,...`.
- New: `?bump=ms` lands 24M Claude/Opus tokens at that time, for reviewing the two functional motions.

## Known issues
- **Rain is a 17th token.** The table has one more entry than the brief's count. The reason is under "Colour" above.
- **Night's hues are not perfectly matched.** L 0.59 to 0.68, C 0.12 to 0.15. That is the trade for every pair passing CVD (see the validator section).
- **Sodium's warn is close to Claude.** Warn (`#F27636`, orange) is 8.1 ΔE from Claude's amber. Warn only appears on quota bars, which have their own % labels, and Claude only on harness data, so the two never share a context. Still, in the side column they are near each other.
- **Sodium's stacks are rounded to whole cells.** A texture needs a whole cell, so its stacks lose night's eighth-of-a-cell precision. A small share shows as one cell, or none.
- **The legend moved** under the number. This is the one layout change (see Layout).
- **The demo sync flips to `syncing`** at 5.5 s, so a 7 s shot says `syncing` where a 400 ms shot says `in sync`. That is data, not animation.
- **Projects keeps the treemap** as neutral bg2 tiles with ▲/▼ trend text. Its split rows use textures in sodium like everywhere else.
- **Screenshots.** They were taken with headless Chrome from `http://127.0.0.1:8642/r5-rain/`. There were no console errors across 16 URL and key combinations.
