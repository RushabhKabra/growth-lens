# Demo walkthrough

_All data is synthetic: a fictional bakery and files laid out like NielsenIQ, Numerator, retailer POS and shipment extracts. Labels: [Confirmed] = checked on the demo data or in a test, [Assumption] = a choice made for this build, [Unknown] = not checked._

## Before you start

- Run `make dev`, then open http://localhost:3000. It lands on **This week's story**.
- [Assumption] Demo from your own laptop. It isn't hosted yet; `render.yaml` is ready for a free host once you approve a deploy. If the laptop fails, play `docs/demo/demo-path.webm`: a 47-second silent run-through of the same path (`python scripts/record_demo.py` records a fresh one), which you narrate.
- Open `reports/2026-12-12/weekly_report_2026-12-12.xlsx` in Excel ahead of time.
- Ask first: "Which hurts most right now: numbers that don't agree, share, or promotions?" Start with that step and keep the rest in order.

## 5-minute script

**0:00 This week's story (30 s).** "Growth Lens is a working tool for the Monday routine of a growth intelligence analyst. The bakery and the data are invented, but the files copy the vendors' layouts, and I planted the problems on purpose. They're listed in the generator, so you can check me. This page is the whole story in five steps."

**0:30 Why don't the numbers agree? (60 s).** Click step 1. "Lakeshore Quebec's POS dropped 43% against shipments for five weeks, while syndicated stayed flat." Click the stream; the flagged weeks are shaded. "Six stores fell out of the feed. Without this check I'd have told sales the account was collapsing." Scroll to the methods note: "Every run writes this: what was loaded, which rules fixed what, and what we can't know." Open **Show the SQL** for one cleaning rule.

**1:30 Who is taking our share? (45 s).** "We're down 2.0 dollar-share points in a flat category. Private label is the only brand gaining, up 2.8. The panel says 47% of Maple Hearth's lost volume went to private label." Point at the note: "This compares like for like. Two weeks with no prior-year match are left out, and it says so."

**2:15 Which promotions pay back? (60 s).** Start on the landing page's portfolio line: "Across all our items and markets in the last 52 weeks, 640 events: units up about 140%, but the median event needed about 300% to pay back with us funding half the discount, so only 6 did. They'd pay back if we funded about a quarter." Then click through to one example, labelled on the page: hamburger buns at Northway Ontario, 14 events in two years, 2 paid back. "The column that matters is the last one: the most of the discount we could fund at the lift we got. That's the number I'd take into a trade-spend negotiation." Point at the assumptions line.

**3:15 Monday report (45 s).** Click *Build this week's report*. "One click, or a Monday 7 a.m. schedule, makes the PDF and this Excel file." Switch to Excel. "Every number comes from code. If an LLM is switched on, it can only rephrase, and any changed number gets its text thrown out. The Assumptions & limitations sheet is always there."

**4:00 Ask a question (30 s).** Type "share by brand in Quebec last 13 weeks". "It writes one read-only SELECT and shows it before the result. I can edit the SQL and run it again."

**4:30 Close on a limit (20 s).** "One thing I'd flag: the promo baseline doesn't adjust for seasonality, so a long-weekend promo looks better than it is. That's next on the list." Then mention the Power BI export in one line: "It also exports a star schema and DAX measures, so this can live in Power BI."

## 10 likely stakeholder questions

**1. (Growth Intelligence lead) Why would my team use this next to Power BI?**
Power BI shows a clean model well. The pain comes earlier: mapping four vendors' files, catching duplicates and missing weeks, and working out why POS and shipments disagree. Growth Lens does that part in testable code, then exports a star schema and DAX measures so the result still lands in Power BI. [Confirmed: `make powerbi`]

**2. (Lead) You planted the problems. Isn't finding them circular?**
Yes, for the demo data, which is why the generator lists every one. The point is that the checks are general: a duplicate key, a gap in the calendar, an 11-digit UPC, or a stream drifting from its usual POS/shipment ratio gets flagged in any file. On real data I'd expect other problems too, and the rules are in plain SQL so they're easy to extend. [Confirmed: 10 quality tests]

**3. (Senior analyst) How is the promo baseline built, and what's wrong with it?**
It's the median of the previous 8 clean weeks. A clean week isn't on promo, isn't in the 2 weeks after one, and has no competitor promo in the same segment and market. Missing weeks stay missing. Weaknesses: no seasonality, no cannibalization of our other items, and no error bar on a single event. [Confirmed in code and tests; METRICS.md lists the limits]

**4. (Finance director) Your ROI depends on the assumptions. Why should I believe it?**
It does, so the tool doesn't stop at one ROI number. For each event it shows the lift needed to break even and the largest share of the discount we could fund at the lift we got. METRICS.md has a table across funding share and fee: at 25% funding half the events pay back; at 50% almost none do. The decision is about funding, not "do promos work". [Confirmed: sensitivity table in METRICS.md]

**5. (Senior analyst / finance) How confident is the −1.3 elasticity, and did the increase pay?**
The 95% interval is −1.67 to −0.94, using Newey-West errors within each series. It's identified from one list-price change in March, so anything else that changed then could bias it. It recovers the generator's −1.4, but that's a sanity check, because the generator was built to fit the model. On margin: in regular weeks, units fell 13% but our margin rose about 4% after the increase, with unit cost held flat and no trend adjustment. So it cost volume and still paid. [Confirmed]

**6. (Finance director) Where did the "$52K a year" opportunity come from?**
Target distribution minus current distribution, times sales per point of distribution, times 52, cut by 25% when we're more than 10% dearer than competitors. It's gross retail sales before listing fees, so it ranks gaps; it isn't a profit forecast. The target (each item's 75th-percentile %ACV across markets) and the 25% cut are judgment calls, and the page says so. I'd use it to rank, not to forecast. [Assumption]

**7. (Skeptical engineer) What stops "Ask a question" from damaging the data?**
The SQL has to be a single SELECT on known tables with no write or file keywords. It runs on a read-only DuckDB connection with a 500-row cap. Six blocked-query tests cover it. [Confirmed]

**8. (Skeptical engineer) Can an LLM make up numbers in the report?**
Not by default: the commentary comes from templates filled by code. If the LLM rephrase is switched on, every number in its output is checked against the numbers it was given, and the rewrite is thrown away if any don't match. [Confirmed in code; not run with a live key]

**9. (Lead) How much of this did you write yourself?**
Answer honestly. [Assumption] This build was produced with an AI coding agent working from a detailed brief, then reviewed three times by a council of AI reviewers. Say that, then show what you can explain: the SQL in `/sql`, the baseline and ROI in `growthlens/metrics.py`, and the reasons in DECISIONS.md.

**10. (Skeptical engineer) What would it take to run on real data?**
A vendor calendar table, versioned deliveries for restatements, and a real product master with pack changes and UPC hierarchies. The mapping and quality layers stay; new layouts are saved once in the data hub. Hosting needs authentication before anything leaves a laptop. [Assumption]
