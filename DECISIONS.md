# Decisions

Every call made without asking, with the reason. Labels: **[Confirmed]**, **[Assumption]**, **[Unknown]**.

## 1. Form: web app

| | Web app | Chrome extension | Desktop / CLI |
|---|---|---|---|
| Opens from a link in an email | Yes | Needs install | Needs install |
| Charts, tables, drill-down | Natural | Cramped popup | CLI: none; desktop: heavy |
| Works next to retailer portals | Separate tab | Could overlay portals | No |
| Scheduled reports | Server job | Not really | Cron, fine |
| Demo in an interview | Share a URL | Install first | Screen share |

Justification (5 lines):
1. The analyst's output is read by sales and finance people who won't install anything; a link works for them.
2. The work is charts, tables and drill-downs: a browser handles these well.
3. An extension's one advantage (overlaying retailer portals) depends on portal layouts we can't see. [Unknown]
4. A CLI fits the pipeline and the scheduled report, so both are also exposed as `make` targets.
5. So: a web app for people, and `make` commands for automation. That matches the brief's default.

## 2. Stack

Kept the default stack: DuckDB (SQL in /sql), Python (pandas, statsmodels), FastAPI, Next.js + TypeScript + Recharts, pytest + Playwright, `make dev`. No change needed.

- [Assumption] **pandas, not polars.** The data is ~120K rows, so speed doesn't matter, and pandas is what most interviewers know. DuckDB does the heavy aggregation anyway.
- [Assumption] **Recharts** for charts: small, React-native, enough for line, bar and composed charts.
- [Assumption] **Plain CSS with tokens, no Tailwind.** Fewer dependencies and one file (`web/app/globals.css`) to explain.
- [Assumption] **Next.js rewrites `/api/*` to FastAPI** so the browser talks to one origin: no CORS setup, and one URL to share.
- [Assumption] **reportlab + matplotlib for the PDF**, openpyxl for Excel. Pure Python, no headless browser needed for the report.

## 3. Data design

- [Assumption] Fictional company **Maple Hearth Bakeries** with brands Maple Hearth (mainstream) and Hearthstone (premium). Competitors Sunfield, Prairie Oven, private label Pantry Select. Retailers Northway Grocers, Lakeshore Foods, ValuMax (discount), Cedar Market. All invented for this demo. [Unknown] No trademark or business-name search was done; check before showing it publicly.
- [Assumption] One "true" weekly cube (UPC × banner-region × week) is generated first, then written out four ways. Because all four sources come from one truth, the reconciliation checks have something real to find.
- [Assumption] Market = banner × region, which is how retailer-specific syndicated markets usually look. This gives both a retailer and a geography dimension.
- [Assumption] Only two of four banners share store-level POS. That's realistic and it means the reconciliation page has "no POS feed" streams too.
- [Assumption] Shipments run ~4% above POS (stales and returns). Reconciliation compares each week to that stream's own median ratio, not to 1.0, so the normal gap doesn't raise false alarms. [Confirmed: test_no_false_alarms_on_clean_streams]
- [Assumption] The story was shaped by current research (Dec 2026 web search, in place of the last30days skill; see §6): Canadian packaged bread sales are falling as shoppers trade down, private label is gaining, and premium/artisan bread is growing. The synthetic data builds in all three.
- [Assumption] Panel households are sized to the tracked trade areas (fictional), so that households × penetration × buy rate ties back to sales $.

## 4. Method choices

