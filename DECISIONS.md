# Decisions

Every call made without asking, with the reason. Labels: **[Confirmed]**, **[Assumption]**, **[Unknown]**.

## 1. Form: web app

| | Web app | Chrome extension | Desktop / CLI |
|---|---|---|---|
| Opens from a link in an email | Yes | Needs install | Needs install |
| Charts, tables, drill-down | Natural | Cramped popup | CLI: none; desktop: heavy |
| Works next to retailer portals | Separate tab | Could overlay portals | No |
| Scheduled reports | Server job | Not really | Cron, fine |
| Show it to the team | Share a URL | Install first | Screen share |

Justification (5 lines):
1. The analyst's output is read by sales and finance people who won't install anything; a link works for them.
2. The work is charts, tables and drill-downs: a browser handles these well.
3. An extension's one advantage (overlaying retailer portals) depends on portal layouts we can't see. [Unknown]
4. A CLI fits the pipeline and the scheduled report, so both are also exposed as `make` targets.
5. So: a web app for people, and `make` commands for automation. That matches the brief's default.

## 1a. Council 1: what to build (council/01-what-to-build.md)

**Verdict:** keep the web app and the default stack; cut the 5-minute demo to one storyline (reconciliation → share → promotions → Monday report → a question with its SQL); keep the other features built for Q&A; host it with a recorded fallback.

**Dissent:**
- The Contrarian said the Next.js/TypeScript front end shows skills the posting didn't ask for, and that the Power BI export is the only feature that fits the team's real workflow.
- The Expansionist wanted the opportunity finder as the closer. All five peer reviewers rejected that: a "$ upside" on invented data is the easiest number to attack.
- The First Principles Thinker said the product is really just reconciliation; the rest is a weaker copy of tools the team already pays for.

**What I chose and why:**
- [Confirmed] Kept the web app and stack. Every advisor agreed, and it is already built and tested.
- [Confirmed] Rebuilt the landing page as "This week's story": five numbered steps, numbers pulled live from the API, opening on the reconciliation flag. The nav now has a "Demo path" group and an "Also built" group, and every screen is named after the question it answers.
- [Confirmed] Added "Show the SQL" panels on the reconciliation, share, promotions, sales and pricing screens, answering the blind spot that the analyst's own SQL and Python were never on screen.
- [Confirmed] MVP split changed: J (plain-English SQL) moved into the MVP; E (pricing) moved to v2. See REQUIREMENTS.md.
- [Assumption] Kept the opportunity finder out of the demo for the reviewers' reason. It stays built as a Q&A answer.
- [Assumption] Answered the "you planted the problems" attack by saying so on the landing page and pointing to the list in growthlens/generate.py.
- [Unknown] Hosting is the council's "one thing to do first", but deploying needs your go-ahead. `render.yaml` is ready; not deployed.
- [Assumption] For the recorded fallback, Playwright records a video of the demo path (docs/demo/), since I can't screen-record your Mac.

## 1b. Council 2: metrics, data model, baseline (council/02-metrics-review.md)

**Verdict:** "0 of 254 promos pay back" came from the settings, not the data. Fix the ROI funding model first, then measure promos per market on a real calendar, make L52 vs P52 like-for-like, widen the dip window, keep competitor-promo weeks out of the baseline, take "who took our share" from the panel, and use autocorrelation-robust errors.

**Dissent:** the Expansionist wanted to build a promo-depth simulator and a pricing recommendation on top of the existing numbers. All five peer reviewers called that its biggest blind spot (it builds on the broken ROI), so it went to "later".

**What I chose and why** (all [Confirmed] in code, with tests; 35 → 43 pytest tests):
1. `promo_roi` takes a funded share and returns break-even lift and break-even funding share. Default funding 50% [Assumption].
2. Promos are measured per market (banner × region), with the full weekly calendar from `dim_week`.
3. Missing weeks stay missing; "the week after" is the next calendar week.
4. `v_sales_lfl` makes L52 vs P52 like-for-like; the overview, share and sales screens use it and say what was dropped.
5. The dip covers 2 weeks, and both are kept out of the baseline.
6. Weeks with a competitor promo in the same segment and market are kept out of the baseline.
7. "Who took our share" now shows panel switching, not a proportional split.
8. Elasticity uses Newey-West errors within each series. The CI barely moved on the demo data (logged as a property of the generator).
- [Assumption] The promo fee went from $1,500 to $250 per event per market. Moving events to market level would otherwise have charged a banner-wide event 2–4 fees. METRICS.md shows a sensitivity table across funding and fee, so the choice is visible rather than tuned.
- Explained rather than fixed (METRICS.md "Known limits"): no seasonality in the baseline, no cannibalization, manufacturer view only, no uncertainty on single-event lift, reconciliation against each stream's own median, judgment-call opportunity settings.

