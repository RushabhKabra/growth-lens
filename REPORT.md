# Build report

_2026-12-20. Synthetic demo data only. Labels: **[Confirmed]** = run and checked in this build, **[Assumption]**, **[Unknown]**._

## What's built

| Area | Status |
|---|---|
| Synthetic data: 4 source formats, 2 years weekly, planted problems and market patterns, listed in `growthlens/generate.py` | [Confirmed] |
| A. Data hub: upload, auto-detect, map, saved mappings | [Confirmed] |
| B. Quality rules, three-way reconciliation, drill-down, discrepancy log, methods note per run, "don't quote" list | [Confirmed] every planted problem detected |
| C. Sales performance (like-for-like) | [Confirmed] |
| D. Market share, gainers and losers, where lost volume went (panel switching) | [Confirmed] |
| E. Pricing: price trend, price index, elasticity with Newey-West CI, price change in margin dollars | [Confirmed] |
| F. Promotions per market: baseline (competitor promos excluded), lift, 2-week dip, ROI, break-even lift, break-even funding share, portfolio summary, calendar | [Confirmed] |
| G. Consumer panel | [Confirmed] |
| H. Opportunity finder (gross sales, before listing fees) | [Confirmed] |
| I. Weekly report, PDF + Excel, Assumptions & limitations | [Confirmed] |
| J. Ask in plain English, SQL shown, sandboxed read-only | [Confirmed] rule-based; LLM mode written but [Unknown] untested with a live key |
| K. Power BI export, DAX, guide | [Confirmed] files produced; [Unknown] not opened in Power BI Desktop |
| Guided 5-step demo path, "Show the SQL" panels, a 47-second recorded run-through (`docs/demo/demo-path.webm`) | [Confirmed] |
| README, CASE_STUDY, DEMO_WALKTHROUGH, RESUME_BULLETS, REQUIREMENTS, DECISIONS, METRICS, CHANGELOG, 3 council transcripts | [Confirmed] |
| Deploy config (Render free plan) | [Confirmed] `render.yaml` written, **not deployed** |

## What works (tested)

- [Confirmed] `pytest`: 53 passed. Metrics against hand calculations, including the break-even formulas; every planted data problem; like-for-like L52; promos per market; the SQL sandbox and the quoted-path exploit; the one-promo-story check between report and API; the price-margin check.
- [Confirmed] Playwright: 19 passed. All 12 screens load with the synthetic-data banner and no browser errors, plus the key flows. Screenshots in `docs/screenshots/`.
- [Confirmed] `next build` and `tsc --noEmit` pass.

## The three council verdicts

Full transcripts in `council/`; what I accepted and rejected is in DECISIONS.md §1a–1c.

1. **What to build** (01): keep the web app and stack; cut the demo to one storyline (reconciliation → share → promotions → report → a question with its SQL); show the SQL; host it with a recorded fallback. Done, except hosting, which needs your approval.
2. **Metrics** (02): "no promo ever pays back" came from the settings, not the data. Fixed with a funding share and break-even values, per-market promos on a real calendar, a 2-week dip, competitor promos kept out of the baseline, a like-for-like L52, panel-based share loss and Newey-West errors. All 8 ranked fixes done.
3. **Stakeholder review** (03): the growth lead would adopt it, the analyst would pilot it, and finance, the engineer and sales would not yet. All five ranked fixes done: one promo story, the SQL bypass closed, the 10-vs-5 mismatch, plain language, and margin honesty. The margin check changed a conclusion: the white-loaf price increase paid in margin, so the "hold price" advice is gone.

## Known gaps (Council 3 items not done, ranked)

1. **Run it every Monday:** `make weekly` with an inbox folder, a feed-freshness panel (last week loaded and arrival date per source), and a discrepancy log that remembers issues (new, recurring, acknowledged, owner). This is the senior analyst's case for weekly use.
2. **Hosting basics:** authentication (an API key at minimum), upload size caps and clean-up, an audit log of loads and exports, a Dockerfile and CI. Needed before anything is deployed, even to the free host.
3. **Finance views:** a portfolio trade-spend P&L page, assumptions editable on screen, and opportunity upside in margin after listing fees.
4. **Sales views:** a talking-points page by retailer, and a sales version of the report without SQL.
5. **Growth framing:** a Hearthstone (premium) growth step and a listing-upside tile on the landing page, once the upside is in margin terms.
6. **Method limits** (METRICS.md): no seasonality in the promo baseline, no cannibalization, manufacturer view only, no error bar on a single event's lift, reconciliation against each stream's own median.
- [Unknown] The Indeed posting still couldn't be fetched; requirements come from the brief's summary.
- [Assumption] last30days wasn't run (it needs API keys on your Mac); dated web searches were used instead.

## Where it was built

- [Confirmed] Built and tested in a Linux workspace (Python 3.13, Node 22, Chrome). Your skills folder was read through the desktop app, read only; your global config (configure-ecc) was not touched.
- [Unknown] Not yet run on your Mac. `make setup && make dev` should work with Homebrew Python 3.11+ and Node 18.18+.
- [Confirmed] Commits are local. The previous version is on GitHub (RushabhKabra/growth-lens); this round is not pushed yet.

## Next steps

1. Run `make setup && make dev` on your Mac and rehearse `docs/DEMO_WALKTHROUGH.md` with a timer.
2. Push this round to GitHub when you're ready (needs your go-ahead).
3. Deploy to the free host only after gap 2 (an API key and upload caps).
4. Build gap 1 (`make weekly`, freshness panel, remembered issues) next. It answers the most common "would I use this every week?" question.
