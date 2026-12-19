# Interview walkthrough

_Synthetic demo data throughout. Labels: [Confirmed], [Assumption], [Unknown]._

## Before the interview

- `make dev`, then open http://localhost:3000 in one tab and the PDF from `reports/2026-12-12/` in another.
- [Assumption] Demo locally. A free-tier host would add a cold start of up to a minute.
- Keep `data/samples/lakeshore_on_resend_2025-12-27.csv` handy for the Data hub step.

## 5-minute demo script

**0:00 Overview (40 s).** "This is Growth Lens, built for the analyst role you're hiring for. The data is synthetic: an invented bakery, Maple Hearth, with files laid out like NielsenIQ, Numerator, retailer POS and our own shipments. The headline: we're down 5.5% in a flat category, we lost 2 share points, and private label gained almost 3."

**0:40 Quality (60 s).** Open *Quality & reconciliation*. "Before I trust any of that, every load runs checks. Ten issues this week." Click Lakeshore Foods - Quebec. "POS dropped 43% for five weeks while shipments and syndicated held flat. Six stores fell out of the feed. Without this flag I'd have told sales that Lakeshore Quebec was collapsing." Scroll to the methods note: "This is written on every run, so the method is documented without anyone typing it up."

**1:40 Data hub (30 s).** Upload the resend file. "The retailer resent the missing week in a different layout. The hub recognizes it as POS, maps all seven columns, and remembers the layout." (Click *Save mapping and load* only if you want to show the missing-week issue clearing.)

**2:10 Market share (40 s).** "Where did our share go? Private label is the only competitor gaining." Mention that the panel page shows 47% of our lost volume going to private label.

**2:50 Pricing (40 s).** "We took 7% in March. Elasticity on white loaf is −1.3 with a confidence interval of −1.7 to −0.9, and we're now at a 140 price index against private label. So the increase cost us volume."

**3:30 Promotions (40 s).** Hamburger buns at Northway. "Big spikes, a dip the week after, and a negative ROI once we pay for the discount on units we'd have sold anyway. The margin assumptions are printed right under the table."

**4:10 Opportunities and report (50 s).** "Ranked distribution gaps: English Muffins at ValuMax is the top one, about $52K a year." Then *Weekly report*: "One click, or a Monday 7 a.m. schedule, gives a PDF and Excel. Every number comes from code, and there's always an Assumptions & limitations section." End on *Ask in plain English*: "And for quick questions, it writes the SQL and shows it, read-only."

## 10 likely questions

**1. Why build your own tool instead of just using Power BI?**
Power BI is good at showing a clean model; most of the pain comes earlier, in mapping, cleaning and reconciling the sources. Growth Lens does that part in code you can test, and exports a star schema with DAX measures so the result can still go into Power BI. [Confirmed: `make powerbi`]

**2. How do you know the numbers are right?**
Three ways. Each metric has a unit test against a hand calculation (METRICS.md). The generator knows the true values, and the tests check the tool recovers them: every planted data issue is detected, and the estimated elasticity of −1.31 has an interval that contains the true −1.4. Reconciliation also compares three independent sources every week. [Confirmed: 35 pytest tests]

**3. How does the baseline work, and what are its weaknesses?**
It's the median of the eight previous clean weeks, where clean means not on promo and not the week after one. It's easy to explain and spikes don't move it. Weaknesses: it ignores competitor promos and lags real trend changes. My next step would be a regression baseline with seasonality and competitor-promo terms. [Assumption]

**4. Why two elasticities?**
In bakery most price variation is promotional, and shoppers react much more to a temporary deal than to a shelf price change. Putting both into one coefficient gives a number that is right for neither. The model separates log(regular price) from log(discount depth). [Confirmed: about −1.3 vs −2.4 in the demo]

**5. Every promo has negative ROI. Isn't that suspicious?**
It's the result under one set of assumptions: we fund the whole discount, including on baseline units, and margin is 38% after a 30% retailer margin. Under those assumptions a 25%-off deal costs almost the whole margin on every unit. That's why the assumptions sit next to the number. With shared funding or a higher margin, some events would pay back. [Assumption]

**6. How does the reconciliation avoid false alarms?**
Shipments normally run above POS because of stales and returns, so comparing to a 1:1 ratio would flag every week. Each stream is compared to its own median ratio, and only weeks more than 15% off that norm are flagged. In the demo that gives exactly one flagged stream, the real one. [Confirmed: test_no_false_alarms_on_clean_streams]

**7. What stops the plain-English feature from doing damage?**
Whatever writes the SQL, rules by default or an LLM if switched on, it has to pass a guard: a single SELECT, known tables only, no write or file-reading keywords. It then runs on a read-only DuckDB connection with a 500-row cap. The SQL is always shown so the user can check it. [Confirmed: test_nlq.py]

**8. Could an LLM invent numbers in the weekly report?**
By default the commentary comes from templates filled by code. If the LLM rephrase is turned on, I extract every number from its output and reject the rewrite if any number isn't in the facts I gave it. [Confirmed in code; not run with a live key in this build]

**9. How would this change with real NielsenIQ data?**
I'd add a calendar table for the vendor's periods, handle restatements by keeping each delivery as a version, and maintain a product master with UPC hierarchies and pack changes. The mapping and quality layers stay the same, which is why they're separate from the analysis. [Assumption]

**10. What would you build next?**
A regression baseline for promotions, a price-pack architecture view, alerts when a reconciliation flag appears, and a SharePoint or OneDrive drop for the Power BI files so they refresh on a schedule. [Assumption]
