# Plan: cannibalization, retailer view, tuning, planner, then ponytail

Design: `docs/superpowers/specs/2026-12-20-cannibalization-retailer-optimal-design.md`. Each task ends green: `pytest` plus the Playwright suite for UI tasks. Commit after each task with a plain, human commit message.

| # | Task | Files | Done when |
|---|---|---|---|
| 1 | Plant own-item switching (20% of extra units, sibling groups) and record the true rate | `growthlens/generate.py` | `_generator_truth.json` has the rate; regenerated data loads; old tests pass |
| 2 | Measure own and competitor switching per group and segment, with ranges; per-event net incremental and switched units | `growthlens/switching.py` (new), `analytics.promo_events` callers | Test: recovered own rate within ±7 pts of 20%; competitor rate near planted 8% per item |
| 3 | Retailer P&L and the both-sides funding range per event; our ROI on net incremental | `growthlens/metrics.py` (`retailer_gain`, `retailer_breakeven_funded`), `analytics.add_roi` | Hand-calculation tests; API returns `retailer_gain`, `f_retailer`, `f_us`, `win_win` |
| 4 | Show it: promotions table (net lift, retailer gain, both-sides range), trade-spend P&L adds the retailer's total | `web/app/promotions`, `web/app/trade-spend` | Playwright: columns visible; numbers match API |
| 5 | `make tune`: out-of-sample tuning of window, Fourier terms, warm threshold; significance rule for post-promo weeks; `config/tuned.json`; config reads it | `growthlens/tune.py` (new), `config.py`, `seasonal.py`, `Makefile` | Test: tuning never uses held-out weeks; tuned settings don't worsen truth lift error |
| 6 | Planner: promo response per segment, slot scoring, greedy schedule, API `/api/plan`, page `/planner`, `make plan` | `growthlens/planner.py` (new), `api/main.py`, `web/app/planner` | Tests: every recommended slot has both gains ≥ 0, spacing and cap respected; beats this year's actual on our margin |
| 7 | Docs and numbers: METRICS (switching, retailer P&L, tuning table, planner), README, CASE_STUDY, DEMO_WALKTHROUGH, REPORT gaps, DECISIONS §1f, CHANGELOG 0.9 | docs | Every quoted number re-read from the app |
| 8 | Ponytail pass (full level) over the codebase: cut dead code and duplication, no behaviour change | all | Same test count passes; key numbers unchanged |
| 9 | Ask before pushing | – | Rushabh says yes |
