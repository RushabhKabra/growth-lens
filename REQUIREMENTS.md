# Requirements

Labels used in this repo: **[Confirmed]** = checked against a source or measured in this build. **[Assumption]** = a call we made. **[Unknown]** = could not be checked.

## Source of the duties

- [Unknown] The Indeed posting (ca.indeed.com, job key eae12ec80e6460f0) could not be fetched on 2026-12-19. The page request failed at the site, and the shell's network allowlist blocks Indeed, so the scrapling and playwright-cli fallbacks could not reach it either. The duties below come from the summary in the build brief.
- [Confirmed] Role: Growth Intelligence Analyst at a Canadian bakery CPG company in Etobicoke, Ontario (from the brief).
- [Assumption] The daily work matches a typical CPG category or insights analyst role: weekly syndicated data refresh, retailer POS portals, shipment reports in Excel, and a weekly sales review deck.

## Duty → pain → feature

| # | Duty (from the posting summary) | The analyst's pain today [Assumption] | Feature | Priority |
|---|---|---|---|---|
| 1 | Combine NielsenIQ, Numerator, retailer POS and internal sales data | Four vendors, four layouts, four calendars. Columns get re-mapped by hand in Excel every week. | **A. Data hub**: upload CSV/Excel, auto-detect the source type, map columns to one model (product, geography, retailer, week), save the mapping for next time | MVP |
| 2 | Clean and validate data | Duplicates, missing weeks and UPCs without check digits surface only when a number looks wrong in a meeting | **B. Data quality**: rule checks (nulls, duplicates, gaps, outliers, UPC/SKU matching, units vs cases) with documented auto-fixes | MVP |
| 3 | Investigate discrepancies | "POS says down 40%, shipments say flat": the analyst lines up three files by hand | **B. Reconciliation**: weekly POS vs syndicated vs shipments by banner and region, flags, drill-down chart, discrepancy log | MVP |
| 4 | Document methods | Methods live in someone's head or an old email | **B. Methods note**: written automatically on every pipeline run (sources, rules, findings, limits) | MVP |
| 5 | Analyze sales | Pivot tables rebuilt each week for $, units, YoY and "what drove the change" | **C. Sales performance**: $, units, YoY and contribution to change by brand, retailer, region, segment, product | MVP |
| 6 | Analyze market share | Share math by hand; "who took our share" argued from gut feel | **D. Market share**: share trend, gainers and losers, share loss attributed to gainers | MVP |
| 7 | Analyze pricing | Price gaps tracked in a separate sheet; elasticity quoted from an old study | **E. Pricing**: regular price trend, price index vs each competitor, log-log elasticity with a 95% CI | v2 (built; Q&A) |
| 8 | Analyze promotions | Lift eyeballed from a chart; ROI rarely computed; post-promo dip ignored | **F. Promotions**: baseline, incremental, lift, post-promo dip, ROI per event, promo calendar | MVP |
| 9 | Analyze consumer trends | Panel reports read as PDFs, not tied to sales | **G. Consumer panel**: penetration, buy rate, trips, brand switching | v2 |
| 10 | Find growth opportunities | Distribution gaps found ad hoc, not ranked by value | **H. Opportunity finder**: SKU × retailer-region gaps ranked by estimated annual $ upside | v2 |
| 11 | Build dashboards, recurring reports, automated processes | The Monday report is a manual copy-paste of 30 charts | **I. Automated weekly report**: one click or a schedule makes PDF + Excel, with a required Assumptions & limitations section | MVP |
| 12 | Present findings with assumptions and limits | Caveats get dropped between analysis and slide | Assumptions printed on every page that uses them, in the report, and in each methods note | MVP (built into B, F, I) |
| 13 | Answer ad hoc questions fast (SQL) | A sales lead's quick question means writing SQL by hand | **J. Ask in plain English**: question → read-only SQL over DuckDB, SQL always shown and editable | MVP (Council 1) |
| 14 | Power BI and Excel | Analysis done in Python has to be rebuilt in Power BI | **K. Power BI export**: star schema (Parquet/CSV), DAX measures, a connection guide | v2 |
| 15 | Statistics | Elasticity and baselines need defensible methods | Statistical methods documented in METRICS.md and unit-tested against hand-calculated fixtures | MVP |

## MVP after Council 1

[Confirmed] Council 1 (council/01-what-to-build.md) cut the demo to one storyline: reconciliation (B), then sales and share (C, D), promotions (F), the Monday report (I) and a plain-English question with its SQL (J). Data hub (A) stays MVP because it feeds B. Pricing (E), panel (G), opportunities (H) and the Power BI export (K) stay built for questions but are v2 for the demo.

## Non-functional requirements

- Synthetic data only, labelled on every screen and in every output. [Confirmed: banner on every page, tested in e2e]
- Fictional brands, retailers and company. No real names or logos. [Confirmed]
- No secrets in code; `.env.example` only. [Confirmed]
- One command to run: `make dev`. [Confirmed on Linux; see REPORT.md for the Mac check]
- Canadian spelling in prose. [Assumption: Canadian Oxford conventions: colour, centre, labelled, modelling, with -ize endings]
