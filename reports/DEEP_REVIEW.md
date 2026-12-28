# Review of the DFW plan, December 2026

What was read: the ridership, growth and staging code, all 81 lines of the 2 million plan, and the story, map, diagram and generated-networks
pages (desktop and phone). All 170 tests ran (166 passed, 4 skipped) and no page threw a script error. The figures below are the plan as it was then.

**In short:** the main rail lines hold up. A fifth of the money buys almost no riders, the feeder buses that make the plan work
are badly undercosted, and nearly half of the 2100 riders come from policies rather than track.

## What was done about it (v2.17)

| | Before | After |
|---|---|---|
| Lines in the plan | 81 | 59 |
| Built by 2100 | $135.0B | **$111.2B** |
| Daily trips, 2100 | 1.90M | **1.94M** |
| Without the plan's policies | 1.05M | 1.06M |
| Running cost, 2100 | $4.9B a year | **$6.1B a year** (every local bus counted) |
| Fullest line, 2100 | 146% | 96% |

1. **Weak lines:** all 21 are out. The six outer rail lines were tested again with four more counties and stayed out (last section).
2. **Bus costs:** local buses are now charged by the hours they run, checked against the hours run in 2025 (3.7M in the model, 3.6M counted).
3. **Policies:** the story says what the lines carry without them (1.06M, so 45% of riders depend on them).
4. **Order:** FW Orange and FW Pink are one line, opening in 2046. Cooper Street and Pioneer Parkway open in 2038 (were 2077), Collins-Center in 2052.
   They were late because they met only the SH-360 Line. A new UT Arlington stop on the I-30 Line, and Collins Street buses that pull into Downtown
   Arlington, connect them. Stemmons-Brookhollow opens in 2029 (was 2055); Northwest Highway only moves to 2053. The Hurst-Euless-Bedford
   line still waits until 2072, because it meets no other line before the SH-360 Line.
5. **Crowding:** longer trains on DNT East and the Orange Line, longer buses on Stemmons-Brookhollow, and more frequent service on DNT East, Beltline, Ross
   Avenue and Dallas Parkway from 2060. The map marks lines over 85% full.
6. **Shared track waits:** not changed; still in `KNOWN_ISSUES.md`.

Of the pages: the map opens on 2050 and leads with trips, controls are larger, a planned trip goes in the address bar, the high-speed line sentence is
corrected, and the diagram is redrawn. Checking the story again turned up one more error, also fixed: it said Dallas to Fort Worth has no
trip today, though the TRE runs it.

## What to fix, most important first

### 1. Twenty-one lines add almost no riders

The 2100 network was re-run without them.

| Cut | Lines | Saves | Daily trips, 2100 |
|---|---|---|---|
| Nothing | | | 1,899,808 |
| Outer regional rail: Ennis, Bowie, Gainesville, Greenville, Weatherford, Sherman | 6 | $16.3B | 1,896,362 |
| The 15 weakest suburban BRT lines | 15 | $7.4B | 1,902,466 |
| Both | 21 | **$23.7B** of $135B | 1,897,827 (**-0.1%**) |

- The BRT cut slightly *raises* ridership. Four of those lines cost the network riders even one at a time: Illinois-Lake June, Kiest-Ledbetter, Riverside-Forest Hill and West Frisco.
- You chose the outer rail lines knowingly, for a complete-looking network. The point is the price: about $16B.
- **Caveat:** the model has nine counties. Cooke, Grayson, Montague and Hunt are not among them, so Gainesville, Sherman, Bowie and
  Greenville are undercounted. Weatherford and Ennis are inside it and still score 0.6 and 0.25 trips per $1M (the middle line scores 4.6).

### 2. The feeder buses cost far more than the plan says

From 2030 every denser area gets a bus every 15 minutes, twice today's assumed service. The plan charges $6 per boarding, whatever the service costs to run.

| 2030 | Bus-hours a year | Cost a year |
|---|---|---|
| Charged in the plan | | $0.21B |
| What the service needs, routes 1 to 1.6 km apart | 7.6M to 12.1M | **$1.4B to $2.2B** |
| All DART and Trinity Metro buses, 2025 (counted) | 3.6M | about $0.65B |

The same sum for today's 30-minute service gives 3.3M to 5.4M hours, against the 3.6M actually run, so the method is about right. Net of today's
buses, the gap is roughly **$0.5B to $1.3B a year** in 2030 and grows after that. The plan's whole operating cost that year is $0.78B.

