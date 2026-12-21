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
| Baseline | median of the last 10 clean weeks (the window is set by `make tune`). Clean = has data, not on promo, not in the **week after** a promo (the number of weeks is set by `make tune`; it was 2 before tuning), **no competitor promo** in the same segment and market that week (C2), and **no promo on one of our sibling items** (buns, loaves, breakfast) in that market | Units 100, 104, 96, 100, **250 (promo)**, 80, 102, 98, 100 with a 4-week window: baseline in the promo week = median(100, 104, 96, 100) = **100** | [Tested] `test_baseline_*` |
| Seasonal baseline (default since 0.8) | divide each clean week by its season × holiday × weather index, take the median, multiply by the promo week's index | Flat 100 a week, index 1.3 in a long-weekend week: baseline **130**, not 100 | [Tested] `test_baseline_divides_out_the_index`, `test_seasonal_baseline_measures_summer_bun_lift_closer_to_truth` |
| Season × holiday × weather index | exp(yearly season (Fourier pairs, 3 after tuning) + holiday-week effect + weather effect × °C vs normal in warm weeks), fitted per segment on every brand's clean weeks with a level and trend per item and market removed, log regular price, log %ACV and competitor promos as controls; errors clustered by week | Buns: Canada Day week **+25%**, +2.6% per °C above normal (planted: about +25% and +2.5%) | [Tested] `test_seasonal_model_recovers_what_the_generator_planted`; `growthlens/seasonal.py` |
| Incremental | actual − baseline, in promo weeks | 250 − 100 = **150 units** | [Tested] |
| Lift % | incremental / baseline | 150 / 100 = **+150%** | [Tested] |
| Post-promo dip | actual / baseline − 1 over the **2 calendar weeks** after a promo (C2: was 1 week, and was found by row position) | 70 + 80 units against a baseline of 100 + 100 = **−25%** | [Tested] `test_baseline_skips_competitor_promo_and_multiweek_dip` |
| Promo spend | funded share × discount per unit × all promo units + fixed fee (C2: funded share added) | 25% × $0.50 × 250 + $50 = **$81.25** | [Tested] |
| Promo ROI | (incremental units × unit margin − dip units × unit margin − spend) / spend | 150 incremental, 20 dip, $0.90 margin: (135 − 18 − 81.25) / 81.25 = **+44%** at 25% funding; **−33%** at 100% funding | [Tested] `test_promo_roi_funding_flips_the_answer` |
| Break-even lift (C2) | (f·d·B + fee + m·dip) / (B·(m − f·d)), where B = baseline units, d = discount per unit, m = unit margin, f = funded share | At 100% funding: (50 + 50 + 18) / (100 × 0.40) = **295%** | [Tested] `test_breakeven_lift_gives_zero_roi` |
| Break-even funding share (C2) | (incremental margin − fee) / (discount per unit × promo units), between 0 and 1 | (117 − 50) / (0.50 × 250) = **53.6%** | [Tested] |
| Price elasticity | b in log(units) = a + b·log(regular price) + c·log(price / regular price) + promo dummy + seasonality + trend + series effects. 95% CI from **Newey-West (HAC) errors**, 4 lags, within each series (C2: was HC1) | Simulated data with true b = −1.5 recovers −1.5 ± 0.05 | [Tested] `test_elasticity_recovers_known_value`; on the demo data, −1.18 (CI −1.58 to −0.77) vs a generator value of −1.4 is a [Sanity check] |
| Price change in margin $ (C3) | average weekly margin in regular weeks, 26 after vs 26 before the change; margin per unit = shelf × (1 − retailer margin) − unit cost, unit cost held at its pre-change level | White loaf: price +7.6%, units −12.4%, margin **+4.5%** | `analytics.price_margin`; [Assumption] no trend or season adjustment |
| Price index | our regular price / competitor regular price × 100 | $3.77 / $2.69 × 100 = **140** | SQL `price_gaps.sql` |
| Opportunity upside (retail sales a year) | max(0, target %ACV − %ACV) × min(local velocity, item's median velocity) × 52 × (0.75 if price index > 110) | (93 − 26) × $14.8 × 52 ≈ **$52K** a year | `analytics.opportunities` |
| Year-1 net margin of a listing (C3) | upside × (1 − retailer margin) × our gross margin − listing fee per item and market. The list is ranked by this | $51.6K × 0.70 × 0.38 − $2,000 ≈ **$11.7K** | [Tested] `test_opportunity_net_margin`; [Assumption] the $2,000 fee, no slotting or shelf-space cost, full-year sales in year 1 |
| Lift range (C3) | s = std of log(actual / baseline) in clean weeks of that series; lift × e^(±1.96·s/√weeks) | lift 250 / 100 with s = 0.10 over 1 week: **+104% to +205%**; over 4 weeks the range halves | [Tested] `test_lift_interval`; [Assumption] treats weekly noise as independent, ignores baseline error |
| Trade-spend saving at break-even (C3) | Σ max(0, f − f*) × discount per unit × promo units, where f* = the event's break-even funding share | f = 50%, f* = 25%, $0.50 × 1,000 units: **$125** | `analytics.add_roi`; [Assumption] the retailer would run the same event at the lower funding |

## Promo ROI depends on the assumptions, so we show the break-even values (C2)

Council 2's main finding: with the old settings (we fund 100% of the shelf discount, a $1,500 fee per event per market), break-even needed a lift of about +1,500%, so no event could ever pay back. The result came from the settings, not the data.

Now each event shows the **lift it needed to break even** and the **largest share of the discount we could fund** at the lift it actually got. Those two numbers are what a trade-spend conversation needs.

All of our 640 promo events in the latest 52 weeks, demo data (median lift +140% in every row; ROI counts extra units net of what our own other items lost):

| Share of discount we fund | Fee per event per market | Events that pay back | Median break-even lift |
|---|---|---|---|
| 25% | $250 | 156 of 640 | 196% |
| 25% | $1,000 | 1 | 502% |
| **50% (default)** | **$250 (default)** | **0** | **516%** |
| 50% | $1,000 | 0 | 1,173% |
| 75% | $250 | 0 | 1,276% |
| 100% | $250 | 0 | 3,802% |

[Confirmed on the demo data] The median event breaks even if we fund about **25%** of the discount. The finding to present: "at today's depths, promos pay back only if the retailer funds about three-quarters of the discount."

[Assumption] Defaults: 38% gross margin on our net price, 30% retailer margin, 50% of the discount funded by us, a $250 fee per event per market (about $1,000 per event across a banner's regions). The fee dropped from $1,500 when events moved to market level (C2 fix 2): $1,500 per market would have quadrupled the cost of every banner-wide event. All of these live in `growthlens/config.py`.

## Like-for-like L52 vs P52 (C2)

Share, YoY and contribution use `v_sales_lfl` (`sql/30_views.sql`): a market-week counts only if the same market has data 364 days away in the other period. Two syndicated weeks are missing for Cedar Market - Atlantic in the prior year, so their latest-year counterparts (W/E 2026-08-08 and 08-15) are left out too, and the app says so. [Tested] `test_like_for_like_drops_counterparts_of_missing_weeks`

## Who took our share (C2)

The app used to split our share loss across the gaining brands in proportion to their gains. That adds up by construction, so it proves nothing. It now shows where our lost volume went according to the household panel's switching data. [Assumption] The panel is Total Canada only, and in this demo it was generated separately from the sales cube.

## Promotions are measured per market (C2)

Events used to be measured on a banner total, so a promo in one region flagged the whole banner as on promo. They are now measured per market (banner × region) on a full weekly calendar. A missing week stays missing: it is never treated as "the week after". [Tested]

## Known limits (explained, not fixed)

- [Confirmed] **Seasonality is in the baseline now.** Against the generator's true lift, on single-week promos with no competitor promo, the typical error fell from 15.9 to 11.6 points overall and from 45.0 to 12.6 points on summer bun promos, where the plain baseline overstated lift by 33 points (single-week promos with no competitor or sibling promo, tuned settings). On real US Walmart food (M5), the same method neither helps nor hurts much: item-level noise swamps a few per cent of holiday effect (docs/M5_CALIBRATION.md).
- [Assumption] **Holiday effects repeat.** Future years in the planning calendar assume each holiday moves sales as it did in our 2 years of history. Holidays our history barely covers fall back to the M5 prior.
- [Assumption] **Weather stands in by city.** One city per region (Calgary and Vancouver for the West). [Confirmed] The history is real Open-Meteo data since 0.12 (fetched 2026-12-20); `.github/workflows/weather.yml` can refresh it weekly.
- [Assumption] **Stale returns and shrink are not modelled**, on either side.
- [Assumption] **The ranges are rough** (0.12). Each lift, ROI, our net, the retailer's gain and the joint value carry a 95% range from how much that series normally moves around its baseline, now including the baseline's own error, which doesn't average away over a multi-week promo. Totals have two parts, added in quadrature (0.13). Noise: event errors added in quadrature, assuming events are independent (±$5.8K on our net). Shared: a baseline error common to every series doesn't cancel, so it adds up across events. `make tune` measures it on the held-out weeks as the baseline's error summed over all series, week by week: mean −0.38% of units (too low), standard error 0.29% over 26 weeks, so the band is 0.38% + 1.96 × 0.29% = **0.95% of baseline**. Each event's share is its money per extra unit × its baseline units × 0.95% (±$2.9K on our net, summed). Our net: −$292K, range **−$299K to −$286K**. [Tested] `test_shared_baseline_bias_adds_up_instead_of_cancelling`, `test_shared_baseline_bias_is_measured_on_held_out_weeks`
- [Assumption] Promo weeks share the clean weeks' baseline bias. On the demo data the truth check puts the median lift bias at about +2.7 points, about 1.1% of baseline, close to the 0.95% band. On real data there's no truth to check. Autocorrelation and the error in the switching rates (±1–2 points) are not in the ranges.
- [Confirmed] **Reconciliation has two checks** (0.10). Weekly: each week's POS-to-shipments ratio against the stream's previous 13 weeks, flagged past ±15%; the first 6 weeks use the whole-history median. Level: each feed's usual ratio against the middle of all feeds' ratios, flagged past ±10%, with the biggest stores the store master lists but the feed never sends, beyond the share the other feeds normally miss (about 8%: small stores that don't stock our items). On the demo data the level check finds Northway West at −11% for all 104 weeks and names the three planted stores first; the weekly check flags none of those weeks. [Tested] `test_feed_that_was_always_off_is_flagged_with_its_missing_stores`, `test_rolling_norm_still_catches_the_five_week_gap`
- [Assumption] With six POS feeds, "the middle of all feeds" is a reasonable reference. If most feeds were off in the same direction, it would move with them.
- [Assumption] **Opportunity settings are judgment calls**: the 75th-percentile ACV target, the 25% cut when the price index is above 110, and using the lower of local and median velocity.
- [Sanity check] **Newey-West errors barely changed the interval on the demo data** (−1.69 to −0.92 before, −1.67 to −0.94 after), because the generator adds independent weekly noise. On real data with autocorrelated noise the interval would widen.

## The assumptions can be changed on screen (C3)

The promotions and trade-spend pages have a panel for the share of the discount we fund, our gross margin, the retailer margin and the fee per event. Changing them re-prices every event at once; the volume side (baselines, lifts, dips) does not depend on them and is cached. The API checks the ranges (shares between 0 and 1, the fee between 0 and 20,000) and returns 400 otherwise. The defaults stay in `growthlens/config.py`, and the page says when you are looking at a what-if.

At 25% funding, 175 of the 640 events pay back for us and the portfolio still nets −$44K; at 15% it nets +$56K, but the retailer then loses $494K. Funding moves money between us; it doesn't create any. [Confirmed: `test_what_if_assumptions_move_the_answer`]

## Where a promotion's extra units come from, and the retailer's side (0.9)

| Metric | Definition | Worked example | Status |
|---|---|---|---|
| Own switch rate | slope of our other items' shortfall vs their baselines on the promoted item's extra units, across all events in a group (buns, loaves, breakfast), through the origin, errors clustered by market. Weeks where the losing item was on promo, in its own post-promo week, or hit by a third brand's promo are left out | Buns: **19.8%** (95% range 19.2–20.4%); planted 20% | [Tested] `test_switching_recovers_what_the_generator_planted` |
| Competitor switch rate | the same for other brands in the promoted segment; also reported as each competitor item's loss against its baseline | **8.0%** per competitor item; planted 8% | [Tested] |
| Net lift | lift × (1 − own switch rate) | +214% × (1 − 0.20) = **+171%** | [Tested] `test_events_carry_net_lift_and_both_sides` |
| Our ROI, net | as above, with margin on I × (1 − own rate) − dip | (150 × 0.8 − 20) × $0.90 = **$90** instead of $117 | [Tested] `test_promo_roi_nets_out_own_switching` |
| Retailer gain | (I − D)·p·r − Σ switched units × their shelf price × r − U·(1 − f)·d | I 150, D 20, U 250, p $4, r 30%, f 25%, 30 units from a $3 item: 156 − 27 − 93.75 = **$35.25** | [Tested] `test_retailer_gain_by_hand` |
| Retailer break-even funding | 1 − category margin / (U·d): the least we must fund for the retailer not to lose | 1 − 129 / 125 < 0 → **0%** | [Tested] |
| Both sides gain | when the retailer's break-even share ≤ ours. Funding moves money between us, so this happens exactly when the joint value (our margin + the retailer's category margin − the whole discount − the fee) is positive. The middle of the range splits it evenly | | [Tested] `test_every_planned_event_leaves_both_sides_ahead` |

- [Assumption] Switching is applied as one pooled rate per group or segment, not measured event by event (a single event's losses are mostly noise).
- [Assumption] The retailer's margin is the same 30% on every item, and units that switched are valued at those items' own shelf prices.
- [Unknown] Switching from other categories, or extra store trips the promotion brings in. Neither is in the data.

## Settings chosen by `make tune` (0.9)

Scored on the last 26 weeks (from 2026-06-20; 1,200 clean item-market-weeks), with the seasonal model and any trend refitted on earlier weeks only. Error is WAPE on ordinary weeks.

| Setting | Tried | Chosen | Why |
|---|---|---|---|
| Post-promo weeks | 1–4, one-sided t-test of the shortfall in each week after a promo | **1** | Week 1: −18% (p < 0.001); weeks 2–4: no shortfall (p > 0.9). The demo planted one week at −18%. |
| Baseline window | 4, 6, 8, 10, 13 weeks | **10** | Lowest error (5.25% vs 5.28% for the earlier defaults) |
| Trend in the baseline | off, on | **on** | Better out of sample once the weather was real; off before |
| Fourier pairs (yearly season) | 2, 3, 4 | **3** | Lowest error; 2 is 0.04 point worse |
| Warm-weather threshold | 10, 12, 14 °C | **12 °C** | Lowest error band |

- [Confirmed] The tuned settings measure lift a little closer to the generator's truth (median absolute error 11.6 points vs 11.8 with the earlier defaults).
- [Assumption] A tie is anything within 0.1 point of error.

## The promo planner (0.9)

| Piece | How | Demo value |
|---|---|---|
| Response curve | log(1 + lift) = a + b·log(1 − discount), per segment, on our single-week promos with no competitor or sibling promo | Buns: b = −2.54, a = 0.14 (planted −2.6 and log 1.12 = 0.11) |
| Expected baseline | median of the last 10 clean weeks with season and holidays taken out × the plan week's index, normal weather | |
| Choices | discount 15–35% in 5-point steps (the range our history covers); 1–3 weeks per event, one fee per event | |
| Rules | joint value > 0; at most 6 promo weeks per item and market; at least 4 weeks between events; greedy by joint value | |
| Result, 2027 | 30 events, $2.1K for us and $2.1K for the retailer, against −$439K of value lost by this year's 640 events | |
| Break-even fee | per segment, the value of its best event before the fee | Sourdough $628, hamburger buns $257, hot dog buns $144, white loaf below zero |

- [Assumption] The lift holds for each week of a 2- or 3-week event; our history has only single-week promos, so this is untested.
- [Assumption] No competitor promotions and normal weather in the plan year.