## 1c. Council 3: stakeholder review (council/03-stakeholder-review.md)

**Verdict:** the reconciliation work earns a pilot, but the promo figures contradicted each other across screens, the plain-English SQL could read files through a quoted path, and the price increase was judged on volume only. Top five fixes: one promo story with its scope labelled, close the SQL bypass, fix the 10-vs-5 flagged-weeks mismatch, a plain-language pass, and margin honesty.

**Would they adopt it?** Growth lead: yes. Senior analyst: a pilot, not yet weekly. Finance director: no, numbers stop at sales. Engineer: no, while the SQL hole and missing auth are open. Sales: would forward the headlines, wouldn't open the app.

**Dissent:** the Growth Intelligence lead wanted the $404K upside as the landing page's lead tile. All five reviewers rejected it, because it is gross sales before listing fees. The engineer wanted production hardening (SSO, Docker, CI, upload caps); the reviewers said that's the wrong bar for a portfolio demo, except for the SQL hole.

**What I chose and why** (all [Confirmed] in code and tests; 43 → 53 pytest, 18 → 19 Playwright):
1. One promo story: `promo_portfolio()` gives a single figure (all our items, all markets, latest 52 weeks) that the landing page, the API, the report and the docs all quote; the promotions page labels its one-line, one-market scope. A test checks the report and API agree.
2. SQL bypass closed two ways: the guard rejects quoted paths and table functions after FROM/JOIN, and user SQL runs on an in-memory DuckDB that attaches the model read-only with file access turned off and settings locked. Tests cover the exploit.
3. The reconciliation table counts a week flagged by both checks once (Lakeshore Quebec: 5, matching the log).
4. Plain language: our share is labelled "Maple Hearth + Hearthstone"; elasticity leads with "each 1% on the price loses about 1.3% of units"; the data-quality card and the report list exactly what not to quote.
5. Margin honesty: opportunity upside is labelled gross sales before listing fees, and the pricing page now checks the price increase in margin dollars. That check changed a conclusion: white loaf lost 13% of regular-week units but margin rose about 4%, so the case study no longer says to hold price.
- Deferred to REPORT.md at the time (all built since, see §1d): growth tile on the landing page, `make weekly` with an inbox folder, feed freshness, a discrepancy log that remembers issues, authentication and Docker, upload caps, editable assumptions on screen, a portfolio trade-spend P&L page.

## 1d. After Council 3: closing the ranked gaps

All [Confirmed] in code and tests (53 → 68 pytest, 19 → 25 Playwright). Each was in REPORT.md's gap list; numbers are on the synthetic demo data.

