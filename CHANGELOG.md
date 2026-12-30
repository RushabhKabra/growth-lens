# Changelog

Dates 2026-12-19 to 2026-12-20. Synthetic demo data only.

## 0.23.0: the Assistant answers harder questions (2026-12-29)
- A question it can't answer now gets three to five questions it can, to click, in place of a red error. This works for loaded files too.
- It understands months, quarters and date ranges, "excluding", "over $500K", two breakdowns at once, "Quebec vs Ontario", best and worst weeks, short names and small spelling mistakes.
- It answers from the app's own pages: what promotions earned, trade spend, the forecast, alerts, distribution gaps, out-of-stocks, stores, brand switching, competitor prices, and us against the market. Each answer links to its page and uses the same calculation.
- Every answer on company data starts with one plain sentence.
- Fixed: words that change the meaning were dropped without a warning ("excluding Quebec" showed only Quebec, "March 2026" showed the whole year). They now count, or the question isn't answered.
- Fixed: for a loaded file, a reply it didn't understand repeated the last answer.

## 0.22.0: datasets in the backup (2026-12-28)
- `make backup` now includes everything on Your datasets: the data, the column corrections, the files added later and the choice of our brands. Before, they were left out.
- The restore test opens every dataset and counts its rows. Backups made before this still restore.
- Fixed: the restore test stopped with "Extra data" when a query took more than two seconds, although the backup itself was fine.

## 0.21.0: more than one API server (2026-12-27)
Phase 5 of docs/SYSTEM_DESIGN.md. Off unless it is set up: one server works as before.
- With `GL_STATE_URL` set to a Postgres database, several API servers can share one data folder and act as one: the same tags, accounts, sign-ins, lockouts, running load and live version. `docs/MORE_SERVERS.md` has the steps.
- `docker-compose.servers.yml` starts two API servers, Postgres and a balancer. If one server stops, another answers.
- The first start brings over tags, history and accounts from the files. Backups include what is in Postgres, and restore on one server too.
- Two programs starting together on new code no longer build the model twice.
- New requirement: `psycopg`. Run `make setup` after updating.

## 0.20.0: faster planner (2026-12-27)
Phase 4 of docs/SYSTEM_DESIGN.md.
- The planner takes about 5 s instead of 14 s on the demo, and 11 s instead of 57 s with 40 markets. The numbers are the same.
- A load that changes nothing the planner reads, such as store sales, keeps the finished plan. It takes about 3 s in all, instead of 18 s.
- Fixed: checking a file could fail now and then when several requests opened the database at the same moment.
- Promotions are always listed in the same order. Before, the order could change from one rebuild to the next.

## 0.19.0: loads in the background (2026-12-26)
Phase 3 of docs/SYSTEM_DESIGN.md.
- Loading a file or re-running the pipeline happens in a separate program. The page shows the step, the time so far and how long the last one took. You can leave the page and come back, and other analysts see the same progress.
- A load that is held or fails stays on Sources and mapping and Data health until somebody answers or closes it. The uploaded file is kept while it waits.
- If a load dies, for example because memory runs out, the live numbers don't change, the file goes back to where it was, and the page and `make watch` say so. Before, the file stayed in `uploads/` and went into the next rebuild.
- Two Power BI exports at once no longer break each other.
- API: `background: true` on `/api/hub/commit` and `/api/pipeline/run` answers 202 at once, and `GET /api/loads/current` says how far it is. Without it they wait for the result, as before.

## 0.18.0: versions, backups and alerts (2026-12-26)
Phase 2 of docs/SYSTEM_DESIGN.md.
- New numbers are checked before they go live. If weeks already loaded move by more than 20%, a new week is far from the retailer's usual one, the latest week goes backwards or data issues more than triple, the old numbers stay until a person says why the new ones are right.
- Each load is a version and the last five are kept. Go back to one on Data health, or with `python -m growthlens.snapshots`. Files loaded since then are put aside in `held/`.
- The planner is worked out before a version goes live, in its own process. A load takes about 15 s longer, and nobody waits 13 s for the first promotion page after it.
- A page reads one version from start to end.
- Tags, acknowledgements, alert history and the activity log are in `data/state.db` (SQLite), so programs saving together don't lose changes. The old JSON files are read in once and renamed to `*.imported`.
- `make backup` saves what can't be rebuilt and tests it by restoring and rebuilding. `make watch` says when the Monday report, a load or a backup didn't happen, and can post to a webhook. `/api/ready` is for an outside monitor.
- Pages with weather no longer wait two minutes when the forecast service can't be reached.
- A wrong file no longer gives a bare error 500 from the re-run button.

