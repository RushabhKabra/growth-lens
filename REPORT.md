# Build report

_2026-12-19. Synthetic demo data only. Labels: **[Confirmed]** = run and checked in this build, **[Assumption]**, **[Unknown]**._

## What's built

All eleven features from the brief, A to K, plus every document it asked for.

| Area | Status |
|---|---|
| Synthetic data: 4 source formats, 2 years weekly, planted problems and market patterns | [Confirmed] built |
| A. Data hub: upload, auto-detect, map, saved mappings | [Confirmed] built, e2e-tested (preview); load-and-rebuild tested through the API |
| B. Quality rules, three-way reconciliation, drill-down, discrepancy log, methods note per run | [Confirmed] built, every planted problem detected (pytest) |
| C. Sales performance | [Confirmed] built |
| D. Market share, gainers and losers, who took our share | [Confirmed] built |
| E. Pricing: price trend, price index, elasticity with 95% CI | [Confirmed] built; recovers the generator's true elasticity within the CI |
| F. Promotions: baseline, incremental, lift, dip, ROI, calendar | [Confirmed] built |
| G. Consumer panel | [Confirmed] built |
| H. Growth opportunity finder | [Confirmed] built |
| I. Weekly report, PDF + Excel, Assumptions & limitations | [Confirmed] built; cron and launchd examples in `ops/` |
| J. Ask in plain English, SQL shown, read-only | [Confirmed] built (rule-based); LLM mode written but [Unknown] untested with a live key |
| K. Power BI export, DAX, guide | [Confirmed] files produced; [Unknown] not opened in Power BI Desktop |
| README, CASE_STUDY, INTERVIEW_WALKTHROUGH, REQUIREMENTS, DECISIONS, METRICS, CHANGELOG | [Confirmed] written |
| Deploy config (Render free plan) | [Confirmed] `render.yaml` written, **not deployed** |

## What works (tested)

- [Confirmed] `pytest`: 35 passed. Covers metric fixtures, detection and fixing of each planted problem, no false alarms on clean streams, the UPC check-digit macro, mapping detection, SQL guard, API endpoints, download sandboxing, the report's Assumptions sheet, and the Power BI export.
- [Confirmed] Playwright: 18 passed. All 12 screens load with the synthetic-data banner and no browser errors, plus the flows for Quality, Pricing, Ask, Weekly report and the Data hub. Screenshots are in `docs/screenshots/`.
- [Confirmed] `next build` and `tsc --noEmit` pass.
- [Confirmed] Data hub end to end through the API: uploading the resent Lakeshore week auto-mapped all 7 columns, and after the reload the missing-week issue cleared (10 issues down to 9). The demo was then reset so the issue is there to show.

## Where it was built and run

- [Confirmed] Built and tested in a Linux workspace (Python 3.13, Node 22, Chrome). Your Mac's skills folder was read through the desktop app, read-only.
- [Unknown] Not yet run on your Mac. `make setup && make dev` should work on Apple Silicon with Homebrew Python 3.11+ and Node 18.18+. The only Mac-specific step is `npx playwright install chromium`, which `make setup` runs.
- [Assumption] Git commits were made in milestone order (M1 to M4) at the end of one build session, and tests were run on the final tree rather than at each commit. The commit author is a placeholder; see "Next steps".

## Known gaps

- [Unknown] The Indeed posting couldn't be fetched (site error, and the allowlist blocks it); requirements come from the brief's summary.
- [Assumption] The last30days skill wasn't run: it needs Python 3.12+ and API keys on your Mac. Dated web searches were used instead.
- Baseline is a rolling median; it ignores competitor promos (documented).
- Elasticity is identified from one list-price change per item (documented, CI shown).
- The panel is brand × region × 4-week period only; no demographic cuts.
- Ask in plain English covers sales, units, share, price, %ACV and promo weeks, broken down by one dimension. Anything else gets a clear "try this instead" message, or the LLM mode.
- The data hub accepts new files for existing source types; it doesn't let you define a new source type from the UI.
- No user accounts or auth. It's a local single-user tool. Add auth before any shared deploy.
- No dark mode; the layout works down to about 800 px wide but hasn't been tuned for phones.

## Next steps

1. Run `make setup && make dev` on your Mac and click through the 5-minute script in `docs/INTERVIEW_WALKTHROUGH.md`.
2. Set yourself as the commit author: `git -C ~/growth-lens rebase -r --root --exec "git commit --amend --no-edit --reset-author"` (after setting `git config user.name` and `user.email`).
3. If you want it online: say the word and I'll push to a GitHub repo and deploy with `render.yaml` (asks first, as agreed).
4. Product next: a regression baseline for promotions, alerts on new reconciliation flags, price-pack architecture view, and a OneDrive drop for the Power BI files.
