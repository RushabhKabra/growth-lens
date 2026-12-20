# Council 02: metrics, data model, baseline

_Run 2026-12-19 with the llm-council skill: 5 advisors in parallel (each read the code), 5 anonymized peer reviews, 1 chairman. Sub-agents only. Synthetic-data project._

_Wording edited on 2026-12-20: the project is framed as a working tool for a Growth Intelligence Analyst's day-to-day job, so references to a job search were reworded to the people who use its numbers. The advice and verdicts are unchanged._

# Council Verdict

## Where the Council Agrees
- **"0 of 254 promos have positive ROI" comes from the assumptions, not from the data.** `promo_events` sets unit margin = list × 0.70 × 0.38 (≈0.266P), and `promo_roi` charges the full shelf discount on every promo unit, baseline units included. At 25% depth you need about +1,560% lift to break even (verified by three reviewers). The demo shows about +150%. A finance director will spot this immediately. All five advisors except D said so, and all five reviewers agreed.
- **The share comparison isn't like-for-like.** `overview_kpis.sql` and `share_change.sql` sum whatever rows exist, so a missing market-week shows up as a fake share move.
- **"Who took our share" is just arithmetic.** It splits our loss in proportion to brands' gains, so it adds up by construction. `fact_switching` is already loaded and nothing uses it.
- **C (Contrarian) was the strongest response in all 5 reviews. D (Expansionist) had the biggest blind spot in all 5.**

## Where the Council Clashes
- **Build vs. fix.** D wants to add a depth simulator, a pricing recommendation and a total-upside figure. All reviewers say it's built on broken inputs and would hand a sceptical reviewer more to attack. **Verdict: fix first. D's features are a later talking point.**
- **How to present ROI.** A wants a `trade_funded_pct` setting. E wants break-even lift plus break-even funding share. These fit together: add the setting, then report both break-even values. E's framing is what to say in the demo.
- **Elasticity.** A calls it "already validated." C, B and the reviewers say recovering the generator's own value is only a sanity check, and HC1 intervals are too narrow on autocorrelated weekly data. C is right.

## Blind Spots the Council Caught
- **Dip covers one week only.** Pantry loading lasts 2+ weeks, so incremental units are overstated (3 reviewers).
- **No cannibalization.** Promo lift may just be volume moved from our own other SKUs or sizes (4 reviewers).
- **Splitting events by market creates a fee question.** Per market, each event takes its own $1,500 fee. Decide whether the fee is per banner or per market.
- **Lift, dip and ROI have no uncertainty.** They're shown as exact numbers, unlike elasticity.
- **Share basis isn't stated** (dollar, unit or volume).
- **The retailer's view is missing.** No category-profit view, and no stale returns or shrink.

## The Recommendation
Ranked fixes, each one codeable and testable:
1. **ROI funding model.** Add `trade_funded_pct` (and `fee_basis`) to `config.py`. Have `promo_roi` return `breakeven_lift` and `breakeven_funded_pct`. *Test:* funded=0.5 flips the sign on a known case, and the break-even value matches the closed form.
2. **Promo flags at market level.** In `promo_series.sql`, group by market and drop the banner-level `bool_or`. *Test:* two regions, promo in one; lift should equal the single-market case.
3. **Calendar-based baseline and dip.** Look up the week after by `week_ending + 7`, not `rows[-1] + 1`, and treat missing weeks as missing. *Test:* put a gap after a promo and assert the dip comes back NaN, not the week after the gap.
4. **Like-for-like L52/P52.** Use only market-weeks present in both periods, and show a warning with the counts. *Test:* drop one P52 week; share change should stay unchanged.
5. **Multi-week dip.** Extend the dip window to 2–4 weeks (config setting) and leave those weeks out of the baseline. *Test:* a two-week synthetic dip is fully captured.
6. **Competitor-promo exclusion in the baseline.** Add an `exclude=` mask to `metrics.baseline`. *Test:* a competitor promo week is skipped.
7. **"Who took our share."** Source it from `fact_switching`, or rename it to "share gainers."
8. **Elasticity errors.** Switch to HAC (Newey-West) or market-clustered errors. Expect a wider CI.

