# Design: own-item cannibalization, the retailer's view, self-tuning and a promo planner

_Date: 2026-12-20. Approved by Rushabh in chat ("Yeah go ahead") on the outline below. Labels: [Decided] = agreed in chat, [My call] = a builder decision made without asking, [Assumption] = a modelling choice to state on screen, [Unknown] = can't be settled with the data we have._

## Intent

Two gaps are still open after 0.8: lift doesn't net out sales taken from our own other items, and promotions are judged only from our side. Rushabh also wants the app "trained to give the most optimal result", read as both: the most accurate numbers, then the best decisions built on them [Decided: option (c)]. Afterwards, the ponytail skill simplifies the code without changing behaviour [Decided].

Who it's for: the interview demo and the Growth Intelligence Analyst's real job, where a promo is only "good" if it earns margin for us after cannibalization and the retailer agrees to run it.

## Goals

1. Each promo event shows three volumes: gross lift, net of our own items, and what the retailer's whole category gained.
2. Each promo event shows the retailer's money: their gain or loss, and the funding share at which they break even. Between that share and ours sits the range both sides accept.
3. `make tune` picks the model settings from the data, by out-of-sample tests, and writes them where the app reads them. It must work on real data, which has no "truth" to compare with.
4. A planner lists next year's best promotion slots per item and market: week, discount, the funding range both sides accept, and expected margin for us and for the retailer.

## Non-goals

- No full demand system (no cross-elasticity matrix for every pair of items). [My call]
- No optimiser over shelf prices or listings; promotions only.
- No new dependency for optimisation: the search space is small enough to enumerate. [My call]

## Anti-goals (would make it a failure even if it runs)

- A cannibalization or retailer number the tool can't show the working for.
- Tuning that "wins" by leaking the test weeks into the fit.
- A planner that recommends promotions the retailer would lose money on, or that ignores the post-promo dip.
- Demo numbers that silently change: every number the docs quote is refreshed and the change is logged.

## Constraints and findings that shape it

- In the demo data each segment has one of our items, except Multigrain (Maple Hearth and Hearthstone). Our items never pull sales from each other across segments, so own-item cannibalization would measure about zero. **The generator must plant it** with a known size so recovery can be tested. [Decided]
- The generator already plants switching between brands in a segment: each other item loses 8% while one is on promo. The seasonal model measures it (−8.4% for buns). That is the volume the retailer's category doesn't gain.
- Promo money is defined once in `analytics.add_roi`: unit margin to us = shelf price × (1 − retailer margin) × our gross margin; we fund share f of the shelf discount d on every promo unit, plus a fixed fee.

## Approaches considered

**Cannibalization of our own items**
- A. Event by event: compare each sibling item's units with its seasonal baseline during the event. Direct, but very noisy per event.
- B. Pooled rate: regress siblings' losses on the promoted item's extra units across all events, giving a rate per segment pair with a confidence range; apply it to each event. Stable and explainable. **Picked**, with A kept as the per-event check behind it. [My call]
- C. Calibrate on an outside dataset (dunnhumby). Not reachable here; stays a next step.

**Retailer view**
- A. Per-event retailer P&L from the same volumes and margin assumptions (below). **Picked**: it reuses what exists and is checkable by hand.
- B. A category profit model with store traffic. Needs data we don't have.

**"Most optimal"**
- A. Tune settings by out-of-sample error on ordinary weeks (works on real data). **Picked, first.**
- B. Planner that enumerates weeks × depths × funding and picks the best win-win slots. **Picked, second**, built on A.
- C. A machine-learning forecaster (gradient boosting). Rejected: less explainable in an interview, and two years of weekly data is too little to beat a well-specified model. [My call]

## The design

### 1. Plant own-item switching in the demo data
Sibling groups of our items: buns (Hamburger, Hot Dog), loaves (White, Whole Wheat, Multigrain, including Hearthstone Multigrain), breakfast (Bagels, English Muffins). When one of our items is on promo in a market, **20% of its extra units** come out of our other items in its group that market and week, split by their normal size. Sourdough and Ancient Grains have no own sibling. [Assumption, stated in the generator] The true rate goes into `_generator_truth.json` for tests.

### 2. Measure it
For every event of our items: incremental units I (seasonal baseline, as now). For each own sibling j in the same market, loss L_j = baseline_j − units_j over the event weeks, skipping weeks where j is itself on promo. Rate per group = slope of ΣL on I through the origin, errors clustered by market. Event net incremental = I × (1 − rate). Same for competitors in the same segment: the "switching rate" per segment. Shown with ranges.

### 3. The retailer's P&L per event
With p = shelf price, r = retailer margin, d = discount per unit, U = promo units, I = incremental, D = dip units, S = units switched from other items in the category (ours and competitors', priced at their own shelf prices p_j):

    retailer gain = (I − D)·p·r − Σ S_j·p_j·r − U·(1 − f)·d
    retailer break-even funding f_ret = 1 − [(I − D)·p·r − Σ S_j·p_j·r] / (U·d)

Our margin uses net incremental: (I·(1 − own rate) − D)·m − spend. Our break-even funding f_us comes from that. **Both sides gain when f_ret ≤ f ≤ f_us.** Events show the range, or "no funding share works for both".

### 4. `make tune`
- Baseline window and Fourier terms: score each candidate by how well the baseline predicts **held-out clean weeks** (the last 26 weeks; the seasonal model is refitted on earlier weeks only for this test). Pick the lowest error; ties go to the simpler setting. [My call]
- Post-promo weeks: the number of weeks after a promo whose average shortfall against baseline is significantly below zero (one-sided, 5%), capped at 4.
- Warm-season threshold for weather: pick by out-of-sample error as above.
- Writes `config/tuned.json` (committed, so the demo is reproducible) with each setting, the error of every candidate and the date; `config.py` reads it when present. A tuning section in METRICS.md shows the table.
- Check on demo data: the tuned settings must not make lift error against generator truth worse.

### 5. The planner, `/planner` page and `make plan`
For each of our item × market pairs and each week of the plan year (default 2027):
- Expected baseline = recent deseasonalised level × the seasonal index for that week (calendar holidays; normal weather).
- Lift at discount d from a fitted promo response per segment: log(1 + lift) = a + b·log(1 − d), from past events. Depths 15%–35% in 5-point steps.
- Our margin and the retailer's gain as in section 3, with the funding share set to the middle of the both-sides range (shown as a range).
- Rules: at most N promo weeks per item and market per year (default 6, as today's cadence), at least 4 weeks apart, never in a week where a slot loses money for either side.
- Greedy pick of the best slots by joint gain, then the list: week, holiday if any, discount, funding range, expected extra units, our margin, the retailer's gain. It compares the total with this year's actual promotions.
- [Assumption] Competitors' promotions and weather are unknown in advance: the plan assumes none and normal weather, and says so.

### 6. Ponytail pass (after 1–5 pass their tests)
Run on the whole codebase at the "full" level: remove dead code, duplicate helpers and unused options; keep behaviour, validation and tests. Every test must still pass, with the same numbers.

## What's left to the builder
Exact UI layout (follow the existing pages), names of helpers, and test fixtures.

## Builder check
The skill asks for a fresh reviewer to read this first. I read it as that builder myself rather than start a separate agent. The questions it raised are settled above as [My call] items. None needed Rushabh.
