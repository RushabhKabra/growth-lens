# Changelog

All dates 2026-12-19. Synthetic demo data only.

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