## 0.17.0: safer loading (2026-12-26)
Phase 1 of docs/SYSTEM_DESIGN.md.
- A file with a date in the future isn't loaded, from the Data hub, the inbox or the folder itself. Before, one row a year ahead took 52-week sales from $25.9M to $775. Market data that would leave more than 4 weeks empty waits until a person confirms it on Sources and mapping.
- Assistant and MCP questions stop after 10 seconds (`GL_ASK_SECONDS`) or 512 MB, and two run at once.
- Rebuilds wait for each other across programs, so a scheduled job and the app no longer collide.
- Docker Compose keeps uploads, mappings, tags, acknowledgements, the activity log and reports when the container is replaced, and rebuilds the model at each start.
- Reading a big upload no longer stops the app for everybody else.
- The schedule examples in `ops/` run `make weekly`, which loads the inbox. They ran `make report`, which doesn't. If you installed one, copy it again.
- If the Monday rebuild fails, its files go back to the inbox.

## 0.16.2: fitted promotion results stay private
- `make frat` writes its summary beside the fitted file (growthlens/priors/promo_calibration.md) instead of over docs/PROMO_CALIBRATION.md, and both are in .gitignore: dunnhumby's terms don't say whether derived numbers may be published.

## 0.16.1: fixes from the first real promotion fit
- The promotion loader finds column names under a title row, as in dunnhumby's workbook, and reads numbers stored as text.
- An empty plan (no event leaves both sides ahead) keeps its columns, so the Power BI export still writes a readable plan table; the planner page says which multi-week assumption it used.
- Tests pin the planner's assumptions, so they pass whether or not a fitted file is on the machine.
- 132 pytest and 31 Playwright tests.

## 0.16.0: single sign-on
- Sign in through Microsoft Entra ID, Google or another OpenID Connect provider ("Sign in with Microsoft" on the sign-in page), into the same accounts and roles. Set up in docs/SSO_SETUP.md; needs an app registered with your provider.
- Authorization code flow with PKCE, state and nonce; the ID token's signature, issuer, audience and expiry are checked. Microsoft accounts match on the sign-in name, not the editable email; each account is tied to the provider's user ID at its first sign-in.
- Named people (`auth add NAME --email ... --sso-only`) or everyone in allowed domains as viewers.
- 130 pytest and 31 Playwright tests.

## 0.15.0: ready for real promotion data
- `make frat FRAT=path` fits multi-week lift, lift by kind of support (price cut, sale tag, display) and store traffic on dunnhumby's "Breakfast at the Frat", once you download it, and writes growthlens/priors/promo_priors.json and docs/PROMO_CALIBRATION.md.
- The planner uses the fitted share of week 1's lift for weeks 2 and 3, and the retailer's P&L counts its margin on extra sales in other categories. Until the data is fitted both keep the old assumptions, so the numbers don't change.
- Tested on data in the same layout with known answers planted: it recovers them.
- 116 pytest and 31 Playwright tests.

## 0.14.0: per-person sign-in
- `GL_AUTH=accounts`: each person signs in with their own account, as viewer, analyst or admin. Viewers read and ask questions; analysts also load files, run the pipeline, build reports and exports; admins also read the audit log. The API checks the role on every call.
- Passwords are stored as salted scrypt hashes in `data/users.json` (ignored by git); sessions are signed HttpOnly cookies that last 12 hours. A role change or removed account applies at once, and a new password signs that person out everywhere. Five wrong passwords lock a name for 15 minutes.
- `python -m growthlens.auth add|passwd|role|remove|list` manages accounts. A sign-in page, and the signed-in name with Sign out in the menu.
- The audit log records actions under the signed-in name, plus sign-ins and failed attempts (never passwords).
- The Docker image now includes the real weather file (it was building on the synthetic stand-in), and docker compose keeps accounts in a volume.
- 108 pytest and 31 Playwright tests.

## 0.13.0: a shared baseline bias in the ranges
- `make tune` measures the baseline error every series shares, week by week on the held-out weeks (0.95% of baseline on the demo data), and stores it in config/tuned.json.
- Portfolio ranges add it across events, since it can't cancel, then combine it with each event's noise: our net is now −$299K to −$286K. Each event carries its share (`our_net_shared` and others; `OurNetSharedBias95` in the Power BI export, with DAX and Tableau measures).
- 96 pytest and 31 Playwright tests.

