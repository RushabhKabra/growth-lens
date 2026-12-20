# M5 calibration: what real retail data says about our methods

_Labels: [Confirmed] = computed by `research/m5_calibration.py` on the M5 data; [Assumption] = a choice or a transfer from US Walmart food to a Canadian bakery; [Unknown] = not testable with this data._

## The data

- [Confirmed] M5 Forecasting competition data (University of Nicosia with Walmart, hosted on Kaggle): daily unit sales and weekly shelf prices for 1,437 FOODS items in 10 stores (California, Texas, Wisconsin), January 2011 to May 2016, with a calendar of US holidays and events.
- [Confirmed] Zenodo record 12636070 lists the data under CC BY 4.0. Only derived numbers are in this repo (`growthlens/priors/m5_priors.json`); the raw files are not.
- [Assumption] It's the closest open dataset reachable here: real store-week food sales with prices and a holiday calendar. It is not bakery-specific and not Canadian, so it calibrates methods and sets defaults; it never replaces the company's own data.
- [Assumption] A week with a shelf price at least 5% under the item's highest price in the surrounding 13 weeks counts as a promotion. M5 has no promo flag.

## 1. Holiday weeks

Log weekly units for 30 store x department series on series effects, a trend per series, yearly seasonality (4 Fourier pairs), SNAP days and holiday dummies; Newey-West errors. R² 0.94 on 8,310 store-department-weeks. [Confirmed]

| Holiday group (US event it is measured on) | Effect on the week | 95% range | Weeks |
|---|---:|---:|---:|
| christmas lead (week before) (Christmas) | +11.8% | +8.0% to +15.6% | 5 |
| thanksgiving lead (week before) (Thanksgiving) | +7.3% | +4.3% to +10.3% | 5 |
| easter lead (week before) (Easter) | +6.6% | +3.6% to +9.7% | 6 |
| mothers day (Mother's day) | +1.5% | -1.2% to +4.2% | 6 |
| easter (Easter) | +0.3% | -2.5% to +3.1% | 6 |
| halloween (Halloween) | -1.1% | -4.5% to +2.3% | 5 |
| big game (SuperBowl) | -1.2% | -3.7% to +1.3% | 6 |
| winter long weekend (PresidentsDay) | -1.6% | -3.8% to +0.7% | 6 |
| labour day lead (week before) (LaborDay) | -1.8% | -4.6% to +1.0% | 5 |
| thanksgiving (Thanksgiving) | -2.1% | -5.2% to +1.1% | 5 |
| labour day (LaborDay) | -2.7% | -5.3% to +0.1% | 5 |
| fathers day (Father's day) | -3.2% | -6.1% to -0.2% | 5 |
| national day (IndependenceDay) | -3.6% | -6.5% to -0.6% | 5 |
| spring long weekend lead (week before) (MemorialDay) | -4.0% | -7.3% to -0.5% | 5 |
| national day lead (week before) (IndependenceDay) | -6.0% | -8.9% to -3.0% | 5 |
| new year (NewYear) | -8.4% | -11.2% to -5.6% | 5 |
| spring long weekend (MemorialDay) | -9.0% | -12.1% to -5.7% | 5 |
| christmas (Christmas) | -9.8% | -13.5% to -5.9% | 5 |

- [Assumption] Each Canadian holiday borrows the effect of its US counterpart (Family Day from Presidents' Day, Victoria Day from Memorial Day, Canada Day from Independence Day, the Civic Holiday from Labour Day). Canadian Thanksgiving is a smaller shopping event than the US one, so its multiplier is likely too high for Canada.
- [Confirmed] Christmas Day has almost no sales in the data (11 to 20 food units against about 20,000 on the days either side; Walmart closes), so the Christmas-week figure includes a closed day.

## 2. Does a seasonal baseline predict ordinary weeks better?

Back-test on the last 52 weeks, 14,370 item-store series, 738,103 clean (non-promo) weeks scored. The seasonal index is fitted on the earlier weeks only. [Confirmed]

| Weeks scored | Current baseline (median of 8 clean weeks): error, bias | Seasonal + holiday baseline: error, bias |
|---|---|---|
| All clean weeks (738,103) | 40.2%, -5.3% | 40.2%, -5.4% |
| Holiday weeks (170,367) | 41.7%, -3.5% | 41.3%, -5.6% |
| Top-quarter items by volume (185,211) | 35.7%, -4.0% | 35.7%, -4.1% |
| Top-quarter items, holiday weeks (42,753) | 36.8%, -3.3% | 36.5%, -5.4% |
| Season-change weeks (256,601) | 42.2%, -3.9% | 42.2%, -3.8% |

Error is WAPE (sum of absolute errors over sum of units); bias is how far the baseline sits above (+) or below (−) actual sales.

- [Confirmed] On everyday US food the seasonal and holiday adjustment barely changes the error: item-store-week noise (about 40%) swamps holiday effects of a few per cent. It doesn't make the baseline worse overall, but it leaves holiday weeks a little more under-forecast.
- [Confirmed] Where seasonality is strong, it matters. On the Growth Lens demo data, where buns have a barbecue season and summer long weekends, the same method cut the typical lift error on summer bun promos from about 40 to 12 points against the generator's true lift (METRICS.md).
- [Assumption] So the M5 numbers are used as priors (the planning calendar falls back to them where our history is thin, and the demo generator plants them), not as the effect for our bakery.

## 3. Can M5 calibrate promo lift or cannibalization? No.

A temporary price reduction here is a shelf price at least 5% under the highest price in both the 6 weeks before and the 6 weeks after. On 9,293 such weeks for items selling at least 5 a week, units in the cut week were -6.4% against the 4 weeks before, and -7.2% in the 4 weeks after. [Confirmed]

| Depth of cut | Weeks | Cut week vs the 4 weeks before |
|---|---:|---:|
| 5-10% | 853 | -13.6% |
| 10-20% | 2,953 | -18.4% |
| 20-30% | 2,649 | +8.9% |
| 30%+ | 2,838 | -24.3% |

- [Assumption] Walmart runs everyday low prices, and these dips look like rollbacks and clearance rather than advertised deals; sales don't rise with them. Measuring lift or cannibalization on them would calibrate the wrong thing, so the post-promo dip, lift and cannibalization stay as assumptions in METRICS.md.
- [Unknown] A dataset with real feature, display and price-reduction flags (dunnhumby's Breakfast at the Frat is one) would answer this. It isn't reachable from this workspace and its terms of use aren't published on the download page, so it wasn't used.

Re-run: `python research/m5_calibration.py <folder with the M5 csv files>`.
