# Demo walkthrough

_All data is synthetic: a fictional bakery and files laid out like NielsenIQ, Numerator, retailer POS and shipment extracts. Labels: [Confirmed] = checked on the demo data or in a test, [Assumption] = a choice made for this build, [Unknown] = not checked._

## Before you start

- Run `make dev`, then open http://localhost:3000. It lands on **This week's story**.
- [Assumption] Demo from your own laptop. It isn't hosted yet; `render.yaml` is ready for a free host once you approve a deploy. If the laptop fails, play `docs/demo/demo-path.webm`: a 1-minute silent run-through of the same path (`python scripts/record_demo.py` records a fresh one), which you narrate.
- Open `reports/2026-12-12/weekly_report_2026-12-12.xlsx` in Excel ahead of time.
- Ask first: "Which hurts most right now: numbers that don't agree, share, or promotions?" Start with that step and keep the rest in order.

## 5-minute script

**0:00 This week's story (30 s).** "Growth Lens is a working tool for the Monday routine of a growth intelligence analyst. The bakery and the data are invented, but the files copy the vendors' layouts, and I planted the problems on purpose. They're listed in the generator, so you can check me. This page is the whole story in six steps."

**0:30 Why don't the numbers agree? (60 s).** Click step 1. "Lakeshore Quebec's POS dropped 43% against shipments for five weeks, while syndicated stayed flat." Click the stream; the flagged weeks are shaded. "Six stores fell out of the feed. Without this check I'd have told sales the account was collapsing." Scroll to the methods note: "Every run writes this: what was loaded, which rules fixed what, and what we can't know." Open **Show the SQL** for one cleaning rule.

**1:30 Who is taking our share? (45 s).** "We're down 1.9 dollar-share points in a flat category. Private label is the only brand gaining, up 2.8. The panel says 47% of Maple Hearth's lost volume went to private label." Point at the note: "This compares like for like. Two weeks with no prior-year match are left out, and it says so."

**2:15 Which promotions pay back? (60 s).** Start on the landing page's portfolio line: "640 events in the last 52 weeks: units up about 140%, but none paid back for us, and the retailer lost money on them too." Click through to hamburger buns at Northway Ontario. Point at the first tile: "A fifth of that extra volume came out of our own hot dog buns, and some from competitors, which the retailer doesn't gain either." Point at the last two columns: "This one shows the retailer's side, and this one the funding range where we'd both come out ahead. For these events there isn't one." Then open *What should we promote next year?*: "So the planner tries every week, depth and length for 2027 and keeps only events where both sides win. It's a short list of premium events, and this table says what fee would make the mainstream lines worth promoting." 

**3:15 Where do we grow? (20 s).** Back on the landing page, step 4. "Premium is the bright spot: Hearthstone ancient grains and sourdough are up about 10% like-for-like. And closing the top 25 distribution gaps is worth about $50K of margin to us in year one, after the retailer's cut and listing fees. I show it in margin, not the $377K of retail sales, because that's the number finance would ask for."

**3:35 Monday report (35 s).** Click *Build this week's report*. "One click, or a Monday 7 a.m. schedule, makes the PDF and this Excel file." Switch to Excel. "There's also a sales edition with no SQL or statistics, one page of talking points per retailer. Every number comes from code. If an LLM is switched on, it can only rephrase, and any changed number gets its text thrown out. The Assumptions & limitations sheet is always there."

**4:10 Ask a question (25 s).** Type "share by brand in Quebec last 13 weeks". "It writes one read-only SELECT and shows it before the result. I can edit the SQL and run it again."

**4:35 Close on a limit (20 s).** "One thing I'd flag: the planner assumes the lift holds for each week of a three-week event, because our history only has one-week promos. A real test in a few markets would settle it." If asked about seasonality: "The baseline already takes out season, holidays and weather; on summer buns that cut the lift error from about 45 points to 13." Then mention the Power BI export in one line: "It also exports a star schema and DAX measures, so this can live in Power BI."

## 10 likely stakeholder questions

**1. (Growth Intelligence lead) Why would my team use this next to Power BI?**
Power BI shows a clean model well. The pain comes earlier: mapping four vendors' files, catching duplicates and missing weeks, and working out why POS and shipments disagree. Growth Lens does that part in testable code, then exports a star schema and DAX measures so the result still lands in Power BI. [Confirmed: `make powerbi`]

