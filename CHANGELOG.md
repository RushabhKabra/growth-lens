# Changelog

All dates 2026-12-19. Synthetic demo data only.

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
