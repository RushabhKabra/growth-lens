# Case study: Growth Lens

_One page to walk a stakeholder through. All data is synthetic; the company, brands and retailers are invented. Labels: [Confirmed] = measured in the demo data or tested, [Assumption] = a choice I made, [Unknown] = not checked._

## Problem

A growth intelligence analyst at a Canadian bakery CPG company pulls four kinds of data every week: syndicated market data (NielsenIQ-style), a household panel (Numerator-style), retailer POS and our own shipments. Each one has its own layout, calendar and product codes. [Assumption] Most of the week goes into making them agree and rebuilding the same charts, which leaves little time to answer the questions sales leaders actually ask:

1. Are we growing, and against what?
2. Who is taking our share?
3. Did the price increase hurt?
4. Which promotions pay?
5. Where should the next listing go?

The setting is real, according to Canadian reporting from 2026: packaged bread sales are falling, shoppers are trading down, and private label is gaining. [Assumption] I built that into the demo data so the tool has a believable story to find.

## Approach

1. **One model, four sources.** A data hub maps any vendor file onto product × geography × retailer × week and saves the mapping. DuckDB holds the model, and the cleaning SQL sits in `/sql` where it can be read.
2. **Trust before analysis.** Every load runs rule checks and a weekly three-way reconciliation (POS vs syndicated vs shipments). Fixes are flagged, never silent, and each run writes a methods note.
3. **Standard CPG metrics, tested.** Share, %ACV, velocity, baseline, lift, promo ROI and log-log elasticity are each unit-tested against a hand-calculated example.
4. **Automate the Monday report.** One click or a schedule produces a PDF and an Excel file. Every number comes from code, and an Assumptions & limitations section is always included.

## What the tool found (latest 52 weeks to 2026-12-12, like-for-like)

- [Confirmed] **We're losing share in a flat category.** Our sales fell 5.5% while the category moved −0.5%. Dollar share fell 1.9 points to 35.7%. Two weeks with no prior-year match were left out of the comparison.
- [Confirmed] **Private label is taking it.** Pantry Select gained 2.8 points to 16.5% and is the only competitor gaining. In the panel, 47% of Maple Hearth's lost volume went to private label and 24% to Sunfield. Private label household penetration rose from 9% to 12%.
- [Confirmed] **The price increase cost volume but still paid in margin.** Maple Hearth white loaf's regular-price elasticity is −1.18 (95% CI −1.58 to −0.77): each 1% on the shelf price loses about 1.2% of units. In regular weeks, the 26 weeks after the March increase sold 12% fewer units than the 26 weeks before, but our margin rose about 5% under the stated cost assumptions. Our shelf price now sits at index about 140 against private label. The first version of this case study said to hold price; the stakeholder review asked for the margin check, and it doesn't back that advice.
- [Confirmed] **Premium is the bright spot.** Hearthstone sourdough grew 11% and ancient grains 12%, while white loaf fell 10% and was the biggest single drag (−2.3 of the −5.5 points).
- [Confirmed] **Promotions move volume, but much of it is ours already.** Across 640 events in the latest 52 weeks the median lift is +140%. About 20% of the extra units come out of our own other buns, loaves or breakfast items, and competitors' items in the same aisle lose about 7% each, so the median lift net of our own items is +118%.
- [Confirmed] **No promotion paid back, for us or for the retailer.** At 50% funding none of the 640 events paid back for us: $657K of trade spend bought $365K of extra margin (net −$292K, rough 95% range −$299K to −$286K). The retailer lost $146K of category margin after its share of the discount. Taken together, all 640 events lost value for both sides, about $439K. Even at the top of each event's lift range only 11 would have paid back for us. Funding is a transfer between us, so negotiating it can't fix that; only the depth, length, timing and choice of item can.
- [Confirmed] **There is a better plan.** For 2027 the planner finds 30 three-week events, mostly on Hearthstone sourdough and ancient grains, where both sides come out ahead (about $2K each in total). Their lift isn't eaten by our own items, and their price can carry the discount. Hamburger buns just clear the $250 fee for one event; other mainstream lines would need it below about $144 (hot dog buns) or $107 (English muffins, whole wheat), multigrain below $26, and white loaf doesn't work at any fee.
- [Confirmed] **Closing the top 25 distribution gaps is worth about $50K of year-1 net margin to us** ($377K a year in retail sales, after a 30% retailer margin, our 38% gross margin and a $2,000 listing fee per item and market; 20 of the 25 are positive). The biggest is English Muffins at ValuMax (26% ACV against a 93% target): about $44K of retail sales, $10K of net margin in year 1.
- [Confirmed] **The data had problems, and the tool caught all of them**: missing weeks, a week of POS sent twice, UPCs without check digits, an unknown SKU code, cases keyed as units, a fat-finger quantity, and five weeks when Lakeshore Quebec's POS dropped six stores (POS 43% below its normal ratio to shipments). Without that last flag, Lakeshore Quebec would have looked like it was collapsing.

**So what** [Assumption]: keep the white-loaf increase (it paid in margin) but watch the 40% gap to private label; stop the deep mainstream promotions, which cost both us and the retailer; run the planner's few premium events; and put the money into the top distribution gaps, which pay back in year 1 even after listing fees.

## How it was reviewed

[Confirmed] Three AI council runs reviewed the scope, the metrics and the finished tool (transcripts in `council/`). The metrics review caught the forced promo result above, a year-over-year comparison that counted missing weeks, and a banner-level promo flag. The stakeholder review caught promo figures quoted at three different scopes, a way to read files through the plain-English SQL, and the missing margin check on the price increase. All are fixed and tested.

## Limits

- [Assumption] The data is synthetic and cleaner than real data: one calendar, one product master, known truth. Real files have restatements, projection changes and banner remaps.
- [Assumption] Promo ROI depends on the margin (38% after a 30% retailer margin), the funding share (50%) and a $250 fee per event per market. METRICS.md shows how the answer moves when those change. The baseline has no seasonality, and cannibalization of our other items isn't netted out.
- [Assumption] The elasticity rests on a single price step per item, so anything else that changed in March could bias it. The confidence interval is shown for that reason.
- [Assumption] "Who took our share" comes from the panel's switching data, which in this demo was generated separately from the sales data.
- [Assumption] The opportunity $ assumes new stores sell at the item's typical rate from day one; it counts a flat listing fee but not slotting allowances or the shelf space it takes from our other items.
- [Unknown] The job posting page could not be fetched; the requirements come from its summary.
