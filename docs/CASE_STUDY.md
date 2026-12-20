# Case study: Growth Lens

_One page to walk through in an interview. All data is synthetic; the company, brands and retailers are invented. Labels: [Confirmed] = measured in the demo data or tested, [Assumption] = a choice I made, [Unknown] = not checked._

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

- [Confirmed] **We're losing share in a flat category.** Our sales fell 5.8% while the category moved −0.7%. Dollar share fell 2.0 points to 36.7%. Two weeks with no prior-year match were left out of the comparison.
- [Confirmed] **Private label is taking it.** Pantry Select gained 2.8 points to 16.2% and is the only competitor gaining. In the panel, 47% of Maple Hearth's lost volume went to private label and 24% to Sunfield. Private label household penetration rose from 9% to 12%.
- [Confirmed] **The price increase cost volume but still paid in margin.** Maple Hearth white loaf's regular-price elasticity is −1.26 (95% CI −1.62 to −0.89): each 1% on the shelf price loses about 1.3% of units. In regular weeks, the 26 weeks after the March increase sold 13% fewer units than the 26 weeks before, but our margin rose about 4% under the stated cost assumptions. Our shelf price now sits at index 140 against private label. The first version of this case study said to hold price; the stakeholder review asked for the margin check, and it doesn't back that advice.
- [Confirmed] **Premium is the bright spot.** Hearthstone sourdough grew 11% and ancient grains 12%, while white loaf fell 10% and was the biggest single drag (about −2.3 of the −5.8 points).
- [Confirmed] **Promotions move volume, but they only pay back if the retailer funds most of the discount.** Across all our items and markets, 640 events in the latest 52 weeks, the median lift is +141% with a −12% dip over the next two weeks. The median event needed +296% to pay back with us funding half the discount. At the lift it got, it breaks even only if we fund about 24%. The first version of this tool reported "no promo ever pays back"; the metrics review showed that came from the settings, so it now reports break-even values instead.
- [Confirmed] **Closing the top 25 distribution gaps is worth about $57K of year-1 net margin to us** ($404K a year in retail sales, after a 30% retailer margin, our 38% gross margin and a $2,000 listing fee per item and market; 20 of the 25 are positive). The biggest is English Muffins at ValuMax (26% ACV against a 93% target): about $52K of retail sales, $12K of net margin in year 1.
- [Confirmed] **Trade spend is the bigger lever.** The 640 promotions in the latest 52 weeks cost $670K and bought $474K of extra margin. Funded at each event's break-even share, they would have cost about $183K less.
- [Confirmed] **The data had problems, and the tool caught all of them**: missing weeks, a week of POS sent twice, UPCs without check digits, an unknown SKU code, cases keyed as units, a fat-finger quantity, and five weeks when Lakeshore Quebec's POS dropped six stores (POS 43% below its normal ratio to shipments). Without that last flag, Lakeshore Quebec would have looked like it was collapsing.

**So what** [Assumption]: keep the white-loaf increase (it paid in margin) but watch the 40% gap to private label, negotiate promo funding toward a quarter of the discount or move the money into Hearthstone listings, and push for the top distribution gaps, which pay back in year 1 even after listing fees, before adding promo weeks.

## How it was reviewed

[Confirmed] Three AI council runs reviewed the scope, the metrics and the finished tool (transcripts in `council/`). The metrics review caught the forced promo result above, a year-over-year comparison that counted missing weeks, and a banner-level promo flag. The stakeholder review caught promo figures quoted at three different scopes, a way to read files through the plain-English SQL, and the missing margin check on the price increase. All are fixed and tested.

## Limits

- [Assumption] The data is synthetic and cleaner than real data: one calendar, one product master, known truth. Real files have restatements, projection changes and banner remaps.
- [Assumption] Promo ROI depends on the margin (38% after a 30% retailer margin), the funding share (50%) and a $250 fee per event per market. METRICS.md shows how the answer moves when those change. The baseline has no seasonality, and cannibalization of our other items isn't netted out.
- [Assumption] The elasticity rests on a single price step per item, so anything else that changed in March could bias it. The confidence interval is shown for that reason.
- [Assumption] "Who took our share" comes from the panel's switching data, which in this demo was generated separately from the sales data.
- [Assumption] The opportunity $ assumes new stores sell at the item's typical rate from day one; it counts a flat listing fee but not slotting allowances or the shelf space it takes from our other items.
- [Unknown] The job posting page could not be fetched; the requirements come from its summary.