- [Assumption] **Baseline** = median of the previous 8 clean weeks (not on promo, not the week after a promo). Simple to explain and robust to spikes. A regression baseline is listed as a next step.
- [Assumption] **Elasticity** = OLS on logs with two price terms: regular price (from list price changes) and promo discount depth, plus a promo dummy, seasonality, trend and series fixed effects. One elasticity number that mixes the two is misleading for bakery, where most price variation is promotional.
- [Assumption] **Promo ROI** assumes we fund the whole discount, including on baseline units, plus a $1,500 fee. The margin assumptions sit in `growthlens/config.py` and are printed next to every ROI.
- [Assumption] **"Who took our share"** splits our share loss across gainers in proportion to their gains. It's a first read, and the panel switching matrix is shown alongside as the better evidence.
- [Assumption] **Opportunity target %ACV** = the item's 75th percentile %ACV across markets. It uses the lower of local and median velocity, and cuts the estimate by 25% when the price index is above 110.

## 5. Safety choices

- [Confirmed] Plain-English questions are translated by rules by default (no API key, deterministic). An optional LLM mode exists. Either way the SQL passes a guard (one SELECT, known tables, no write or file keywords) and runs on a **read-only** DuckDB connection with a 500-row cap.
- [Confirmed] Report commentary comes from templates. The optional LLM rephrase is rejected if it adds or drops any number.
- [Confirmed] File downloads are limited to `reports/` and `exports/`. [Confirmed: test_file_download_is_sandboxed]
- [Confirmed] The pipeline builds into a side file and swaps it in, so the API never reads a half-built model.

## 6. Skills (from ~/.agents/skills)

All 14 SKILL.md files were read before building (humanizer-zh too, which applies to Chinese text only).

| Skill | Used? | How |
|---|---|---|
| scrapling-official / playwright-cli | Tried | The Indeed page could not be reached (site error, and the shell's allowlist blocks it). Used the brief's summary. |
| last30days | Substituted | The engine needs Python 3.12+ and API keys on your Mac. I used dated web searches (Dec 2026) for the same purpose; findings are in §3. |
| brainstorming | Partly | Its rule is to ask the person first, but the brief says not to ask. I used its "what do I actually know" step and put the prioritization in REQUIREMENTS.md. |
| diagram-design | Yes | docs/architecture.svg and docs/data-flow.svg. Unattended run, so the shipped default skin is used (paper, ink, one coral focal node), as the skill says to do. It can be restyled. |
| ui-ux-pro-max | Yes | Ran its design-system search: "Data-Dense Dashboard, app shell + KPI strip + filterable table". Kept the pattern; chose a warmer palette for a bakery. |
| impeccable | Yes | Operate mode: restraint, consistency, scanability. Its launcher wasn't run (it lives on your Mac). |
| hallmark | Partly | Applied its floor rules that fit an app (tokens in :root, focus-visible, reduced motion, no tracked-caps labels, overflow-x clip, no invented metrics). Hero and word-count rules are for marketing pages, so skipped. |
| ponytail | Yes | Smallest complete change. No ORM, no state library, no component kit. |
| humanizer | Yes | Its checklist (no staged contrasts, no inflated words, plain verbs, numbers checked against the source) applied to README.md and docs/CASE_STUDY.md. |
| playwright-cli | Partly | E2E tests use @playwright/test (the same engine) so they live in the repo and run with `make e2e`. |
| reverse-engineer-anything | No | Nothing to reverse engineer. |
| using-superpowers | Read | Process guidance; the brief's no-questions rule takes precedence. |
| find-skills | Read | Suggestions below, not installed. |

### Skills worth adding later (not installed)

- [Assumption] A **Power BI / DAX** skill to check measures against a real model.
- [Assumption] An **xlsx / openpyxl formatting** skill for richer Excel output (native charts, number formats).
- [Assumption] A **statistics / causal inference** skill for promo baselines (synthetic control, regression baselines).
- [Assumption] A **deploy (Render/Vercel)** skill for the free-host step you approve later.
- Search with `npx skills find powerbi`, `npx skills find excel`, `npx skills find causal`.

## 7. Deploy

- [Assumption] `render.yaml` targets Render's free plan (two web services). **Not deployed.** Deploying needs your go-ahead.
- [Unknown] Free-tier cold starts (~30–60 s) would make a live demo slow. Running locally is the safer interview demo.
