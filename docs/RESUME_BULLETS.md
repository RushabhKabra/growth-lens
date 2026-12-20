# Resume bullets

_Labels: [Confirmed] = checked in the repo or on the demo data, [Assumption] = a wording choice. Every figure comes from synthetic demo data, so the bullets describe what the tool does, not business results._

**Growth Lens: growth intelligence workbench for CPG data (personal project, synthetic data)**

- Built a pipeline that maps NielsenIQ-style, Numerator-style, retailer POS and shipment files into one DuckDB model, with rule checks and a weekly three-way reconciliation; it flags every planted data error, including a POS feed missing 6 of 14 stores for 5 weeks, and writes a methods note on each run.
- Implemented promo baseline, lift, post-promo dip, break-even lift and break-even funding share in Python, plus log-log price elasticity with Newey-West confidence intervals (statsmodels); all metrics are unit-tested against hand calculations (68 pytest tests).
- Automated the weekly sales report as PDF and Excel with a required assumptions-and-limits section, and added plain-English questions that run as guarded read-only SQL; shipped as FastAPI and Next.js with Playwright tests and a Power BI star-schema export.

## Notes before you use them

- [Confirmed] Each claim matches the code: see `growthlens/quality.py`, `growthlens/metrics.py`, `growthlens/report.py`, `growthlens/nlq.py` and `tests/`.
- [Assumption] Keep "synthetic data" in the project title. A reader who assumes real data and later finds out otherwise stops trusting the rest of the resume.
- [Assumption] The code was produced with an AI coding agent under your direction. Interviewers may ask how much you wrote; answer plainly, then show that you can explain the SQL, the metrics and the decisions. Adjust "Built" and "Implemented" to wording you're comfortable defending, such as "Designed and built with an AI coding assistant".
- [Assumption] The brag skill wasn't used: it makes a launch video, not resume text.