### 3. Much of the ridership is policy, not lines

| 2100, 2 million plan | Daily trips |
|---|---|
| As published | 1.90M |
| Without parking prices | 1.60M |
| Without station-area development beyond the budget plan's | 1.59M |
| Without the access package (15-minute buses, bikes, drop-off, longer walks) | 1.52M |
| Without any of the three | **1.05M** |
| All policies, slow growth | 1.18M |

- The story compares policies on today's track (311k) with the full plan, and credits the network with 6.1 times the riders. It should also
  show the plan without its policies: 1.05M.
- **The early jump is the least believable part.** Trips go from 77k to 204k by 2030, with $3.8B built. About 53k of that is
  the access package. The other 64k (over the current track) comes from the first BRT lines and more frequent service, all within five years.
- Bikes, scooters and drop-off bring 12% of 2100 riders.

### 4. Money goes to weaker lines first

- **Early but weak:** FW Orange opens in 2035 at $4.3B and is 3% full in 2100. FW Pink later covers 84% of its route; without Orange the
  network loses 39 trips. Dropping it saves only about $0.5B, because the other lines still need its track. Ross Avenue BRT (2030) scores 1.6. Weatherford and Greenville rail open in 2054 at about 0.6.
- **Late but strong:** Cooper Street (2077, 9.3), Pioneer Parkway (2077) and Collins-Center (2075), all serving Arlington. Stemmons-Brookhollow and
  Northwest Highway wait until 2055.
- **Fix:** merge Orange and Pink into one service, and swap Arlington's BRT with the weak 2054-55 group.

### 5. Six lines are full or over by 2100

DNT East 146%, Stemmons-Brookhollow BRT 112%, Orange 111%, Beltline 109%, Dallas Parkway BRT 102%, Ross Avenue BRT 100%. The model still gives
them all their riders, so those trips are not deliverable as drawn. DNT East needs longer trains or relief from DNT West. Part of the $23.7B could pay for it.

### 6. Transfers and frequency

Known and listed in `reports/KNOWN_ISSUES.md`: riders on shared track wait for one line instead of the next train (about 2% too few riders). Still worth fixing.

## The pages

1. **The map opens on 2025,** showing today's network with everything else faint. Open on 2050, as the Texas maps do.
2. **The first number a visitor sees is hard to use:** "106k boardings a day, about 1.4 per trip (each change of vehicle counts, feeder buses too)…"
   Lead with trips; move boardings into details.
3. **Crowding is not shown.** Lines over 100% full look the same as empty ones. Colour or a warning would show both items 4 and 5.
4. **185 controls on the map are under 24 pixels,** hard to tap on a phone.
5. **Your own trip isn't put in the address bar.** The map can open a trip from a link (the story's cards do), but offers no link for one you plan.
6. **"No high-speed link is planned between the two downtowns"** contradicts the Texas plan, which opens one in 2067.
7. **The diagram** is good. Fort Worth's centre is crowded, and the Gainesville Line crosses others near DFW Airport; both ease if the outer lines go.

## What holds up

- Today's network is calibrated to 80,000 rail and streetcar boardings a weekday. The National Transit Database counts about 67,000 on an average day including weekends, which fits.
- The published ranges reproduce exactly: 1.65M with county growth, 1.18M with slow growth.
- Operating cost, uncertainty and the plan's speculative status are stated on the page.

## After the review: four more counties

Cooke, Grayson, Montague and Hunt were added to the model (207 block groups, 297,000 people, 137,000 more commutes) and the six outer
rail lines measured again in the old 81-line plan. Daily trips per $1M in 2100 (the middle line scores 4.6):

| Line | Nine counties | Thirteen counties |
|---|---|---|
| Sherman | 0.97 | 0.99 |
| Greenville | 0.54 | 0.69 |
| Weatherford | 0.61 | 0.61 |
| Gainesville | 0.34 | 0.38 |
| Bowie | 0.34 | 0.35 (0.38 with Wise County, below) |
| Ennis | 0.25 | 0.25 |

They stay out. The review missed a fifth county: the Bowie line's other outer stop, Decatur, is in Wise County, which the model still
leaves out. Adding Wise as a test made no real difference. All six were tested with the same growth rate as the rest of the
region, which is generous: on their own 2010-2020 trends these counties would grow far less.

## Not checked

Street-level alignments, whether stations are buildable, outside figures quoted in the story, and map backgrounds (blocked here).
