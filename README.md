# Growth Lens

A working tool for a Growth Intelligence Analyst at a Canadian bakery company. It loads syndicated, panel, retailer POS and shipment files, checks them against each other, and turns them into the weekly answers sales teams ask for: how we're doing, who's taking share, whether the price increase hurt, which promotions pay, and where the next listing is worth the most.

> **All data is synthetic.** The company (Maple Hearth Bakeries), brands, retailers and numbers are invented. The source files copy the *layout* of NielsenIQ, Numerator, retailer POS and shipment extracts; none of them are real data. Every screen and every report says so. You can also run it on [a real company's data](docs/REAL_DATA.md), kept apart from the demo.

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
| F | Promotions: baseline, incremental, lift, 2-week post-promo dip, ROI, break-even lift and funding share, promo calendar | `/promotions` |
| G | Consumer panel: penetration, buy rate, trips, brand switching (v2) | `/panel` |
| H | Growth opportunities: SKU × retailer gaps ranked by year-1 net margin after the retailer's margin and a listing fee (v2) | `/opportunities` |
| I | Weekly report: PDF + Excel in one click or on a schedule, with an Assumptions & limitations section | `/reports`, `make report` |
| J | Ask in plain English: the question becomes read-only SQL, shown and editable, or is answered from the page that works it out (v2) | `/ask` |
| | Dashboards outside the app: open-source Evidence pages built from the same export, and a Tableau Public guide for Mac | `bi/evidence`, `make bi`, docs/TABLEAU_GUIDE.md |
| K | Power BI export: star schema in Parquet/CSV, DAX measures, a connection guide; also the app's results (promo events with switching and the retailer's side, the plan, data quality, holidays, weather), so reports match the app | `/exports`, `make powerbi` |
| | Trade-spend P&L for all promotions by segment and market, with the margin and funding assumptions editable on screen | `/trade-spend` |
| | Premium (Hearthstone) growth by segment next to how widely it is stocked | `/premium` |
| | Promo planner: next year's events where both we and the retailer gain, the funding share that splits the gain, and the fee each product line would need | `/planner`, `make plan` |
| | Cannibalization and the retailer's view on every promo: lift net of our own items, what the retailer's category gained, and the funding range both sides accept | `/promotions`, `/trade-spend` |
| | Self-tuning: baseline window, trend, season detail, weather threshold and dip length chosen on held-out weeks | `make tune`, `config/tuned.json` |
| | Planning calendar of holiday weeks for any year to 2035 by region, what each holiday and each °C is worth per segment, and weather against normal with a live forecast | `/calendar`, `make weather` |
| | Talking points per retailer in plain sentences, also sent as a sales edition PDF with the Monday report | `/talking-points` |
| | KPI alerts: rules on our sales, share, price index and promotion results by retailer and segment, against the same weeks a year ago; new, ongoing, acknowledged and cleared across weeks; on the landing page and in the Monday report. Thresholds in `config/alert_rules.json` | `/alerts`, `python -m growthlens.alerts` |
| | Sales forecast: the next 13 weeks for our brands or the category, in total or by retailer, region or segment, from trend, season, holiday weeks and last year's promotion weeks. Ranges come from a backtest from 13 past starting points (about 80% of past weeks fell inside), scored against "same week last year". Also on Home | `/forecast`, `python -m growthlens.forecast` |
| | Assortment review: every item at a retailer ranked by sales per point of distribution, the way buyers cut the shelf. Our items at risk get a call (defend or watch), the yearly cost of a cut after what our other items keep, the one to offer if the buyer asks, and the weak competitor items worth arguing against | `/assortment` |
| | Stores: every store of the retailers that send store POS, with our sales, like-for-like change, a size index (does it sell what its size predicts?), its rank among peers, the items it carries and is missing (with what each would be worth there), and its out-of-stocks. Each store gets a short list of reasons | `/stores` |
| | Availability: possible out-of-stocks from store POS (an item that stopped selling in a store that kept selling everything else, judged against the retailer's other stores that week), with the sales each one cost, what is out now, repeat problems, and an alert rule. Store gaps in the feed stay on Data health | `/availability` |
| | Product tags: your own labels on products (better-for-you, breakfast, new this year), set on one page and kept outside the model so a rebuild never wipes them. Every tag filters Sales, Market share, Forecast, Availability, Assortment review and Trade spend; Sales also breaks down by tag, and the Assistant and the MCP tools know tag names ("breakfast sales by retailer") | `/products` |
| | Buyer deck: 9 slides for one retailer's buyer (where we stand, category share, the next 13 weeks, segments, what our promotions earned the retailer, listing gaps, why our slower items earn their space, and up to three asks), with editable charts and speaker notes. Opens in Keynote and PowerPoint. Buyer-safe numbers only: our margins, promotion ROI and funding never go in the file | `/talking-points`, `python -m growthlens.deck` |
| | Monday routine: an inbox folder, feed freshness per source, and an issue register that remembers new, recurring, acknowledged and resolved issues | `/quality`, `make weekly` |
| | Per-person sign-in for a shared deploy: accounts with viewer, analyst and admin roles, checked on every API call, with the audit log under each person's name (off for local use) | `/login`, `python -m growthlens.auth` |

## The 5-minute demo

The app opens on **Home**: headline numbers, the sales trend, firing alerts, retailers, share movers, promotions, growth gaps and data health, with every module in a grouped sidebar (Monitor, Performance, Promotions, Growth, Share). The demo script and ten stakeholder questions are in [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md); it predates the redesign, so its page names are the old question-style titles. `docs/demo/demo-path.webm` is a silent 1-minute run-through to fall back on.

1. Why don't the numbers agree? (reconciliation and the methods note)
2. Who is taking our share?
3. Which promotions pay back?
4. Where do we grow? (premium, and the listing upside in net margin)
5. The Monday report, as PDF and Excel
6. A plain-English question, with its SQL shown

## What it found in the demo data

These are the planted patterns, recovered by the tool (week ending 2026-12-12, latest 52 weeks vs prior 52, like-for-like):

- Our sales fell 5.5% while the category was flat (−0.5%). Our dollar share dropped 1.9 points to 35.7%.
- Private label gained 2.8 points to 16.5%. In the panel, 47% of Maple Hearth's lost volume went to it.
- Maple Hearth white loaf loses about 1.2% of units for each 1% on the shelf price (elasticity −1.18, 95% CI −1.58 to −0.77). The March increase cost 12% of regular-week units but still raised our margin about 5%, under the stated cost assumptions.
- Premium lines grew: Hearthstone ancient grains +12% and sourdough +11% like-for-like.
- Promotions lift units by about 140%, but about a fifth of that comes out of our own other items and a twentieth from competitors' items in the same aisle. Net of our own items, the median lift is about 118%.
- None of the 640 promotions in the latest 52 weeks paid back for us at 50% funding: trade spend of $657K bought $365K of extra margin (net −$292K; rough 95% range −$299K to −$286K). The retailer lost too, $146K in category margin after its share of the discount. Together, all 640 events lost value for both sides: about $439K. Allowing for noise in each lift, 11 events could have paid back for us.
- The planner's answer for 2027: 30 three-week events, mostly Hearthstone sourdough and ancient grains, plus bagels and one on hamburger buns, are the only ones that leave both sides ahead; everything else runs at regular price. Other mainstream lines would need the per-event fee to fall from $250 to about $144 (hot dog buns) or $107 (English muffins, whole wheat); white loaf doesn't work at any fee.
- The top distribution gap is English Muffins at ValuMax (26% ACV vs a 93% target), worth about $44K a year in retail sales, or about $10K of year-1 net margin to us after the retailer's margin and a $2,000 listing fee. The top 25 gaps add up to about $50K of year-1 net margin; 20 of them are positive.
- Holidays and weather: buns sell about 19–29% more on summer long weekends and 2.6% more per °C above normal (real Open-Meteo weather since 0.12); loaves dip about 11% at Christmas and New Year. The promo baseline expects those weeks, which cut the error on summer bun lifts from about 45 points to 13.
- Every planted data problem was caught: 2 missing syndicated weeks, 1 missing POS week, a duplicated POS week, 11-digit UPCs, an unknown SKU code, cases keyed as units, a fat-finger quantity, 5 weeks of POS missing 6 stores, and a POS feed that has never sent three of its stores (11% low in every week, so only a check against the other feeds can see it).
- Out-of-stocks: all 38 planted store-item weeks (16 outages, including one still out and one store that ran out three times) were found with no false alarms, and none of the feed gaps were mistaken for empty shelves.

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
make test     # pytest: metrics, planted-issue detection, SQL guard, security, API, report (499 tests)
make e2e      # Playwright: all 17 screens and the key flows (65 tests), refreshes docs/screenshots
make weather  # fetch real weather history from Open-Meteo, then regenerate and rebuild (needs internet)
make tune     # choose model settings on held-out weeks, write config/tuned.json (~1 min)
make plan     # next year's promo plan into exports/promo_plan_2027.csv
make bi       # Evidence dashboards (open source, SQL + Markdown) into bi/evidence/build/
make calibrate # re-run the M5 (Walmart) calibration: downloads the public data, ~50 MB
make frat FRAT=~/Downloads/frat  # fit multi-week lift and store traffic on dunnhumby's Breakfast at the Frat (you download it; see docs/PROMO_CALIBRATION.md)
make weekly   # Monday routine: sort data/inbox, rebuild, write the report with "since the last report"
make backup   # back up what can't be rebuilt into GL_BACKUP_DIR, and test that it restores
make watch    # say if the Monday report, the last load or the backup didn't happen
make report   # this week's PDF, Excel and sales edition into reports/<week>/
make powerbi  # star schema + measures.dax into exports/powerbi/
```

To lock it down before hosting, set `GL_API_KEY` (the API then needs an `x-api-key` header, which the web server adds) and turn on per-person sign-in: `GL_AUTH=accounts` with a `GL_SESSION_SECRET` of 32+ characters, then `python -m growthlens.auth add NAME --role viewer|analyst|admin` for each person. Viewers read and ask questions; analysts also load files, run the pipeline and build reports; admins also read the audit log, which records each action under the person's name. Passwords are stored as salted scrypt hashes in `data/users.json` (never committed); five wrong passwords lock a name for 15 minutes. People can also sign in through Microsoft Entra ID or Google (single sign-on, docs/SSO_SETUP.md). The older `GL_BASIC_AUTH=user:password` (one shared login) still works. All of these are in `.env.example`; uploads are capped by `GL_MAX_UPLOAD_MB`. `docker compose up` runs both services and keeps uploads, tags and reports in volumes (`docker compose down -v` deletes them); for several API servers see [docs/MORE_SERVERS.md](docs/MORE_SERVERS.md); CI is in `.github/workflows/ci.yml`.

### Real data

A real company's data goes in a folder of its own, outside this repository, and never mixes with the demo:

```bash
.venv/bin/python -m growthlens.company new ~/growth-lens-data/acme --name "Acme Foods"
make real DATA=~/growth-lens-data/acme
```

Only a product list and market data are required; pages that need another file say so. [docs/REAL_DATA.md](docs/REAL_DATA.md) has the steps, what each file needs, and what hasn't been tried yet. `python -m growthlens.filecheck FILE` checks a file without loading it.

### Ask Claude about the numbers (MCP)

`growthlens/mcp_server.py` is an MCP server, so Claude can read the same numbers the app shows: 14 tools covering overview, sales, market share, the forecast, alerts, distribution gaps, the assortment review, availability, stores, plain-English questions, and read-only SQL. It is read-only. Free-form SQL goes through the Assistant's guard and runs on a sandboxed, read-only copy with file access off, at most 200 rows. Every call is written to the audit log as `mcp_<tool>`.

- **Claude Code:** `.mcp.json` in this folder starts it. Run `claude` here and approve `growth-lens` when asked (once).
- **Claude Desktop:** add this to `~/Library/Application Support/Claude/claude_desktop_config.json`, with your own path, then restart Claude:

```json
{ "mcpServers": { "growth-lens": {
    "command": "/path/to/growth-lens/.venv/bin/python",
    "args": ["-m", "growthlens.mcp_server"],
    "env": { "PYTHONPATH": "/path/to/growth-lens" } } } }
```

Run `make dev` (or the pipeline) once first so the model exists. Then try: "Which of our items might ValuMax cut, and what would it cost us?"

To schedule the Monday run, see `ops/crontab.example` or `ops/com.growthlens.weeklyreport.plist` (launchd).

## How it works

![Architecture](docs/architecture.svg)

![Data flow](docs/data-flow.svg)

- **Data**: `growthlens/generate.py` builds one "true" weekly sales cube, then writes it four ways with planted problems and market patterns.
- **Model**: `growthlens/mapping.py` maps any file to canonical columns. `growthlens/pipeline.py` stages it into DuckDB and runs the SQL in `sql/` (macros, dimensions, cleaning rules, views). Each cleaning rule leaves a flag column, so nothing changes silently.
- **Checks**: `growthlens/quality.py` runs the rules, reconciles the three sales sources, logs issues, and writes a methods note to `data/runs/`.
- **Analysis**: `sql/analytics/*.sql` does the aggregation. `growthlens/metrics.py` holds the formulas and is unit-tested against hand calculations ([METRICS.md](METRICS.md)).
- **Outputs**: FastAPI (`api/main.py`) serves the Next.js app (`web/`). Screens with a "Show the SQL" panel load the query from `sql/` through `/api/sql/<name>`. `report.py`, `powerbi.py` and `nlq.py` produce the report, the export and the plain-English answers.

## Reviewed by an AI council

Three llm-council runs (5 independent advisors, anonymous peer review, a chairman) shaped this version. Each full transcript is in `council/`, and DECISIONS.md records what was accepted, what was rejected and why.

- **01, what to build:** keep the web app; cut the demo to one storyline; show the SQL.
- **02, metrics:** the old promo ROI could never come out positive with its settings; it now reports break-even values, and promos are measured per market on a real calendar.
- **03, stakeholder review:** promo figures were quoted at three different scopes, the plain-English SQL could read files through a quoted path, and the price increase had no margin check. All three are fixed; the rest is ranked in REPORT.md.

## Screens

| | |
|---|---|
| ![Quality](docs/screenshots/quality.png) | ![Promotions](docs/screenshots/promotions.png) |
| ![Pricing](docs/screenshots/pricing.png) | ![Market share](docs/screenshots/share.png) |
| ![Opportunities](docs/screenshots/opportunities.png) | ![Ask](docs/screenshots/ask-answered.png) |
| ![Trade spend](docs/screenshots/trade-spend.png) | ![Talking points](docs/screenshots/talking-points.png) |
| ![Holidays and weather](docs/screenshots/calendar.png) | ![Promo planner](docs/screenshots/planner.png) |

## Limits

- [Assumption] Synthetic data is cleaner than real data in ways that matter: one calendar, one product master, known truth.
- [Assumption] Promo ROI and opportunity $ depend on margin, funding, fee and target assumptions in `growthlens/config.py`. They're printed wherever they're used, can be changed on the promotions and trade-spend pages, and METRICS.md has a sensitivity table for ROI.
- [Confirmed] Two public sources sit beside the synthetic data, labelled where used: M5 Walmart sales (CC BY 4.0, derived numbers only, see docs/M5_CALIBRATION.md) and Open-Meteo weather (CC BY 4.0). Weather history is real (fetched 2026-12-20); a weekly GitHub workflow can refresh it.
- [Unknown] The Indeed posting could not be fetched; the requirements come from its summary.
- The demo is online on Render's free plan, with sign-in. [docs/FREE_HOSTING.md](docs/FREE_HOSTING.md) says how it is set up, what was checked and how to update it.

More: [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md), [DECISIONS.md](DECISIONS.md), [METRICS.md](METRICS.md), [REPORT.md](REPORT.md), [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md), [docs/RESUME_BULLETS.md](docs/RESUME_BULLETS.md), [docs/POWERBI_GUIDE.md](docs/POWERBI_GUIDE.md).
