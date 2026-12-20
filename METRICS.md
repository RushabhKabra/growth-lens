# Metrics

Every metric is a function in `growthlens/metrics.py` or a query in `sql/analytics/`, and each one has a unit test against the worked example below (`tests/`). All data is synthetic.

What the labels mean here:
- **[Tested]** = the arithmetic matches a hand calculation in a unit test. That proves the code does what the formula says, not that the method is right for every business question.
- **[Sanity check]** = the method recovers a value the data generator put in. Useful, but the generator was written to fit the model, so it is not proof.
- **[Assumption]** = a definition or setting we chose; a stakeholder could reasonably choose differently.

Council 2 (council/02-metrics-review.md) reviewed this file and the code. The changes it led to are marked **(C2)**; changes from the stakeholder review (Council 3) are marked **(C3)**.

## Terms in plain words

- **Dollar share**: our sales $ as a percentage of the whole category's sales $. All share numbers in this app are dollar share (C2).
- **Share points (pts)**: the difference between two shares in percentage points. 25.0% vs 27.0% is −2.0 pts. (C2: earlier wording mixed fractions and points.)
- **%ACV** ("all commodity volume"): how widely an item is stocked, weighted by store size. Each store's ACV is its total annual sales across all products. If the stores carrying our item do 56% of all the sales in the market, the item has 56% ACV. 100% means every store carries it.
- **Velocity**: how fast an item sells where it is stocked: $ per week per point of %ACV. It separates "sells well" from "is widely stocked".
- **Price index**: our regular price ÷ the competitor's × 100. 140 means we are 40% more expensive.
- **Elasticity**: the % change in units for a 1% change in price. −1.3 means a 1% price rise costs about 1.3% of units.
- **L52 / P52**: the latest 52 weeks and the 52 weeks before them.

## Definitions

