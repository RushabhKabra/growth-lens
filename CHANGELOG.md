# Changelog

All dates 2026-12-19. Synthetic demo data only.

## 0.6.0: stakeholder review (council 3)
- One promo story: a portfolio figure (all our items, all markets, latest 52 weeks) quoted the same way on the landing page, in the API, the report and the docs; the promotions page labels its one-line, one-market scope.
- Security: plain-English SQL runs on a sandboxed, read-only, file-access-off connection, and the guard rejects quoted paths and table functions. Council 3 had read a raw CSV through a quoted path.
- The reconciliation table counts each flagged week once (Lakeshore Quebec: 5, as in the log).
- Plain language: share labelled "Maple Hearth + Hearthstone", elasticity leads with a plain sentence, and the data-quality card and report say exactly what not to quote.
- Margin: opportunity upside labelled as gross sales before listing fees; the pricing page checks the price increase in margin dollars (white loaf: units −13%, margin +4%).
- Docs: DEMO_WALKTHROUGH and RESUME_BULLETS added; REPORT.md lists the three verdicts and the ranked gaps. 53 pytest and 19 Playwright tests.

## 0.5.0: council reviews 1 and 2
- Council 1 (what to build): landing page is now "This week's story", a 5-step demo path that opens on the reconciliation flag. Screens are named after the question they answer, the nav splits "Demo path" from "Also built", and five screens have a "Show the SQL" panel.
- Council 2 (metrics): promo ROI takes a funding share and reports break-even lift and break-even funding share; promos are measured per market on a full calendar; the dip covers 2 weeks; competitor-promo weeks stay out of the baseline; L52 vs P52 is like-for-like; "who took our share" uses panel switching; elasticity uses Newey-West errors.
- METRICS.md rewritten with plain-language terms, a ROI sensitivity table and a known-limits list. 43 pytest tests.

## M4: v2 features (0.4.0)
- Consumer panel page: penetration, buy rate, trips, brand switching (G).
- Growth opportunity finder: %ACV gaps × velocity × price index, ranked by $ upside (H).
- Ask in plain English: rule-based question-to-SQL, optional LLM mode, read-only guard (J).
- Power BI export: star schema in Parquet/CSV, `measures.dax`, connection guide (K).
- Tests: NLQ guard, Power BI export, Playwright flows for Ask and the Data hub.

## M3: automated weekly report (0.3.0)
- `make report` / Weekly report page: PDF (reportlab + matplotlib) and Excel (openpyxl) with headlines, charts, retailer table, promo scorecard, opportunities, data quality, and Assumptions & limitations.
- Template commentary; optional LLM rephrase that is rejected if it changes any number.
- Schedule examples for cron and launchd in `ops/`.

## M2: dashboards C–F (0.2.0)
- FastAPI service and Next.js app: Overview, Data hub, Quality & reconciliation, Sales, Share, Pricing, Promotions.
- Log-log elasticity with regular and promo price terms and 95% CIs.
- Promo events with baseline, lift, post-promo dip and ROI; promo calendar.
- Playwright tests and screenshots for every screen.

## M1: data, model, quality (0.1.0)
- Synthetic generator: 2 years × 26 UPCs × 10 banner-region markets, four source formats, planted problems and market patterns.
- Data hub mapping with saved mappings; DuckDB model with SQL in `/sql`.
- Quality rules, three-way reconciliation, discrepancy log, methods note per run.
- Metrics with hand-calculated unit tests.
