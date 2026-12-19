# Metrics

Every metric is a function in `growthlens/metrics.py` and has a test against the worked example below (`tests/test_metrics.py`). Labels: **[Confirmed]** = tested, **[Assumption]** = a definition choice.

| Metric | Formula | Worked example | Test |
|---|---|---|---|
| Dollar share | item $ / category $ | $250 / $1,000 = **25.0%** | `test_share` |
| Share change | (share now − share before) × 100 | 25% vs 27% = **−2.0 pts** | `test_share` |
| YoY % | current / prior − 1 | 105 / 100 − 1 = **+5.0%** | `test_yoy_and_contribution` |
| Contribution to change | item $ change / total prior $ | −$30 / $1,000 = **−3.0%** (the contributions add up to the total YoY %) | `test_yoy_and_contribution` |
| %ACV | Σ ACV of stores selling / Σ ACV of all stores × 100 | Stores A–D ACV $10M, $6M, $4M, $5M; sold in A and C: 14 / 25 = **56%** | `test_acv` |
| Velocity | $ / %ACV / weeks ($ per point of distribution per week) | $5,600 in 1 week at 56% ACV = **$100**; $22,400 over 4 weeks = **$100** | `test_velocity` |
| Baseline | median of the last *w* clean weeks before week *t* (clean = not promo and not the week after a promo) | Units 100, 104, 96, 100, **250 (promo)**, 80, 102, 98, 100, *w* = 4. Baseline in the promo week = median(100, 104, 96, 100) = **100** | `test_baseline_incremental_lift_dip` |
| Incremental | actual − baseline, in promo weeks | 250 − 100 = **150 units** | same |
| Lift % | incremental / baseline | 150 / 100 = **+150%** | same |
| Post-promo dip | actual / baseline − 1, week after promo | 80 / 100 − 1 = **−20%** | same |
| Promo ROI | (incremental units × unit margin − dip units × unit margin − spend) / spend, where spend = discount per unit × all promo units + fixed fee | 150 incremental, 20 dip, 250 promo units, $1.00 off, $0.90 margin, $100 fee. Spend = $350; margin gained = 135 − 18 = $117; ROI = (117 − 350) / 350 = **−66.6%** | `test_promo_roi` |
| Price elasticity | b in log(units) = a + b·log(regular price) + c·log(price / regular price) + d·promo + seasonality + trend + series effects; 95% CI from HC1 robust errors | Simulated data with true b = −1.5 and c = −3.0: the estimate lands within 0.05 of −1.5 and the CI contains it | `test_elasticity_recovers_known_value` |
| Price index | our regular price / competitor regular price × 100, same segment and market | $3.77 / $2.69 × 100 = **140** | (SQL, `sql/analytics/price_gaps.sql`) |
| Opportunity upside | max(0, target %ACV − %ACV) × min(local velocity, item's median velocity) × 52 × (0.75 if price index > 110) | (93 − 26) × $14.8 × 52 ≈ **$52K** a year (English Muffins, ValuMax Ontario) | (`analytics.opportunities`) |

## Notes on the definitions

- [Assumption] **Velocity** here is $ per point of %ACV per week, the usual syndicated definition. Some teams use units per store per week, which needs store counts. The POS data has store counts, so this could be added for the two POS banners.
- [Assumption] **Baseline** ignores competitor promos in the same weeks. If a competitor runs a deep deal during our baseline weeks, our baseline is understated and our lift overstated.
- [Assumption] **Promo ROI** depends heavily on the margin assumption. With a 38% gross margin after a 30% retailer margin, a 25% discount costs almost the whole unit margin on every baseline unit, so most events show negative ROI. That is a known result in fresh bakery, not a bug, but it should be shown with the assumptions next to it.
- [Assumption] **Elasticity** is identified from one list price change per item (March 2026). The trend and seasonality terms absorb slow changes, but anything else that changed in the same weeks would bias it. That's why the CI is always shown.
- [Confirmed] On the demo data the regular-price elasticity for Maple Hearth white loaf is **−1.31 (95% CI −1.69 to −0.92)**. The generator's true value is −1.4, which is inside the interval.
