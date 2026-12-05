# a70-spark · mntr · 70% decluttered – v2 fixes

Before/after: A had ~7 panels / 6 charts / ~85 numbers. Now 3 groups / 2 charts / ~12 numbers (~85% cut).

## Fixes from review
1. **Gap fill**: chartH = footerY - chartY, right column liveH = rightBottom - liveY, so panels extend to footer (ROWS-1). Removed empty rows under bars (plotH = innerBottom-innerTop).
2. **Chart axes**: max label at top of y-axis (innerTop), 0 at bottom, x labels are dates `MM/DD` + `today`, spaced every ~n/6.
3. **Mix bar**: removed entirely (cryptic "cl op…"); donut already shows split.
4. **Donut legend**: shows all harness items present (up to 6) including gemini; meta now says "30d by harness/model" and center line shows "· 30d".
5. **LIVE titles**: trunc width increased to rightW-8 (34 chars) + model line 32 chars, so full titles fit.
6. **Other tabs full-screen**: Sessions/Accounts/Devices/Models/Projects each now:
   - huge block-digit headline (same style as Dashboard)
   - full-width bars (COLS-50) with % labels
   - 3-column cards for Accounts, boxed list for Devices
   - ASCII robot/cloud carried onto every tab
   - critter walks on each tab too
7. **Cloud**: redrawn symmetric: ` .--. / .-(    )-. / (  ~~~~~~  ) / (_______)` instead of lopsided.

## ASCII art (final)
- laptop ` .----------------. | | mntr |`, desktop ` .----------.`, cloud symmetric above, robot `( o o )`
- no box-drawing for art, only `/ \ | _ ( ) ' ~ -`

## Moving
- (o_~) critter on activity baseline flips direction, 0.4 cells/frame, plus ▲ on quota bar and (o_~) footer crawl
- 10 fps, static with prefers-reduced-motion

## Screens
- dashboard: shot-a70-final-v2.png vs shot-a70-final-v2-b.png shows movement
- tabs: shot-a70-sessions-v2.png etc
- harness filter: shot-a70-claude-v2.png
