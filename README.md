# Growth Lens

A working tool for a Growth Intelligence Analyst at a Canadian bakery company. It loads syndicated, panel, retailer POS and shipment files, checks them against each other, and turns them into the weekly answers sales teams ask for: how we're doing, who's taking share, whether the price increase hurt, which promotions pay, and where the next listing is worth the most.

> **All data is synthetic.** The company (Maple Hearth Bakeries), brands, retailers and numbers are invented. The source files copy the *layout* of NielsenIQ, Numerator, retailer POS and shipment extracts; none of them are real data. Every screen and every report says so.

![Overview](docs/screenshots/overview.png)

## Why

[Assumption] Most of an analyst's week goes into the same steps: reformatting four vendors' files, finding out why POS disagrees with shipments, rebuilding the Monday charts, and re-explaining the caveats. Growth Lens automates those steps and leaves time for the analysis. Each feature maps to a duty in the job posting (see [REQUIREMENTS.md](REQUIREMENTS.md)).

## What it does

| | Feature | Where |
|---|---|---|
| A | Data hub: upload CSV/Excel, auto-detect the source, map columns to one model, save the mapping | `/hub` |
| B | Data quality and reconciliation: rule checks, POS vs syndicated vs shipments, drill-down, discrepancy log, a methods note written on every run | `/quality` |
| C | Sales performance: $, units, YoY and contribution to change by brand, retailer, region, segment, product | `/sales` |
| D | Market share: trend, gainers and losers, who took our share | `/share` |
| E | Pricing: regular price trend, price index vs competitors, elasticity with a 95% confidence interval | `/pricing` |
| F | Promotions: baseline, incremental, lift, post-promo dip, ROI, promo calendar | `/promotions` |
| G | Consumer panel: penetration, buy rate, trips, brand switching (v2) | `/panel` |
| H | Growth opportunities: SKU × retailer gaps ranked by $ upside (v2) | `/opportunities` |
| I | Weekly report: PDF + Excel in one click or on a schedule, with an Assumptions & limitations section | `/reports`, `make report` |
| J | Ask in plain English: the question becomes read-only SQL, shown and editable (v2) | `/ask` |
| K | Power BI export: star schema in Parquet/CSV, DAX measures, a connection guide (v2) | `/exports`, `make powerbi` |

## What it found in the demo data

These are the planted patterns, recovered by the tool (week ending 2026-12-12, latest 52 weeks vs prior 52):

- Our sales fell 5.5% while the category was flat (−0.4%). Our dollar share dropped 2.0 points to 36.7%.
- Private label gained 2.8 points to 16.2%. Panel switching sends 47% of Maple Hearth's lost volume to it.
- Maple Hearth white loaf has a regular-price elasticity of −1.31 (95% CI −1.69 to −0.92). The 7% list price increase in March cost volume.
- Premium lines grew: Hearthstone sourdough +11%, ancient grains +12%.
- Promotions lift units a lot (about +150% on average) but none of the 254 events in the last year paid back under the stated margin assumptions.
- The top distribution gap is English Muffins at ValuMax (26% ACV vs a 93% target), worth about $52K a year.
- Every planted data problem was caught: 2 missing syndicated weeks, 1 missing POS week, a duplicated POS week, 11-digit UPCs, an unknown SKU code, cases keyed as units, a fat-finger quantity, and 5 weeks of POS missing 6 stores.

The full story is in [docs/CASE_STUDY.md](docs/CASE_STUDY.md).

## Run it

Needs Python 3.11+ and Node 18.18+ (on a Mac: `brew install python node`).

```bash
make setup    # once: Python venv, npm packages, Playwright's Chromium
make dev      # builds the demo data and the model, then starts the API (:8000) and the web app (:3000)
```

Open http://localhost:3000. The API docs are at http://localhost:8000/docs.

Other commands:

```bash
make test     # pytest: metrics, planted-issue detection, SQL guard, API, report (35 tests)
make e2e      # Playwright: every screen and the key flows (18 tests), refreshes docs/screenshots
make report   # this week's PDF + Excel into reports/<week>/
make powerbi  # star schema + measures.dax into exports/powerbi/
```

To schedule the report, see `ops/crontab.example` or `ops/com.growthlens.weeklyreport.plist` (launchd).

## How it works

![Architecture](docs/architecture.svg)

![Data flow](docs/data-flow.svg)

- **Data**: `growthlens/generate.py` builds one "true" weekly sales cube, then writes it four ways with planted problems and market patterns.
- **Model**: `growthlens/mapping.py` maps any file to canonical columns. `growthlens/pipeline.py` stages it into DuckDB and runs the SQL in `sql/` (macros, dimensions, cleaning rules, views). Each cleaning rule leaves a flag column, so nothing changes silently.
- **Checks**: `growthlens/quality.py` runs the rules, reconciles the three sales sources, logs issues, and writes a methods note to `data/runs/`.
- **Analysis**: `sql/analytics/*.sql` does the aggregation. `growthlens/metrics.py` holds the formulas and is unit-tested against hand calculations ([METRICS.md](METRICS.md)).
- **Outputs**: FastAPI (`api/main.py`) serves the Next.js app (`web/`). `report.py`, `powerbi.py` and `nlq.py` produce the report, the export and the plain-English answers.

## Screens

| | |
|---|---|
| ![Quality](docs/screenshots/quality.png) | ![Promotions](docs/screenshots/promotions.png) |
| ![Pricing](docs/screenshots/pricing.png) | ![Market share](docs/screenshots/share.png) |
| ![Opportunities](docs/screenshots/opportunities.png) | ![Ask](docs/screenshots/ask-answered.png) |

## Limits

- [Assumption] Synthetic data is cleaner than real data in ways that matter: one calendar, one product master, known truth.
- [Assumption] Promo ROI and opportunity $ depend on margin and target assumptions in `growthlens/config.py`. They're printed wherever they're used.
- [Unknown] The Indeed posting could not be fetched; the requirements come from its summary.
- Not deployed. `render.yaml` is ready for Render's free plan.

More: [DECISIONS.md](DECISIONS.md), [REPORT.md](REPORT.md), [docs/INTERVIEW_WALKTHROUGH.md](docs/INTERVIEW_WALKTHROUGH.md), [docs/POWERBI_GUIDE.md](docs/POWERBI_GUIDE.md).