| Metric | Formula | Worked example | Check |
|---|---|---|---|
| Dollar share | item $ / category $ | $250 / $1,000 = **25.0%** | [Tested] `test_share` |
| Share change | share now − share before, in points | 25.0% vs 27.0% = **−2.0 pts** | [Tested] `test_share` |
| YoY % | current / prior − 1 | 105 / 100 − 1 = **+5.0%** | [Tested] |
| Contribution to change | item $ change / total prior $ | −$30 / $1,000 = **−3.0%** (contributions add up to the total YoY %) | [Tested] |
| %ACV | Σ ACV of stores selling / Σ ACV of all stores × 100 | Stores A–D have ACV $10M, $6M, $4M, $5M; sold in A and C: 14 / 25 = **56%** | [Tested] `test_acv` |
| Velocity | $ / %ACV / weeks | $5,600 in 1 week at 56% ACV = **$100**; $22,400 over 4 weeks = **$100** | [Tested] |
| Baseline | median of the last 8 clean weeks. Clean = has data, not on promo, not in the **2 weeks after** a promo, and **no competitor promo** in the same segment and market that week (C2) | Units 100, 104, 96, 100, **250 (promo)**, 80, 102, 98, 100 with a 4-week window: baseline in the promo week = median(100, 104, 96, 100) = **100** | [Tested] `test_baseline_*` |
| Seasonal baseline (default since 0.8) | divide each clean week by its season × holiday × weather index, take the median, multiply by the promo week's index | Flat 100 a week, index 1.3 in a long-weekend week: baseline **130**, not 100 | [Tested] `test_baseline_divides_out_the_index`, `test_seasonal_baseline_measures_summer_bun_lift_closer_to_truth` |
| Season × holiday × weather index | exp(yearly season (3 Fourier pairs) + holiday-week effect + weather effect × °C vs normal in warm weeks), fitted per segment on every brand's clean weeks with a level and trend per item and market removed, log regular price, log %ACV and competitor promos as controls; errors clustered by week | Buns: Canada Day week **+26%**, +2.6% per °C above normal (planted: about +25% and +2.5%) | [Tested] `test_seasonal_model_recovers_what_the_generator_planted`; `growthlens/seasonal.py` |
| Incremental | actual − baseline, in promo weeks | 250 − 100 = **150 units** | [Tested] |
| Lift % | incremental / baseline | 150 / 100 = **+150%** | [Tested] |
| Post-promo dip | actual / baseline − 1 over the **2 calendar weeks** after a promo (C2: was 1 week, and was found by row position) | 70 + 80 units against a baseline of 100 + 100 = **−25%** | [Tested] `test_baseline_skips_competitor_promo_and_multiweek_dip` |
| Promo spend | funded share × discount per unit × all promo units + fixed fee (C2: funded share added) | 25% × $0.50 × 250 + $50 = **$81.25** | [Tested] |
| Promo ROI | (incremental units × unit margin − dip units × unit margin − spend) / spend | 150 incremental, 20 dip, $0.90 margin: (135 − 18 − 81.25) / 81.25 = **+44%** at 25% funding; **−33%** at 100% funding | [Tested] `test_promo_roi_funding_flips_the_answer` |
| Break-even lift (C2) | (f·d·B + fee + m·dip) / (B·(m − f·d)), where B = baseline units, d = discount per unit, m = unit margin, f = funded share | At 100% funding: (50 + 50 + 18) / (100 × 0.40) = **295%** | [Tested] `test_breakeven_lift_gives_zero_roi` |
| Break-even funding share (C2) | (incremental margin − fee) / (discount per unit × promo units), between 0 and 1 | (117 − 50) / (0.50 × 250) = **53.6%** | [Tested] |
| Price elasticity | b in log(units) = a + b·log(regular price) + c·log(price / regular price) + promo dummy + seasonality + trend + series effects. 95% CI from **Newey-West (HAC) errors**, 4 lags, within each series (C2: was HC1) | Simulated data with true b = −1.5 recovers −1.5 ± 0.05 | [Tested] `test_elasticity_recovers_known_value`; on the demo data, −1.26 (CI −1.62 to −0.89) vs a generator value of −1.4 is a [Sanity check] |
| Price change in margin $ (C3) | average weekly margin in regular weeks, 26 after vs 26 before the change; margin per unit = shelf × (1 − retailer margin) − unit cost, unit cost held at its pre-change level | White loaf: price +7.6%, units −13.0%, margin **+3.7%** | `analytics.price_margin`; [Assumption] no trend or season adjustment |
| Price index | our regular price / competitor regular price × 100 | $3.77 / $2.69 × 100 = **140** | SQL `price_gaps.sql` |
| Opportunity upside (retail sales a year) | max(0, target %ACV − %ACV) × min(local velocity, item's median velocity) × 52 × (0.75 if price index > 110) | (93 − 26) × $14.8 × 52 ≈ **$52K** a year | `analytics.opportunities` |
| Year-1 net margin of a listing (C3) | upside × (1 − retailer margin) × our gross margin − listing fee per item and market. The list is ranked by this | $51.6K × 0.70 × 0.38 − $2,000 ≈ **$11.7K** | [Tested] `test_opportunity_net_margin`; [Assumption] the $2,000 fee, no slotting or shelf-space cost, full-year sales in year 1 |
| Lift range (C3) | s = std of log(actual / baseline) in clean weeks of that series; lift × e^(±1.96·s/√weeks) | lift 250 / 100 with s = 0.10 over 1 week: **+104% to +205%**; over 4 weeks the range halves | [Tested] `test_lift_interval`; [Assumption] treats weekly noise as independent, ignores baseline error |
| Trade-spend saving at break-even (C3) | Σ max(0, f − f*) × discount per unit × promo units, where f* = the event's break-even funding share | f = 50%, f* = 25%, $0.50 × 1,000 units: **$125** | `analytics.add_roi`; [Assumption] the retailer would run the same event at the lower funding |

## Promo ROI depends on the assumptions, so we show the break-even values (C2)

Council 2's main finding: with the old settings (we fund 100% of the shelf discount, a $1,500 fee per event per market), break-even needed a lift of about +1,500%, so no event could ever pay back. The result came from the settings, not the data.

Now each event shows the **lift it needed to break even** and the **largest share of the discount we could fund** at the lift it actually got. Those two numbers are what a trade-spend conversation needs.

All of our 640 promo events in the latest 52 weeks, demo data (median lift +141% in every row):

| Share of discount we fund | Fee per event per market | Events that pay back | Median break-even lift |
|---|---|---|---|
| 25% | $250 | 304 of 640 | 146% |
| 25% | $1,000 | 30 | 366% |
| **50% (default)** | **$250 (default)** | **4** | **296%** |
| 50% | $1,000 | 0 | 665% |
| 75% | $250 | 0 | 765% |
| 100% | $250 | 0 | 1,082% |

[Confirmed on the demo data] The median event breaks even if we fund about **25%** of the discount. The finding to present: "at today's depths, promos pay back only if the retailer funds about three-quarters of the discount."

[Assumption] Defaults: 38% gross margin on our net price, 30% retailer margin, 50% of the discount funded by us, a $250 fee per event per market (about $1,000 per event across a banner's regions). The fee dropped from $1,500 when events moved to market level (C2 fix 2): $1,500 per market would have quadrupled the cost of every banner-wide event. All of these live in `growthlens/config.py`.

## Like-for-like L52 vs P52 (C2)

Share, YoY and contribution use `v_sales_lfl` (`sql/30_views.sql`): a market-week counts only if the same market has data 364 days away in the other period. Two syndicated weeks are missing for Cedar Market - Atlantic in the prior year, so their latest-year counterparts (W/E 2026-08-08 and 08-15) are left out too, and the app says so. [Tested] `test_like_for_like_drops_counterparts_of_missing_weeks`

## Who took our share (C2)

The app used to split our share loss across the gaining brands in proportion to their gains. That adds up by construction, so it proves nothing. It now shows where our lost volume went according to the household panel's switching data. [Assumption] The panel is Total Canada only, and in this demo it was generated separately from the sales cube.

## Promotions are measured per market (C2)

Events used to be measured on a banner total, so a promo in one region flagged the whole banner as on promo. They are now measured per market (banner × region) on a full weekly calendar. A missing week stays missing: it is never treated as "the week after". [Tested]

## Known limits (explained, not fixed)

- [Confirmed] **Seasonality is in the baseline now.** Against the generator's true lift, on single-week promos with no competitor promo, the typical error fell from 14.0 to 11.3 points overall and from 39.7 to 12.2 points on summer bun promos, where the plain baseline overstated lift by 24 points. On real US Walmart food (M5), the same method neither helps nor hurts much: item-level noise swamps a few per cent of holiday effect (docs/M5_CALIBRATION.md).
- [Assumption] **Holiday effects repeat.** Future years in the planning calendar assume each holiday moves sales as it did in our 2 years of history. Holidays our history barely covers fall back to the M5 prior.
- [Assumption] **Weather stands in by city.** One city per region (Calgary and Vancouver for the West). Until `make weather` runs, the weather is a labelled synthetic stand-in.
- [Assumption] **No cannibalization.** Lift counts the promoted segment only. Units pulled from our other items or sizes are not netted out.
- [Assumption] **Manufacturer view only.** The retailer judges a promo on its own category profit, which is not modelled; neither are stale returns or shrink.
- [Assumption] **The lift range is rough.** Each event now shows a 95% range from how much that series normally moves around its baseline (C3), but it ignores error in the baseline itself and autocorrelation, and ROI has no range.
- [Assumption] **Reconciliation compares each stream to its own median**, so a feed that has always been wrong would not be flagged. A rolling 4-week ratio plus an absolute check is the next step.
- [Assumption] **Opportunity settings are judgment calls**: the 75th-percentile ACV target, the 25% cut when the price index is above 110, and using the lower of local and median velocity.
- [Sanity check] **Newey-West errors barely changed the interval on the demo data** (−1.69 to −0.92 before, −1.67 to −0.94 after), because the generator adds independent weekly noise. On real data with autocorrelated noise the interval would widen.

## The assumptions can be changed on screen (C3)

The promotions and trade-spend pages have a panel for the share of the discount we fund, our gross margin, the retailer margin and the fee per event. Changing them re-prices every event at once; the volume side (baselines, lifts, dips) does not depend on them and is cached. The API checks the ranges (shares between 0 and 1, the fee between 0 and 20,000) and returns 400 otherwise. The defaults stay in `growthlens/config.py`, and the page says when you are looking at a what-if.

At 25% funding, 304 of the 640 events pay back and the portfolio nets about +$59K, against −$196K at 50%. [Confirmed: `test_what_if_assumptions_move_the_answer`]

