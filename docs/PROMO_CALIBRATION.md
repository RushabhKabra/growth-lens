# Promotion calibration

_Labels: [Confirmed] measured, [Assumption], [Unknown]._

[Unknown] **Not fitted in this repo.** The demo data has only single-week promotions and no store traffic, so two things are assumptions here. [Confirmed] The fit has been run on a machine with the data; its results are kept there and not published, because dunnhumby's terms don't say whether derived numbers may be (see below). Without them, the repo uses:

1. **Multi-week lift.** The planner's best events are three weeks long. [Assumption] each week keeps the first week's lift.
2. **Store traffic.** [Assumption] a promotion brings no extra sales in the store's other categories, so the retailer's P&L counts none.

## How to fit it

1. Download "Breakfast at the Frat" from dunnhumby's Source Files page (https://www.dunnhumby.com/source-files/). It's free, but you accept their terms to download it, so it isn't in this repo.
2. Run `make frat FRAT=/path/to/the/folder-or-workbook`. It takes a folder of CSV or Excel files, or one workbook with a sheet per table.
3. It writes `growthlens/priors/promo_priors.json` (derived numbers only) and a summary, `growthlens/priors/promo_calibration.md`. Both are in `.gitignore`. The planner and the retailer's P&L read the file from then on, and the planner page names it; delete it to go back to the assumptions.

[Assumption] dunnhumby's site terms allow research, personal or non-commercial use and don't mention publishing results, so fitted numbers stay on the machine that fitted them. To publish them, take the two lines out of `.gitignore` and commit.

What it measures (`growthlens/frat.py`):
- **Multi-week lift:** for runs of 2-3 promo weeks at a steady discount, each week's lift as a share of the first week's, against the baseline from before the run (median of the last 8 clean weeks). Median over runs, with a bootstrap 95% range.
- **Kind of support:** median first-week lift for a price cut only, a sale tag, a display, or both.
- **Store traffic:** per store, week and category, the other categories' spend on whether this category was on promotion, with store × category and week effects and a control for the other categories' own promotions; errors clustered by week. Turned into extra other-category spend per extra dollar of promoted sales, which the retailer's P&L counts at its margin.

[Confirmed] On test data in the same layout with known answers planted (week 2 keeps 70% of week 1's lift, week 3 keeps 50%, other categories +4%), it returns 70%, 49% and +4.1% (`tests/test_frat.py`).

[Unknown] The exact column names in the download: the loader matches common names (WEEK_END_DATE, STORE_NUM, UPC, UNITS, VISITS, SPEND, PRICE, BASE_PRICE, FEATURE, DISPLAY) without regard to case, and says which are missing if it can't find them.

[Assumption] It's US grocery data (cereal, snacks, frozen pizza, oral care), not Canadian bread: it calibrates how promotions behave, not bakery-specific sizes.