**Explain rather than fix:**
- Reconciliation against each stream's own median: "a rolling 4-week ratio and an absolute check are next."
- No seasonality in the backward baseline: mention it, and avoid a long-weekend promo as the demo case.
- Cannibalization and retailer economics: name them as stated limits.
- Hand-picked opportunity settings (93% ACV, 0.75 haircut, 110 threshold): call them judgment calls.
- Jargon and "[Confirmed]": define %ACV, the price index and share basis. Reword "Confirmed" to "arithmetic unit-tested; elasticity recovers the generator value, which is a sanity check."

After fixes 1–5, rerun everything and compare against the generator's true lift and funding before the demo.

## The One Thing to Do First
Fix the ROI model (#1). Add the funding share setting, return break-even lift and break-even funding share, and replace "every promo fails" with "we could fund X% of a 25% discount and still break even." While "0 of 254 profitable" stays the headline, nobody will trust the rest of the tool.

---

## Council 2 framed question: metrics, data model, baseline

## The question

Would a senior CPG insights analyst trust these definitions, the data model and the baseline method? What's wrong or naive, and what would a stakeholder challenge?

## Context

**The role:** Growth Intelligence Analyst at a Canadian bakery CPG company (Etobicoke, ON). Duties: combine NielsenIQ, Numerator, retailer POS and internal sales data; clean and validate; investigate discrepancies; analyze sales, share, pricing, promotions, consumer trends; dashboards and recurring reports; present findings with assumptions and limits. Tools: SQL, Python and/or Power BI, Excel, statistics.

**The project:** a web app (Growth Lens) for a Growth Intelligence Analyst's day-to-day work, on fully synthetic data for a fictional bakery. The analyst who runs it must defend every method to the people who use its numbers. Council 1 cut the demo to: reconciliation → share → promotions (lift, dip, ROI) → Monday report → plain-English SQL.

**Files to read (all in /home/claude/growth-lens):**
- `METRICS.md`: every metric with its formula and worked example (share, %ACV, velocity, baseline, incremental, lift, post-promo dip, promo ROI, elasticity, price index, opportunity upside).
- `growthlens/metrics.py`: the implementations (baseline = median of the last 8 clean weeks; elasticity = OLS log-log with regular price and discount depth terms, promo dummy, Fourier seasonality, trend, series fixed effects, HC1 CIs; promo ROI formula).
- `growthlens/analytics.py`: how promo events, "who took our share" and the opportunity finder use them.
- `sql/10_dimensions.sql`, `sql/20_facts.sql`, `sql/30_views.sql`: the data model (dim_product, dim_market = banner × region, dim_week, fact_market_sales from syndicated, fact_pos, fact_shipments, v_sales) and the cleaning rules.
- `growthlens/quality.py`: reconciliation (each stream's POS/shipments ratio compared to its own median; flag at ±15%; syndicated vs POS flag at ±10%).
- `growthlens/config.py`: the business assumptions (38% gross margin, 30% retailer margin, $1,500 fixed fee per event, 8-week baseline window).

**Current results on the demo data (confirmed):** our share −2.0 pts, private label +2.8 pts; white-loaf regular elasticity −1.31 (95% CI −1.69 to −0.92), true generator value −1.4; promo lift ≈ +150% with a −19% dip; none of 254 promo events in the last year has positive ROI under the stated assumptions; top opportunity English Muffins at ValuMax ≈ $52K/yr.

## What's at stake

A senior insights analyst or a finance director will probe these definitions before acting on the numbers. A naive method (for example a baseline that ignores competitor promos, a ROI that every promo fails, an L52 comparison that ignores missing weeks) loses credibility for the whole tool. The analyst has limited time, so the fixes that matter most must be identified and ranked.

---

# Advisor responses

### The Contrarian
The "none of 254 events has positive ROI" result doesn't come from the data. The assumptions force it. In `analytics.promo_events`, `unit_margin = list × 0.70 × 0.38`, which is 26.6% of shelf price. `promo_roi` then charges the whole shelf discount (`base_price − price`) on every promo unit, baseline units included. At 25% depth and +150% lift, the gain is 1.5 × 0.266 = 0.40 of list per baseline unit, and the spend is 2.5 × 0.25 = 0.625 before the $1,500 fee. So no realistic lift can ever win. A finance director will ask: "Who funds the shelf discount? Is it really 100% us? Why price trade spend at retail and not off-invoice on cases shipped?" `fact_shipments` exists and goes unused for this, and so does any forward-buy check. Also, `promotions()` uses the plain `avg(list_price)` across the segment's UPCs, not a volume-weighted one.

Next, a set of bugs that look like method problems:
- **promo_series.sql:** it sums across regions with `bool_or(on_promo)`, so a promo in one region marks the whole banner-week as on promo. That shrinks the lift and removes clean weeks from the baseline.
- **Positional "week after":** `metrics.baseline` and the dip logic (`after = rows[-1] + 1`) work by row position, not by calendar date. `check_gaps` logs missing weeks but doesn't impute them, so a gap turns the "post-promo week" into a week two weeks later.
- **No seasonality in the baseline:** the default demo is Hamburger Buns, and the baseline is a backward 8-week median. A May-long-weekend promo gets measured against April, so lift is overstated in exactly the case you'll demo.
- **L52/P52 shares (`overview_kpis`, `share_change`):** these sum whatever rows exist. A missing market-week drops that market's mix, which creates fake share change. UPCs flagged unmatched (`check_upcs`) also fall out of the category total.
- **Elasticity CI:** HC1 errors on autocorrelated weekly series give intervals that are too narrow. It needs HAC or market-clustered errors. The model also has one list-price change and no competitor price term. "True value inside the CI" proves nothing on data generated to fit the model.
- **Who took our share:** `who_took_our_share` splits the loss in proportion to brands' gains, so it adds up to the loss by construction. It isn't an attribution.
- **Reconciliation:** `quality.py` compares each stream to its own median, so a stream that has always been wrong never gets flagged.

Fix order: the ROI funding model, then the calendar join in the promo series, then the L52 coverage check.

### The First Principles Thinker
The real problem: the headline result is set by the assumptions, not measured. "None of 254 promo events has positive ROI" is decided in `config.py` before any data is read.

Work the math in `analytics.promo_events`. `unit_margin = list_price × (1 − 0.30) × 0.38` comes to about 0.27 of shelf price. `metrics.promo_roi` then charges `discount_per_unit × all promo units`, and that discount is the full shelf discount (`base_price − price`). At 25% off, the cost on each unit is 0.25P against a margin of 0.27P. Break-even needs incremental × 0.27P ≥ 0.25P × (baseline + incremental) + $1,500. That works out to a lift of roughly 1,500% or more. The demo shows about 150%. No event could ever pass, so the finding is just the formula. METRICS.md even calls it "a known result in fresh bakery." A finance director would ask: "So why do we run promos at all?" The model has no answer.

The flawed premise is that the manufacturer pays 100% of the shelf discount out of a margin taken after the retailer's cut. Real trade deals split the funding, and pass-through is partial. Stop showing one ROI number. Show two answers the data can actually give:
1. **Break-even lift** for each event at the stated funding.
2. **Break-even funding share**: the share of the discount we could pay and still break even.

That turns "every promo fails" into "we can fund X% of a 25% discount on Hamburger Buns at Northway." That is the decision the business actually has to make.

The same problem shows up elsewhere:
- **"Who took our share":** `analytics.share` splits our loss across the brands that gained, in proportion to their gains. That is arithmetic, not evidence. Private label's +2.8 pts would "explain" our −2.0 in any data set. Either use `fact_switching` as the source of truth or drop the label.
- **Share comparison:** `share_change.sql` and `overview_kpis.sql` compare L52 with P52 over whatever rows exist. Nothing limits them to markets and weeks present in both periods. A missing week in `check_gaps` turns into a fake share move.

What to fix, in order: reframe ROI as break-even values, then make the share comparison like-for-like, then fix the attribution.

### The Expansionist
The Monday story is that none of 254 events has positive ROI. Don't defend that number. Build on it. `promo_events` already computes `depth_pct`, `unit_margin` and `incremental` for every event. Add one field: the break-even lift, which is discount × promo units ÷ unit margin. Put it next to the actual lift. A finance director then sees how much lift each event would have needed to pay, and how far short it fell. Group events by depth and you get a depth-versus-payback curve, which is the trade-spend conversation the role exists for.

`log_log_elasticity` already estimates `promo_elasticity` (the `ln_disc` term) with a CI, and nothing uses it. `pricing()` drops it and `promotions()` never calls it. Feed it into a depth simulator: predicted lift at 15%, 20% and 25% off, minus subsidised baseline units, gives the best depth per segment. That turns a diagnosis tool into a promo planner. It's built from parts that already exist and are tested.

The synthetic generator is a hidden advantage that most analysts can't claim. METRICS.md already shows the elasticity CI (−1.69 to −0.92) contains the true −1.4. Do the same for the baseline. If `generate.py` keeps the true baseline (I haven't checked), score `metrics.baseline` against it. That gives a measured answer to "your baseline ignores competitor promos": here is the bias, in units. Inference: if the generator doesn't keep it, adding it is cheap.

Private label gained 2.8 points while the price index is 140 (`price_gaps.sql`). Combine that gap with the −1.31 regular-price elasticity and the app can say how much volume a list-price cut would win back, and at what margin cost. That's a pricing recommendation, not just a share chart.

`who_took_our_share` splits our loss in proportion to share gains, even though `fact_switching` (actual household moves from the panel) is already loaded. Switching to the panel data makes "who took our share" evidence rather than arithmetic.

Finally, one $52K muffin opportunity sounds small. Add up `upside_annual` across all rows to show the total distribution prize.

### The Outsider
I don't know CPG, so here's what I hit reading METRICS.md cold. A stakeholder who isn't a syndicated-data specialist, like a finance director, will trip on the same things.

**1. The headline result looks like a bug.** "None of 254 promos has positive ROI" will get one of two reactions: the tool is broken, or this company is run by fools. The worked example makes it worse. It has $1.00 off against a $0.90 unit margin, so every promo unit loses money before the fixed fee. I'd ask straight away why anyone would run that promo. The note says this is "a known result in fresh bakery," but that's an assertion without a source. Either show why the company runs promos anyway (retailer requirement, trial, defending shelf space) or show which assumption would have to change for ROI to break even. Otherwise the tool's main finding reads as a wrong margin input.

**2. Jargon nobody explains.** %ACV is never spelled out. The example says stores have "ACV $10M," but it never says what that dollar figure is. "$100 per point of distribution per week" means nothing to me. Elasticity −1.31 needs one plain sentence: a 1% price increase costs about 1.3% of units. Price index 140 should read "we're 40% more expensive."

**3. "[Confirmed]" overclaims.** It means "the arithmetic passes a unit test." I'd read it as "the method is validated." Recovering −1.4 from data your own generator made at −1.4 is a sanity check, not evidence the method works. Say that plainly before someone else points it out.

**4. Magic numbers.** In the opportunity formula, where do the target 93% ACV, the 0.75 haircut and the 110 threshold come from? $52K looks precise, but it rests on three numbers that were picked by hand. Say they're judgment calls, or drop them.

**5. "Share change = (now − before) × 100"** next to "25% vs 27%" looks like it should give −200. Write it in points or in fractions, not both.

**6. "Last 8 clean weeks"** in a promo-heavy category could reach back months, into a different season. How far back does it actually go?

### The Executor
The model is mostly defensible. Three things will lose the room, and each one can be fixed and tested in an afternoon. In priority order:

**1. "0 of 254 events profitable" is a config gap, not a finding. Fix it first.**
`promo_roi` charges the full shelf discount (`base_price - price` in `promo_events`) against our margin, which `promo_events` sets as `list_price × 0.70 × 0.38`. Nothing in `ASSUMPTIONS` says who funds the discount. A finance director's first question will be "did the retailer pass through the full discount on our dime?"
- Monday: add a `trade_funded_pct` setting to `config.py` and multiply `discount_per_unit` by it in `promo_events`.
- Have `promo_roi` also return `breakeven_lift`, the lift a promo needs for ROI = 0.
- Test: extend `test_promo_roi` with one case where funded=0.5 and the result flips sign.
- In the demo, say "you'd need +X% lift to break even" instead of "everything fails".

**2. Promo flags are rolled up to banner level.**
`promo_series.sql` adds up units across regions and uses `bool_or(on_promo)`. A deal running in Ontario only marks the whole banner week as promo. That dilutes lift and removes clean weeks from the baseline.
- Monday: group by `market`, not `banner`, and run `promo_events` once per market.
- Test: two regions with the promo in only one. Check that lift matches the single-market case.

**3. The baseline ignores competitor promos.**
METRICS.md already admits this. An analyst who reads it will ask why it wasn't fixed.
- Monday: give `metrics.baseline` an `exclude=` mask and OR it into `clean`. Build the mask from `v_sales` (competitor `on_promo` in the same segment and market).
- Test: put a competitor promo week into the `test_baseline_incremental_lift_dip` data and assert it's left out.

**4. L52 vs P52 doesn't check for missing weeks.**
`dim_week.l52_bucket` is pure calendar. If a market is missing weeks in one period, its totals come out lower with no warning.
- Monday: add `count(DISTINCT week_ending)` per bucket per market to `overview_kpis.sql` and show a warning when L52 ≠ P52.

**Skip for now:** the reconciliation tolerances (`build_reconciliation`, weekly ±15%). Shipments that land early ahead of a promo will trigger false flags, so say "4-week rolling ratio is next" when asked and move on. The elasticity work is already validated against the true value.

---

# Peer reviews

Anonymization key: A = The Executor, B = The Outsider, C = The Contrarian, D = The Expansionist, E = The First Principles Thinker.

### Review 1
**1. Strongest: C.** It works the ROI math from the code (0.40 gain vs 0.625 spend per baseline unit). I checked that math against `metrics.promo_roi` and `analytics.py:121-131`. It is also the only response that catches the positional "week after" bug (`after = e["rows"][-1] + 1` with gaps not imputed), HC1 errors on autocorrelated series (`metrics.py:115`), and the backward baseline with no seasonality on a Hamburger Buns demo. E's break-even figure of about 1,500% is correct and is the sharpest single framing, but E covers less ground.

**2. Biggest blind spot: D.** It adds features (a depth simulator, a pricing recommendation) on top of a ROI model and an elasticity model the others show are broken. A simulator fed by a ROI where every promo fails, plus an elasticity CI that is too narrow, makes the credibility problem worse. D also never mentions the banner-level `bool_or` or the L52 coverage issue.

**3. All five missed:**
- The dip is measured over one week only, and only one post-promo week is kept out of the baseline. Bakery pantry-loading runs 2+ weeks, so the dip is understated.
- No one asks whether share is dollar, unit or volume share. A stakeholder will ask first.
- No one says to check each fix against generator truth (true lift and true funding) before the demo. D does this only for the baseline.

### Review 2
**1. Strongest: C.** It is the only one that checks its own arithmetic: 0.40 of list gained against 0.625 spent, so no realistic lift can break even. It also finds real bugs, and I confirmed the dip one in the code. `analytics.py:124` sets `after = e["rows"][-1] + 1`, and `metrics.baseline` works by row position, so a missing week silently shifts the "post-promo week". C is also the only one to catch that HC1 errors are too narrow on autocorrelated weekly data, that the baseline has no seasonality (the Hamburger Buns long-weekend case), and that reconciliation against each stream's own median can never flag a stream that was always wrong. E's ROI reframe, break-even lift plus break-even funding share, is the best fix for the demo. A's plan is the most actionable.

**2. Biggest blind spot: D.** It builds a depth simulator and a pricing recommendation on top of `promo_series.sql`, which merges regions into one banner-week. It never questions the ROI model or the like-for-like L52 comparison. That leaves every output it proposes resting on the flaws the others found. B adds plain-language value but does not engage with the code.

**3. What all five missed:**
- Lift counts only the promoted segment. Nobody nets out cannibalization of our own other SKUs or pack sizes, or units pulled forward from future weeks.
- ROI is shown only from the manufacturer's side. The retailer decides on promos based on its own category profit, and none of the responses brings that in.

### Review 3
**1. Strongest: C.** It is the only response that finds bugs in the code and not just weak framing, and I checked them against the repo. `promo_series.sql:6` does roll promo flags up to the banner with `bool_or`. `analytics.py:124` does find the "week after" by row position (`after = rows[-1] + 1`), so a missing week puts the dip in the wrong week. Its ROI arithmetic is correct. It also catches HC1 errors on autocorrelated weekly data, a baseline with no seasonality on the Hamburger Buns demo, and reconciliation that can't flag a stream that has always been wrong. A and E are close behind on the ROI point. E's break-even of roughly 1,500% lift checks out at about 1,560%.

**2. Biggest blind spot: D.** It builds features on top of outputs it never questions. It proposes a depth simulator and pricing recommendations fed by a lift that is diluted by the banner-level flag bug. It never asks who funds the discount, even though that assumption is what makes all 254 events fail. It leaves out the L52 missing-week problem and the positional dip bug. Adding features before fixing these gives a sceptical reviewer more to attack.

**3. What all five missed:**
- **No uncertainty on lift or ROI.** The elasticity gets a confidence interval, but the +150% lift, the −19% dip and each event's ROI are shown as exact numbers. A senior analyst will ask how noisy one event's lift is.
- **Fresh-bakery economics.** Nobody mentions stale returns or shrink under scan-based trading, or cannibalization of our own other SKUs during a promo. In bread, these drive real promo profit.

### Review 4
1. **Strongest: C.** It works through the ROI math using the code's own numbers, and it finds real bugs that look like method problems. I checked several against the repo:
   - `promo_series.sql` uses `bool_or` across regions, so a promo in one region flags the whole banner-week.
   - The "week after" is found by row position, not by date.
   - The baseline has no seasonality, which matters for the Hamburger Buns demo.
   - HC1 errors on autocorrelated weekly data give confidence intervals that are too narrow.
   - Reconciliation compares each stream to its own median, so a stream that has always been wrong never gets flagged.

   E has the clearest framing (break-even funding share), and its roughly 1,500% break-even lift checks out. But E covers fewer issues.

2. **Biggest blind spot: D.** It accepts "0 of 254 profitable" and builds a depth simulator and a list-price-cut recommendation on top of a ROI formula that makes every promo fail by construction (`promo_roi` charges the full discount on every promo unit). It never asks who funds the discount. So its "promo planner" would recommend no promos at any depth.

3. **What all five missed:** the ROI ignores cannibalization of our own other SKUs, sizes and segments during a promo. It also measures the post-promo dip over one week only (`post_promo_dip`), so pantry loading that lasts several weeks is not counted. That inflates incremental units. A finance director will ask: "Incremental to the category, or just moved from our other bread?" Fixing who funds the discount and ignoring this makes ROI look better than it is.

### Review 5
1. **Strongest: C.** It has the most specific findings, and the ones I checked against the code are correct: `bool_or` in promo_series.sql, the baseline using row position (metrics.py:52 and 58), HC1 errors on autocorrelated weekly data, the ROI arithmetic, and the share split that adds up to the loss by construction. It also raises points nobody else does: seasonality in the Hamburger Buns baseline, shipments not being used for trade cost, and the reconciliation check that compares each stream to its own median. E has the best fix for ROI (break-even funding share). A has the most actionable test plan.

2. **Biggest blind spot: D.** It treats the "0 of 254" result as something to build on. But C and E show that result is fixed by the assumptions, because break-even needs a lift of over 1,000%. D then stacks a depth simulator and pricing advice on top of it, and on top of an elasticity CI that is too narrow. It also never mentions the data-model bugs (the region rollup, missing weeks in L52/P52).

3. **What all five missed:**
   - **Cannibalization and halo across our own range.** Incremental units are measured per segment. Buns that sell extra on promo may just be taken from our other UPCs or banners. No response asks for a net-of-portfolio measure of incremental.
   - **The fix that A and C propose makes ROI worse.** Splitting events by market adds a $1,500 fee to each market's event. Nobody says whether the fee is charged per banner or per market.
   - **The dip covers only one week.** It ignores pantry loading that lasts more than one week after the promo.
