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
| F. Promotions per market: seasonal baseline (competitor and sibling promos excluded), lift and ROI with rough ranges, tuned post-promo dip, ROI, break-even lift, break-even funding share, portfolio summary, calendar | [Confirmed] |
| G. Consumer panel | [Confirmed] |
| H. Opportunity finder, ranked by year-1 net margin after retailer margin and a listing fee | [Confirmed] |
| I. Weekly report, PDF + Excel, Assumptions & limitations | [Confirmed] |
| J. Ask in plain English, SQL shown, sandboxed read-only | [Confirmed] rule-based; LLM mode written but [Unknown] untested with a live key |
| K. Power BI export, DAX, guide | [Confirmed] files produced; [Unknown] not opened in Power BI Desktop |
| Monday routine: `make weekly`, inbox folder, feed freshness, issue register (new, recurring, acknowledged, resolved, owner), "since the last report" | [Confirmed] |
| Finance: trade-spend P&L by segment and market, assumptions editable on screen, saving at break-even funding | [Confirmed] |
| Sales and growth: talking points per retailer, sales edition PDF, premium page, growth step and listing tile on the landing page | [Confirmed] |
| Hosting basics: API key, per-person accounts with roles (viewer, analyst, admin), upload cap and expiry, audit log under each person's name, Dockerfiles, docker-compose, CI | [Confirmed] locally; [Unknown] Docker images built only in CI |
| Guided 6-step demo path, "Show the SQL" panels, a 1-minute recorded run-through (`docs/demo/demo-path.webm`) | [Confirmed] |
| README, CASE_STUDY, DEMO_WALKTHROUGH, RESUME_BULLETS, REQUIREMENTS, DECISIONS, METRICS, CHANGELOG, 3 council transcripts | [Confirmed] |
| Deploy config (Render free plan) | [Confirmed] `render.yaml` written, **not deployed** |

## What works (tested)

- [Confirmed] `pytest`: 108 passed. Metrics against hand calculations, including the break-even formulas; every planted data problem; like-for-like L52; promos per market; the SQL sandbox and the quoted-path exploit; the one-promo-story check between report and API; the price-margin check; the API key, login, upload cap and audit log; the weekly run end to end; what-if assumptions, the trade-spend P&L adding up, opportunity net margin, the lift range, talking points and the sales edition PDF; the holiday calendar rules for 2027 and later, weekly weather against normal, recovery of the planted holiday and weather effects, and the seasonal baseline beating the plain one on summer buns; own and competitor switching recovered against what the generator planted; the retailer's P&L and net ROI by hand; tuning that never sees its test weeks and finds the planted one-week dip; and a plan that respects its caps and leaves both sides ahead; a feed that has always been off, with its missing stores; Power BI promo totals that match the app; ROI and portfolio ranges that bracket their point values; a shared baseline bias measured on held-out weeks that adds up across events; and sign-in: hashed passwords, roles on every route, forged and expired sessions refused, instant role changes, lockout after failed attempts, and actions logged under the signed-in name.
- [Confirmed] Playwright: 31 passed. All 17 screens load with the synthetic-data banner and no browser errors, plus the key flows, including a what-if that turns the trade-spend net positive and back, the planning calendar for 2031 and Quebec, the seasonal-baseline switch, the promo planner, and the switching and retailer tiles. Screenshots in `docs/screenshots/`.
- [Confirmed] `next build` and `tsc --noEmit` pass.

## The three council verdicts

Full transcripts in `council/`; what I accepted and rejected is in DECISIONS.md §1a–1c.

1. **What to build** (01): keep the web app and stack; cut the demo to one storyline (reconciliation → share → promotions → report → a question with its SQL); show the SQL; host it with a recorded fallback. Done, except hosting, which needs your approval.
2. **Metrics** (02): "no promo ever pays back" came from the settings, not the data. Fixed with a funding share and break-even values, per-market promos on a real calendar, a 2-week dip, competitor promos kept out of the baseline, a like-for-like L52, panel-based share loss and Newey-West errors. All 8 ranked fixes done.
3. **Stakeholder review** (03): the growth lead would adopt it, the analyst would pilot it, and finance, the engineer and sales would not yet. All five ranked fixes done: one promo story, the SQL bypass closed, the 10-vs-5 mismatch, plain language, and margin honesty. The margin check changed a conclusion: the white-loaf price increase paid in margin, so the "hold price" advice is gone.

## Known gaps

Council 3's ranked items 1–5 are built (DECISIONS.md §1d), so are the seasonal baseline with holidays and weather (§1e), and cannibalization, the retailer's view, self-tuning and the promo planner (§1f), real weather with ranges on ROI (§1h), a shared baseline bias in those ranges (§1h.5), and per-person sign-in (§1i). What's left, ranked:

1. **Multi-week lift and real promo data.** The planner's best events are three weeks long, but our history only has single-week promos, so it assumes the lift holds each week. Switching is measured on the demo data, where it was planted. Both need real promotions: dunnhumby's Breakfast at the Frat has feature, display and price-reduction flags. Download it yourself from dunnhumby's Source Files page (check their terms first) and I can fit it.
2. **Traffic and cross-category effects.** The retailer's side counts switching inside our three groups; it can't see shoppers a promotion brings into the store or pulls from other aisles.
3. **Single sign-on.** Per-person accounts and roles are built; signing in through an organisation's own provider (Microsoft Entra ID or Google Workspace) isn't, and needs an app registration on their side.
- [Unknown] The Indeed posting still couldn't be fetched; requirements come from the brief's summary.
- [Assumption] last30days wasn't run (it needs API keys on your Mac); dated web searches were used instead.

## Where it was built

- [Confirmed] Built and tested in a Linux workspace (Python 3.13, Node 22, Chrome). Your skills folder was read through the desktop app, read only; your global config (configure-ecc) was not touched.
- [Unknown] Not yet run on your Mac. `make setup && make dev` should work with Homebrew Python 3.11+ and Node 18.18+.
- [Confirmed] GitHub (RushabhKabra/growth-lens) has everything up to 0.8. The 0.9 work (cannibalization, the retailer's view, tuning, the planner and the ponytail pass) is local, not pushed yet.

## Next steps

1. Run `make setup && make dev` on your Mac and rehearse `docs/DEMO_WALKTHROUGH.md` with a timer (the growth step adds 20 seconds; the report and question steps are shorter to fit).
2. Push the local commits to GitHub when you're ready (needs your go-ahead).
3. Deploy to the free host only with `GL_API_KEY` and `GL_BASIC_AUTH` set (needs your go-ahead).
4. Run `make weather` on your Mac so the weather figures are real, then rehearse the calendar page.
5. Next build: fit the switching and multi-week lift on real promotions, once a dataset with promo flags is in hand.
6. Headline for the team: the planner shows that most of this year's promotions cost both sides money, and names the few that would pay for both.