1. **Monday routine.** `make weekly` sorts `data/inbox` by layout (a file it can't map with high confidence stays there), rebuilds, and writes the report with a "since the last report" section. When the same rows arrive twice, the latest file wins (`load_seq`), and a resend is logged as low severity instead of a duplicate error. Issues live in `data/state.db` (a JSON file until 0.18) with a status (new, recurring, acknowledged, resolved) and an owner. Feed freshness compares each source's last week to an expected lag. [Assumption] the lags in `config.FEED_SCHEDULE`.
2. **Hosting basics.** An optional API key (constant-time compare), optional basic auth in the web app that adds the key server-side and sets the user name the audit log records (a browser can't spoof it), a 25 MB streaming upload cap, a 1-hour expiry on pending uploads, an append-only audit log, Dockerfiles, docker-compose and CI. [Unknown] the Docker images are built only in CI; there is no Docker daemon in the workspace.
3. **Finance views.** Assumptions can be overridden per request and are range-checked; the volume side of every promo is cached so a what-if comes back in about 0.04 s. A trade-spend page gives the P&L by segment and market and the saving at break-even funding. Opportunities are ranked by year-1 net margin. Why a flat $2,000 listing fee: [Assumption] a round figure for one item in one region; slotting fees vary widely and aren't public.
4. **Sales views.** Talking points are built from the same functions as the rest of the app, so they can't disagree with it, and they leave out SQL, p-values and intervals. The sales edition PDF ships with every report.
5. **Growth framing.** The landing page gets a growth step and a listing tile, both in net margin. This settles Council 3's dissent: the lead wanted the $404K as the lead tile; the reviewers said not as gross sales. Shown as $57K of year-1 net margin, it is honest and still makes the point.
6. **Lift range.** Each event shows a rough 95% range for its lift (METRICS.md says what it ignores). Seasonality, cannibalization and a retailer-view P&L are still not built; see REPORT.md.

## 1e. Holidays, weather and a public-data calibration (after 0.7)

Asked for: check online for datasets that close the known gaps and train on them; a holiday calendar for 2027 and later; a weather service.

1. **Holidays.** The `holidays` package (MIT, maintained upstream) gives each province's statutory days for any year; retail events with no day off are computed. Ontario, Quebec, the West and Atlantic use ON, QC, AB and NS rules. [Assumption] Alberta stands in for the whole West and Nova Scotia for Atlantic. Each holiday goes in the week people shop for it (the Saturday before a Monday long weekend). The calendar runs 2024–2035.
2. **Public data: M5 (Walmart).** Chosen because it is real store-week food sales with prices and a holiday calendar, and is reachable here (Nixtla's GitHub mirror; Zenodo 12636070 lists CC BY 4.0). Only derived numbers are committed. [Confirmed] It calibrates holiday-week effects (R² 0.94 on 30 store-department series). [Confirmed] It could not calibrate promo lift or cannibalization: its temporary price cuts come with *lower* sales (−6%), so they aren't advertised deals. I kept that as a finding rather than publish a number with the wrong sign. dunnhumby's Breakfast at the Frat has real promo flags but isn't reachable from the workspace and its terms aren't published on the download page, so it wasn't used.
3. **Training on our own data.** A model per segment on clean weeks (season, holiday weeks, temperature vs normal in warm weeks, price, %ACV, competitor promos; level and trend per item-market removed; errors clustered by week). It recovers what the generator planted: buns +2.6% per °C (planted 2.5%), summer long weekends +18% to +27% (planted +18% to +27%), no weather effect on loaves.
4. **Seasonal baseline, on by default.** The baseline divides out the index before its median. Against generator truth it cut summer-bun lift error from 40 to 12 points and removed a +24-point overstatement; overall from 14.0 to 11.3 points. The promotions page can switch back to the plain baseline for comparison.
5. **Weather.** Open-Meteo: free, no key, CC BY 4.0, history and a 16-day forecast. [Confirmed, 0.12] Real history is loaded now (§1h). At first this workspace couldn't reach api.open-meteo.com, so the app runs on a seeded synthetic stand-in and says so on every weather figure. `make weather` on a machine with internet fetches real history, regenerates the demo data on it and rebuilds. The forecast is fetched live and fails soft.
6. **What changed in the numbers.** Planting holidays and weather moved the demo figures a little: 4 promotions pay back instead of 6, net trade spend −$196K instead of −$199K, elasticity −1.26 instead of −1.31. Docs are updated.

## 1f. Cannibalization, the retailer's view, tuning and a planner (0.9)

Design and plan: `docs/superpowers/specs/2026-12-20-cannibalization-retailer-optimal-design.md` and `docs/superpowers/plans/2026-12-20-cannibalization-retailer-optimal-plan.md`, made with the superpowers brainstorming skill. Rushabh approved the outline in chat; "most optimal" was read as both the most accurate numbers and the best decisions.

1. **Plant, then measure.** In the demo data our items never pulled from each other, so own cannibalization would have measured zero. The generator now has 20% of a promoted item's extra units come out of our other items in its group. [Assumption] the groups (buns, loaves, breakfast) and the size.
2. **Measuring switching found three biases, each fixed and tested.** (a) A sibling's baseline included weeks when another of our items was on promo: those weeks are now out of every baseline. (b) Weeks dropped for one item still counted the promoted item's extra units: the measure now pairs them week by week. (c) An item in its own post-promo dip looked like it had lost sales to the promotion: those weeks are left out. With perfect baselines (rerunning the generator with no promotions) the estimator returns the planted rate, which is how I knew the remaining gap was the estimator and not the baseline.
3. **Baseline also allows for regular price and distribution.** A trailing median lagged the price increase and distribution drift on Maple Hearth items by about 2–3%. The baseline now divides out the fitted price and %ACV effects too. A log-linear trend term helped some checks and hurt others, so it became a setting for `make tune`, which turned it off.
4. **The retailer's P&L uses the same assumptions as ours.** Margin on the category's extra units at their own shelf prices, less their share of the discount. The useful result is the funding range where both sides gain. Because funding only moves money between us, that range exists exactly when the promotion creates value overall.
5. **Tuning by held-out weeks, not by truth.** Real data has no truth, so `make tune` scores settings on how well they predict the last 26 ordinary weeks, with every fit made on earlier weeks only. The truth check on the demo data is reported beside it, not used to choose. The tuner found the planted one-week dip on its own.
6. **The planner enumerates, it doesn't learn.** About 50 weeks × 5 depths × 3 lengths per item-market is small enough to try every option, so no optimisation library. A gradient-boosted forecaster was rejected: two years of weekly data is too little, and it would be harder to explain to the people who act on the plan.
7. **The finding changed the story.** Under the stated assumptions none of this year's 640 promotions paid back for us and all of them lost value for both sides together (639 before the real weather, 0.12). I checked this by hand: on mainstream lines a fifth of the lift is our own sales and the dip takes another fifth, so the extra margin can't cover the discount. The plan for 2027 is a few premium events; mainstream lines would need a much lower event fee or a different mechanic.

## 1g. Dashboards outside the app (0.11)

Power BI Desktop runs only on Windows, and Rushabh works on a Mac, so the Power BI export couldn't be his only route to a dashboard.
1. **Evidence (open source) for dashboards I can build and test.** It reads DuckDB and Parquet directly and builds a static site. Evidence has since moved its starter template to a hosted product (Evidence Studio) that needs an account and its own CLI; I used the last open-source template (`@evidence-dev/evidence` 40.1.8, February 2026) instead, which needs neither. [Assumption] the open-source framework stays usable; if it stops being maintained, the pages are plain SQL and move easily.
2. **Tableau Public for drag-and-drop on a Mac.** A guide, not files: Tableau workbooks are built by hand. [Assumption] Tableau Public publishes publicly, so it's only for synthetic data; the guide says so.
3. **Looker Studio** would also read the CSVs (free, browser); not set up, to keep one guide.
4. **Same numbers everywhere.** Raw sums in any BI tool drop the like-for-like rule, so the export carries a `KpiOverview` table with the app's own headline figures.

## 1h. Real weather, ROI ranges and holiday weeks (0.12)

1. **Real weather replaced the stand-in.** Open-Meteo answered on the retry (2026-12-20), so the demo is regenerated on real daily history since 2014 for the five cities. `make tune` then chose a 10-week window, a trend term, 3 Fourier pairs and 12 °C (5.25% error vs 5.28% for the earlier defaults). The headline numbers moved by a few per cent; none changed direction. [Confirmed]
2. **A weekly GitHub workflow keeps the weather fresh** (`.github/workflows/weather.yml`). It fetches, checks the file, rebuilds the demo and runs the tests, then opens a pull request; nothing is merged without a person. [Assumption] Open-Meteo's free tier keeps serving GitHub's shared runners; if it rate-limits them, run `make weather` locally. [Unknown] Not run yet: it runs once pushed, and the pull request step needs the repo setting that lets Actions open pull requests.
3. **ROI ranges come from the lift range, not a bootstrap.** Each event's money is re-priced at the low and high end of its lift range. Simple, fast, and enough to show which losses are certain (629 of 640 lose even at the top of their range) and which aren't (11). The lift range now keeps the baseline's own error, which a multi-week promo doesn't average away. Portfolio ranges add event errors in quadrature. [Assumption] events are independent for the noise part.
5. **A shared baseline bias is added on top, not ignored** (0.13). A baseline error common to every series moves all events the same way, so it can't cancel. It is measured from data, not assumed: `make tune` sums the held-out baseline error over all series each week, and weeks (not series) are the independent units, so a shock common to one week counts once. The band (|mean| + 1.96 × standard error, 0.95% of baseline on the demo data) times each event's money per extra unit adds up across events, and joins the noise in quadrature. [Confirmed] On the demo data it matches the truth check (about 1.1% of baseline). [Assumption] promo weeks share the clean weeks' bias.
4. **Mid-week holidays go to the week before.** A holiday from Sunday to Wednesday is shopped for the Saturday before (Christmas on a Wednesday in 2030, Halloween on a Tuesday in 2028); Thursday to Saturday stays in its own week. Before, a Tuesday or Wednesday holiday landed in the week after, when the shopping was over. [Tested] `test_shopping_week_rules`

## 1i. Per-person sign-in (0.14)

1. **Accounts in the API, not a hosted identity service.** Council 3's engineer wanted per-person accounts; a hosted provider (Auth0, Clerk) costs money past its free tier and needs your sign-up, so it isn't used. The API owns the accounts, so every call is checked where the data is, whichever way it arrives. [Assumption] One small team on one server.
2. **Three roles.** Viewer, analyst, admin, each including the one before. Asking a question stays open to viewers because the SQL is read-only and sandboxed. The audit log is admin-only, since it shows what everyone did.
3. **Standard building blocks from Python's library.** scrypt with a per-password salt, HMAC-SHA256-signed cookies (HttpOnly, SameSite=Lax, Secure over https), constant-time comparisons, the same answer and timing for an unknown name and a wrong password. The role is read from the accounts file on each call, not from the cookie, so changes take effect at once.
4. **Single sign-on is built on the same accounts (0.16).** OpenID Connect works with Microsoft Entra ID, Google Workspace and others, so one implementation covers both; PyJWT checks the token against the provider's keys. Microsoft accounts match on the sign-in name, since a user can edit the email claim there, and each account is tied to the provider's user ID at first sign-in. Roles stay in Growth Lens rather than coming from the provider's groups: simpler, and the provider's groups differ by tenant. [Unknown] which provider a real team would use; it needs an app registration on their side (docs/SSO_SETUP.md).
5. **The older options stay.** `GL_API_KEY` between the web server and the API, and `GL_BASIC_AUTH` for one shared login, still work; accounts are off by default so local use needs nothing.

## 1j. Ready for real promotion data (0.15)

1. **Build and test the fit before the data arrives.** Breakfast at the Frat needs your download, so `growthlens/frat.py` is tested on data in the same layout with known answers planted; when the real files come, it's one command. [Unknown] the exact column names, so the loader matches common names and says what's missing.
2. **Measure, then default to the old assumption.** Without a fitted file the planner keeps "the lift holds each week" and the retailer's P&L counts no traffic, so no number changes silently. With it, both use the fitted values and the plan says which source it used.
3. **Fitted results stay off GitHub** (0.16.2). dunnhumby's site terms allow research, personal or non-commercial use and don't mention publishing results, and the repo is public, so the fitted file and its summary are in `.gitignore`. Rushabh chose this on 2026-12-20. The repo keeps the assumptions; the machine with the data uses the fit.
4. **Traffic as spend, with the other categories' promotions controlled.** Per store-week and category, the other categories' spend on this category's promotion, with store × category and week effects; without the control for the other categories' own promotions, weeks when several categories are on promotion together would look like traffic.

## 2. Stack

Kept the default stack: DuckDB (SQL in /sql), Python (pandas, statsmodels), FastAPI, Next.js + TypeScript + Recharts, pytest + Playwright, `make dev`. No change needed.

- [Assumption] **pandas, not polars.** The data is ~120K rows, so speed doesn't matter, and pandas is what most analysts know. DuckDB does the heavy aggregation anyway.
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

All 17 SKILL.md files in ~/.agents/skills were read (humanizer-zh too, which applies to Chinese text only).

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
| llm-council | Yes | Three runs, as pre-approved: council/01, 02, 03. Sub-agents only, so no API key was needed. |
| brag | No | It makes a 15–25 s launch video with Hyperframes, not resume bullets. docs/RESUME_BULLETS.md is written by hand instead. |
| configure-ecc | Read only | It reconfigures ECC plugin scopes and hooks. Your global config was not touched. |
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
- [Unknown] Free-tier cold starts (~30–60 s) would make a live demo slow. Running locally is the safer way to show it.