## 0.12.0: real weather and ranges on ROI
- Real weather: the demo now runs on Open-Meteo daily history since 2014 (fetched 2026-12-20). Retuned: 10-week baseline window, trend on, 3 Fourier pairs, 12 °C.
- A weekly GitHub workflow fetches the weather, rebuilds and tests, and opens a pull request when it changed.
- Every promotion's ROI, our net, the retailer's gain and the joint value carry a rough 95% range; the lift range now includes the baseline's own error. The trade-spend page, the Power BI export (with DAX), and the Evidence overview show the portfolio range and how many events could pay back at the top of their range (11 of 640).
- Holidays from Sunday to Wednesday are placed in the week before (Christmas on a Wednesday, Halloween on a Tuesday).
- The weather fetch tries again after network errors, timeouts, 429 and 5xx (10, 30 and 90 s apart); the first run on GitHub failed on a TLS handshake timeout.
- 94 pytest and 31 Playwright tests.
- The weekly report's methods notes describe the current baseline, dip and switching (they still described the 0.7 baseline).
- Evidence pages fixed after a full build (plan tile, holiday table, feed-level date).

## 0.11.0: dashboards outside the app
- `bi/evidence`: five dashboard pages in open-source Evidence (SQL + Markdown on DuckDB), built with `make bi` from the same export, each labelled as synthetic data.
- docs/TABLEAU_GUIDE.md: building the main views in Tableau Public on a Mac from the CSV export, with the DAX measures written as Tableau calculations.
- The export adds `KpiOverview` (the app's headline figures) and one DuckDB file with every table.

## 0.10.0: feed checks and a fuller Power BI export
- Reconciliation judges each week against the previous 13 weeks, and a new check compares each POS feed's usual level with the other feeds', naming the biggest stores that never send data. The demo data plants one such feed (Northway West); the check finds it and the three stores.
- The "Don't quote" list and the landing story include a feed that has always been off.
- The Power BI export adds the app's results: promo events (gross and net lift, our money, the retailer's side), the 2027 plan, switching rates, data-quality issues, weekly reconciliation, holidays and weather, with matching DAX measures. Its promo totals match the app.
- Docs describe Growth Lens as a tool for the day-to-day job; the council reviews note their wording was edited.
- 91 pytest and 31 Playwright tests.

## 0.9.0: cannibalization, the retailer's view, self-tuning and a promo planner
- Own-item switching planted in the demo data (20% of a promo's extra units, within buns, loaves and breakfast) and measured: lift is now shown gross and net of our own items, with what competitors lost.
- The retailer's side of every promotion: their category margin less their share of the discount, and the funding range where both sides come out ahead. Our ROI uses extra units net of our own items.
- Baselines also allow for regular price and distribution, and leave out weeks when a sibling item was on promo.
- `make tune` picks the baseline window, trend, season detail, weather threshold and dip length on held-out weeks (config/tuned.json). It found the one-week dip; the season curve uses 2 terms instead of 3.
- New page and `make plan`: next year's promotions where both sides gain, with the funding share that splits the gain and the event fee each product line would need.
- Several views share cached series and indexes; the planner warms up when the API starts.
- 89 pytest and 31 Playwright tests.

## 0.8.0: holidays, weather and a public-data calibration
- Holiday calendar for every region, any year from 2024 to 2035 (`holidays` package plus computed retail events), placed in the week people shop for each holiday.
- Weather by region from Open-Meteo (free, no key, CC BY 4.0): `make weather` fetches history; the app fetches a 16-day forecast live and says when it can't. Until history is fetched, a labelled synthetic stand-in is used.
- A season × holiday × weather model per segment, trained on our clean weeks; it recovers the planted effects. The promo baseline divides it out (switchable to the plain baseline on the promotions page): summer bun lift error fell from about 40 points to 12.
- New page: "When do holidays and weather move sales?" (planning calendar, drivers per segment, weather against normal). The Monday report gains a "Coming up" line.
- M5 (Walmart) calibration in `research/m5_calibration.py` and docs/M5_CALIBRATION.md: holiday-effect priors; a back-test of the seasonal baseline on real food data; and why M5 can't calibrate promo lift or cannibalization.
- The demo data now plants real-calendar holidays and weather, so some figures moved slightly (4 promotions pay back, not 6).
- 76 pytest and 28 Playwright tests.

## 0.7.0: closing the Council 3 gaps
- Monday routine: `make weekly` with an inbox folder; resent files replace older rows (latest file wins); feed freshness per source; an issue register that remembers new, recurring, acknowledged and resolved issues with an owner; "since the last report" in the PDF and Excel.
- Hosting basics: optional API key and web login, a 25 MB upload cap, a 1-hour expiry on pending uploads, an audit log, Dockerfiles, docker-compose and CI. Still not deployed.
- Finance: a trade-spend page (P&L by segment and market, saving at break-even funding); margin, funding and fee editable on the promotions and trade-spend pages; opportunities ranked by year-1 net margin after the retailer's margin and a $2,000 listing fee.
- Sales: a talking-points page per retailer and a sales edition PDF with every report.
- Growth: a premium page, a growth step in the landing story, and a listing-upside tile in net margin ($57K for the top 25 gaps).
- Each promo event shows a rough 95% range for its lift.
- 68 pytest and 25 Playwright tests.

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