**2. (Lead) You planted the problems. Isn't finding them circular?**
Yes, for the demo data, which is why the generator lists every one. The point is that the checks are general: a duplicate key, a gap in the calendar, an 11-digit UPC, or a stream drifting from its usual POS/shipment ratio gets flagged in any file. On real data I'd expect other problems too, and the rules are in plain SQL so they're easy to extend. [Confirmed: 10 quality tests]

**3. (Senior analyst) How is the promo baseline built, and what's wrong with it?**
It's the median of the previous 10 clean weeks (the window `make tune` chose). A clean week isn't on promo, isn't the week after one, and has no competitor promo or promo on our own sibling items in the same market. Missing weeks stay missing. Before it takes the median, it divides out season, holidays, weather, regular price and distribution, fitted on every brand's non-promo weeks, then multiplies the promo week's own index back in. Against the generator's true lift, that cut the typical error on summer bun promos from 45 points to 13. The window, the dip length and the season detail aren't my guesses: `make tune` picks them by how well they predict held-out weeks, and the dip test found one week, which is what the data has. Each lift and ROI carries a rough 95% range that includes the baseline's own error, and the totals' range also allows for an error every baseline shares, which `make tune` measures on held-out weeks. Weakness left: it assumes promo weeks share that bias, and on real data there's no truth to check it against. [Confirmed in code and tests; METRICS.md lists the limits]

**4. (Finance director) Your ROI depends on the assumptions. Why should I believe it?**
It does, so the tool doesn't stop at one ROI number. For each event it shows the lift needed to break even and the largest share of the discount we could fund at the lift we got. You can change the funding share, margins and fee on the trade-spend page and watch the answer move: at 50% funding the year's promotions lose us $292K; at 15% we'd make about $56K, but the retailer would then lose about $494K. That's the point: funding only moves money between us. Whether a promotion creates value for both sides is about depth, length, timing and which item, which is what the planner works on. [Confirmed: on screen and in METRICS.md]

**5. (Senior analyst / finance) How confident is the −1.2 elasticity, and did the increase pay?**
The 95% interval is −1.58 to −0.77, using Newey-West errors within each series. It's identified from one list-price change in March, so anything else that changed then could bias it. It recovers the generator's −1.4, but that's a sanity check, because the generator was built to fit the model. On margin: in regular weeks, units fell 12% but our margin rose about 5% after the increase, with unit cost held flat and no trend adjustment. So it cost volume and still paid. [Confirmed]

**6. (Finance director) Where did the "$50K" listing upside come from?**
For each gap: target distribution minus current distribution, times sales per point of distribution, times 52, cut by 25% when we're more than 10% dearer than competitors. That's retail sales. Then take off the retailer's 30% margin, apply our 38% gross margin and subtract a $2,000 listing fee. The list is ranked on that year-1 net margin, and 5 of the top 25 don't clear the fee. It ranks gaps; it isn't a profit forecast. The target (each item's 75th-percentile %ACV across markets) and the 25% cut are judgment calls, and the page says so. I'd use it to rank, not to forecast. [Assumption]

**7. (Skeptical engineer) What stops "Ask a question" from damaging the data?**
The SQL has to be a single SELECT on known tables with no write or file keywords. It runs on a separate in-memory DuckDB that attaches the model read-only, with file access off and settings locked, and a 500-row cap. A reviewer found a quoted-path trick that read a raw file; that's blocked and tested now. If it's hosted, an API key and a login sit in front of everything, uploads are capped, and loads and exports go to an audit log. [Confirmed: test_nlq.py, test_security.py]

**8. (Skeptical engineer) Can an LLM make up numbers in the report?**
Not by default: the commentary comes from templates filled by code. If the LLM rephrase is switched on, every number in its output is checked against the numbers it was given, and the rewrite is thrown away if any don't match. [Confirmed in code; not run with a live key]

**9. (Lead) How much of this did you write yourself?**
Answer honestly. [Assumption] This build was produced with an AI coding agent working from a detailed brief, then reviewed three times by a council of AI reviewers. Say that, then show what you can explain: the SQL in `/sql`, the baseline and ROI in `growthlens/metrics.py`, and the reasons in DECISIONS.md.

**10. (Skeptical engineer) What would it take to run on real data?**
A vendor calendar table, versioned deliveries for restatements, and a real product master with pack changes and UPC hierarchies. The mapping and quality layers stay; new layouts are saved once in the data hub. The Monday routine is already there: drop files in an inbox, `make weekly` loads them, and the issue register remembers what was acknowledged and by whom. [Assumption for the real-data parts]
