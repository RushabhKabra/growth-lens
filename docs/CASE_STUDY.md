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

## What the tool found (latest 52 weeks to 2026-12-12)

- [Confirmed] **We're losing share in a flat category.** Our sales fell 5.5% while the category moved −0.4%. Dollar share fell 2.0 points to 36.7%.
- [Confirmed] **Private label is taking it.** Pantry Select gained 2.8 points to 16.2% and is the only competitor gaining. In the panel, 47% of Maple Hearth's lost volume went to private label and 24% to Sunfield. Private label household penetration rose from 9% to 12%.
- [Confirmed] **The price increase cost volume.** Maple Hearth white loaf's regular-price elasticity is −1.31 (95% CI −1.69 to −0.92). After the 7% increase in March our shelf price sits at index 140 against private label. Units fell 11% against a 5.5% drop in dollars.
- [Confirmed] **Premium is the bright spot.** Hearthstone sourdough grew 11% and ancient grains 12%, while white loaf fell 10% and was the biggest single drag (−2.2 of the −5.5 points).
- [Confirmed] **Promotions move volume but lose money.** Average lift is about +150% with a −19% dip the week after. Under the stated margin assumptions, none of the 254 events in the last year paid back.
- [Confirmed] **There is $404K a year of distribution upside** across the top 25 gaps. The biggest is English Muffins at ValuMax (26% ACV against a 93% target, about $52K a year), then Multigrain at Lakeshore.
- [Confirmed] **The data had problems, and the tool caught all of them**: missing weeks, a week of POS sent twice, UPCs without check digits, an unknown SKU code, cases keyed as units, a fat-finger quantity, and five weeks when Lakeshore Quebec's POS dropped six stores (POS 43% below its normal ratio to shipments). Without that last flag, Lakeshore Quebec would have looked like it was collapsing.

**So what** [Assumption]: hold price on white loaf rather than following competitors up, move promo money from deep white-bread discounts into Hearthstone listings, and push for the top distribution gaps before negotiating more promo weeks.

## Limits

- [Assumption] The data is synthetic and cleaner than real data: one calendar, one product master, known truth. Real files have restatements, projection changes and banner remaps.
- [Assumption] Promo ROI depends on the margin assumption (38% gross margin after a 30% retailer margin) and assumes we fund the whole discount. A trade-funded or shared-funding deal would change the answer.
- [Assumption] The elasticity rests on a single price step per item, so anything else that changed in March could bias it. The confidence interval is shown for that reason.
- [Assumption] "Who took our share" from sales alone is a proportional split; the panel switching matrix is the stronger evidence.
- [Assumption] The opportunity $ assumes new stores sell at the item's typical rate and ignores listing fees and shelf space.
- [Unknown] The job posting page could not be fetched; the requirements come from its summary.
