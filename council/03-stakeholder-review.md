# Council 03: stakeholder review

_Run 2026-12-19/20 with the llm-council skill. The five thinking styles were played by the people who would use and fund the tool (mapping below). 5 advisors in parallel, 5 peer reviews, 1 chairman. Sub-agents only. The peer-review step was interrupted by a usage limit and re-run in full the next day. Synthetic-data project._

_Wording edited on 2026-12-20: the project is framed as a working tool for a Growth Intelligence Analyst's day-to-day job, so references to a job search were reworded to the people who use its numbers. The advice and verdicts are unchanged._

# Council Verdict

## Where the Council Agrees

- **The promo numbers contradict each other, and every reviewer saw it.** Four of five advisors (A, C, D, E) found the same problem. The overview story card says buns lifted 158% against 227% needed, with 35% funding. The headline right below it says 139% against 319%, "0 paid back" and 23%. The promotions page says "2 of 14" paid back. The README and walkthrough each give a third set. All five peer reviews put this first.
- **Data quality and reconciliation are the strongest part.** The Lakeshore QC catch is what earns trust and a pilot.
- **The $404K upside can't be defended yet.** It is gross sales and ignores listing fees, and the case study says so itself. Four reviews call it the weakest number.
- **The SQL guard bypass is real.** Three reviews checked `growthlens/nlq.py`: a quoted file path gets past `guard()`, and the query returns raw syndicated rows.

## Where the Council Clashes

- **Fix the story or fix the trust problems?** The growth lead (D) wants the $404K upside on the landing page. Finance (A) and the analyst (E) say that puts the shakiest number in the most visible spot. **The trust side wins:** every reviewer called D's response the biggest blind spot.
- **Production readiness vs. a working demo.** The engineer (B) wants SSO, Docker, CI, upload caps and job queues. All five reviews say that standard is wrong for a demo stage. The exception is the SQL bypass: a colleague could find it live.
- **Sales vs. margin.** Finance says the tool measures sales, not profit, so it can't back the "hold price" or "renegotiate funding" advice. Sales wants plainer words, not more metrics. Both are right, for different audiences.

## Blind Spots the Council Caught

- **A second contradiction inside the app (from E).** The reconciliation table shows Lakeshore QC with 10 flagged weeks; the log and chart show 5. This is on the trust screen, the tool's best asset.
- **Two share figures with no explanation.** The overview says 36.7%, the share table says 31.4%. Without a label it looks like a bug.
- **The first audience is the lead who decides whether the team uses it.** The ranking should follow what shows up in a 10-minute demo.
- **Power BI and Excel were never checked.** The job names them, and `/api/powerbi` and `docs/POWERBI_GUIDE.md` exist, but no advisor opened them.
- **Nobody costed their fixes against the 2-hour budget.**

## The Recommendation

**Would the team adopt it?**
- **Growth Intelligence lead:** Yes, for the reconciliation work alone.
- **Senior data analyst:** Not yet. It would earn a pilot, but it can't be run on a Monday as is.
- **Finance director:** No. Its numbers stop at sales, short of margin.
- **Skeptical engineer:** No, while the SQL bypass and missing authentication are open.
- **Sales account manager:** Partly. They would forward the headline bullets but not open the app.

**Top 5 fixes, ranked by impact:**

1. **One promo story, with the scope on every figure.** Label each figure: "one line, one market" or "all 148 events". Make the overview, the promotions page, the README and the walkthrough agree, and settle the "0 vs 2 of 14" conflict. *About 45 minutes. Fits.*
2. **Close the SQL bypass.** Run user SQL on a connection with `enable_external_access=false`, lock the configuration, and add a test for quoted paths. *About 30 minutes. Fits.*
3. **Fix the Lakeshore QC 10 vs 5 mismatch in the reconciliation table.** *About 20 minutes. Fits.*
4. **Plain-language pass on the overview and the report.** Lead with the plain sentence, e.g. "a 1% price rise loses about 1.3% of units", and put the stats in brackets. Label 36.7% as "Maple Hearth + Hearthstone". Replace "check these before quoting" with "Lakeshore QC Sept–Oct POS: don't quote". *About 30 minutes. Fits.*
5. **Margin honesty.** Label the $404K as gross sales, before listing fees. Show the white-loaf price increase in gross-margin dollars before and after, not only elasticity. *Labels take 10 minutes; the margin view is about 1 hour. Over budget if all five are done in full.*

Fixes 1–4 come to about 2 hours. Fix 5's labels can fit; the full margin view goes to the next round.

Deferred: growth tile on the landing page, `make weekly`, feed freshness panel, a log that remembers past issues, authentication and Docker, editable assumptions. All are worth doing, but none should come before the five fixes.

## The One Thing to Do First

- **Make the promo numbers agree and put the scope on each one.** It was the #1 fix in four of five advisor lists and in all five reviews. It takes under an hour. Until it's done, finance, sales and the analyst won't trust any other number on the screens.

---

## Council 3 framed question: stakeholder review

## The question

"Would your team adopt this? What are the top 5 fixes, ranked by impact?"

## Who is reviewing

The llm-council skill uses five advisors with different thinking styles. For this review each style is played by a person who would use or fund the tool:

| Thinking style | Played by |
|---|---|
| The Expansionist (upside) | **Growth Intelligence lead**: owns the team's weekly insight work and decides what the team adopts |
| The Executor (can we run it Monday?) | **Senior data analyst**: would run it every week and maintain the data feeds |
| The First Principles Thinker (what problem is this really solving?) | **Finance director**: funds tools and trade spend, cares whether numbers can be acted on |
| The Contrarian (what will fail?) | **Skeptical engineer**: would have to host, secure and support it |
| The Outsider (fresh eyes) | **Sales account manager**: receives the Monday report and the numbers, no analytics background |

## Context

**The role behind the tool:** Growth Intelligence Analyst at a Canadian bakery CPG company (Etobicoke, ON): combine NielsenIQ, Numerator, retailer POS and internal sales data; clean, validate and reconcile; analyze sales, share, pricing, promotions and consumers; build dashboards and recurring reports; present findings with assumptions and limits. Tools: SQL, Python and/or Power BI, Excel, statistics.

**What it is:** Growth Lens, a web app (Next.js + FastAPI + DuckDB) built for a Growth Intelligence Analyst's day-to-day work. All data is synthetic, for a fictional bakery, with data problems planted on purpose. It runs locally with `make dev`; it is not hosted. Two earlier council runs already shaped it (demo storyline; metric fixes).

**Read these (all in /home/claude/growth-lens; read-only, edit nothing):**
- `README.md`
- `docs/CASE_STUDY.md`
- `docs/DEMO_WALKTHROUGH.md`
- Screenshots in `docs/screenshots/` (PNG images; open with the Read tool): `overview.png`, `quality.png`, `share.png`, `promotions.png`, `weekly-report.png`, `ask-answered.png`, `sales.png`, `pricing.png`, `opportunities.png`, `data-hub-mapping.png`. Look at least at the first six.

## What's at stake

If the people who would use and fund it wouldn't adopt it, the demo fails however good the code is. The builder can spend about 2 hours on fixes before the next review, so the ranking must reflect impact for these stakeholders.

---

# Advisor responses

### The Expansionist (Growth Intelligence lead)
Yes, my team would adopt it. Its biggest value is buried, though: the tool spends its first screens on problems and keeps the growth story at the end of the menu.

The reconciliation screen alone earns adoption. Catching Lakeshore Quebec's 43% drop in POS against shipments before someone reports it as a collapse saves us real credibility. But "This week's story" opens with what's going wrong: −5.7% sales, −2.0 share points, 0 promos paid back. The $404K in distribution upside and Hearthstone's +11% growth only appear under "Also built → Where can we grow?" That ordering sells us short.

Top 5 fixes, ranked by impact:

1. **Put growth upside on the landing page.** Add a fifth KPI tile, "$404K listing upside, top gap English Muffins at ValuMax $52K," next to the share-loss tile. Then the story moves from a $585K loss to a plan for winning back about two-thirds of it.
2. **Make one number for promotions.** The step 3 card says buns had +158% lift against +227% needed, with 35% funding to break even. The headline below says 148 events had 139% lift against 319% needed, and 0 paid back. The walkthrough script says "about 160%… a third," while the README says about 140% against about 300%. These figures cover different scopes, but they read as contradictions, and a contradiction undermines the best negotiation lever we have.
3. **Turn the opportunities table into an action list.** Group it by retailer ("ValuMax: $98K across 2 lines") so an account manager can take one page into a buyer meeting.
4. **Put the "So what" actions in the Monday report.** The case study recommends holding price on white loaf, negotiating funding down to 25%, and shifting spend to Hearthstone listings. The weekly report only describes what happened. It should end with these three actions.
5. **Add a Hearthstone growth view.** Premium is the one part of the business that's growing, and the Gainers table shows Hearthstone at +0.3 points. It deserves its own story step, not a single row in a table.

The trust layer is already strong. The next two hours should go to making the growth upside the first thing people see.

### The Executor (Senior data analyst)
Would my team adopt it? Not yet. The quality screen and the data hub would earn a pilot, because they do the part of my week that actually hurts. But I can't run this on a Monday as it stands. Nothing tells me what arrived, what's late or what changed since last week, and the promo number changes depending on which panel you read.

Top 5 fixes, ranked by impact:

1. **Use one promo number everywhere.** On the overview, the story card says lift +158%, break-even +227%, 35% funding. The headlines below it say 139%, 319%, 0 paid back, 23%. The README says ~140/300/a quarter, and the walkthrough says ~160/230/a third. Sales will quote whichever one they saw first. Label the scope of each one (one line and market, or all events) or drop one of them.

2. **Make the discrepancy log remember.** The same 10 issues come back every run. Missing weeks from August 2025 are still "high". I need New, Recurring and Acknowledged, with an owner. Also fix the reconciliation table: it shows Lakeshore QC with 10 flagged weeks at ratio 0.96, while the log and the chart say 5.

3. **Add a feed freshness panel.** For each source show the last week loaded, the date the file arrived and whether it's late. Syndicated, POS and shipments don't land on the same day, and the report currently says "week ending 2026-12-12" for all of them.

4. **Give me a one-command Monday run.** Today it's manual uploads, and `make dev` rebuilds the synthetic data. Add an inbox folder and `make weekly` that loads with saved mappings, runs the checks and builds the report. The hub also needs to say whether the Lakeshore resend file appends to or replaces that week.

5. **Make the report caveats specific and add a "since last Monday" section.** "10 issues, 6 high" tells sales nothing. Name the affected banners and weeks next to the headline they touch, and list which numbers moved since last week's report.

### The First Principles Thinker (Finance director)
No, not in its current form. Strip away the screens and the question a finance director funds a tool to answer is "where do I move the next trade dollar, and what does that do to gross margin?" Growth Lens measures sales. It doesn't measure profit. The data cleaning and reconciliation are real work. Every decision number still stops one step short of something I could sign.

Top 5 fixes, ranked by impact:

1. **Settle on one promo story.** The overview headline gives 148 events, 139% median lift, 319% break-even, 0 paid back and 23% funding. The step-3 card on the same page gives 158% / 227% / 35%. The case study gives 640 events, 142% / 301% / 25%. Each set uses a different scope, and none of the screens says so. Three versions means I trust none of them. Label the scope on every figure, or show one portfolio-level view.

2. **Put a portfolio trade-spend P&L on the promotions page.** The page shows "$26K spend, ROI −14%" for one line in one market. I need total spend, total margin lost, and the dollars saved if funding were renegotiated to the break-even share. That's the number I take into the negotiation.

3. **Measure the price increase in margin dollars.** "Did the price increase hurt?" is answered in volume (elasticity −1.31). Volume falling more than price rose doesn't prove we lost money. Show gross margin before and after, or the "hold price on white loaf" advice isn't backed up.

4. **Turn the $404K of opportunities into net figures.** "Upside / yr" is gross sales. Convert it to margin and subtract listing fees. The case study admits those fees are ignored. That's the line I'd challenge first.

5. **Make assumptions editable on screen.** Let me change the funding share, margin and fee per event and watch ROI and break-even update. A sensitivity table sitting in METRICS.md won't change my mind in a meeting.

Fixes 1 and 3 fit within the 2-hour budget. They decide whether finance believes anything else on the screens.

### The Contrarian (Skeptical engineer)
No. In its current state I wouldn't host it, even on our internal network. The analytics are fine. The hole is in the plumbing.

1. **The SQL guard can be bypassed, and I proved it.** `nlq.guard` is a regex. Its table check only matches unquoted names, so a quoted file path gets through. I sent `{"sql": "SELECT * FROM 'data/raw/syndicated_market.csv'"}` to `ask()` and it returned 500 raw rows. DuckDB's replacement scans will read any CSV, Parquet or JSON file the process can see, and glob patterns work inside the string too. With real NielsenIQ or retailer POS extracts on disk, that is a licensing breach. Fix: run user SQL on a connection with `enable_external_access=false` and lock the configuration, then add a test for quoted paths.

2. **There is no authentication anywhere.** `POST /api/pipeline/run`, `/api/report`, `/api/powerbi` and `/api/hub/commit` are open to anyone who can reach port 8000. `render.yaml` would also expose the API directly on a public URL. Fix: put the app behind our SSO (Entra ID) or at least an API key, and bind uvicorn to the loopback address.

3. **Uploads have no limits.** `hub_preview` writes the whole stream to `data/pending/`, with no size cap and no clean-up, then parses it. If someone sends an oversized file, the box fills up or runs out of memory. Fix: cap the size, delete pending files after a set time, and limit how often uploads are accepted.

4. **Everything runs synchronously, one worker, and nothing is audited.** A rebuild blocks the request, and two people committing at once race each other. Nothing records who loaded which file, and the discrepancy log doesn't count as an audit trail. Fix: add a lock around `pipeline.run`, write an audit log entry for every load and export, and return a job ID instead of waiting.

5. **It runs nowhere real.** It's `make dev` with `--reload` on a laptop, with no Dockerfile and no pinned Node lockfile check in CI. Its 43 tests passed while finding 1 was open, which tells me they don't test security. Fix: add a Dockerfile, CI that runs pytest plus a security test, and a production start command.

Fixes 1 and 2 fit in the 2-hour budget. Without them the answer stays no.

### The Outsider (Sales account manager)
Partly. I'd forward the headline bullets to my buyers. I wouldn't open the app. Every page reads like it was written for the person who built it, not for someone walking into a retailer meeting.

Top 5 fixes, ranked by impact:

1. **Make the promo numbers agree.** The overview story says hamburger buns lifted +158%, needed +227%, and could fund 35%. The headline bullet right below says median lift 139%, break-even 319%, "so 0 paid back," and 23% funding. The promotions page says "2 of 14" paid back. I can't tell a buyer "zero" and "two" in the same week. Put the scope on every number, or show one number.

2. **Translate the jargon.** "Elasticity −1.31 (95% CI −1.67 to −0.94)," "%ACV 26 vs a target of 93," "like-for-like," "baseline," "post dip." I don't know what any of these mean. Write the plain sentence first, like "a 1% price rise loses about 1.3% of units." Put the stats in brackets after it, or drop them.

3. **Explain the two share numbers.** The overview card says our share is 36.7%. The share table says Maple Hearth is 31.4%. One line saying "36.7% = Maple Hearth + Hearthstone" would fix it. Right now it looks like an error.

4. **Add a "what to say to the retailer" line for each banner.** For example: "ValuMax: pitch English Muffins 6pk, worth about $52K a year." I need a talking point I can use, not "148 promo events."

5. **Stop handing the data-quality warning to me.** "Check these before quoting POS numbers" puts the job on the reader. Tell me which numbers are safe to quote this week. "Lakeshore Quebec Sept–Oct POS: don't quote" is enough.

Leave "Ask a question, see the SQL" out of the sales version. Nobody on my team reads SQL.

---

# Peer reviews

Letter key: A = Finance director (First Principles), B = Skeptical engineer (Contrarian), C = Sales account manager (Outsider), D = Growth Intelligence lead (Expansionist), E = Senior data analyst (Executor).

### Review 1
**1. Strongest: B.** It is the only response that brings new, checkable evidence: a working exploit plus a one-line fix. I read the code to check it. In `growthlens/nlq.py`, `guard()` only finds table names that match `[a-z_]\w*` after FROM or JOIN, so a quoted path like `FROM 'data/raw/x.csv'` gets through. The FORBIDDEN list blocks `read_csv` but not DuckDB's replacement scans. If a colleague types that query, the demo is over. E comes a close second: it is the only response to find a contradiction inside the app (the reconciliation table shows 10 flagged weeks for Lakeshore QC, the log shows 5), and its Monday-run fixes are realistic.

**2. Biggest blind spot: D.** It calls the trust layer "already strong" and wants the $404K upside as the first tile on the landing page. A shows that figure is gross sales with listing fees ignored, and E shows the reconciliation doesn't agree with itself. D would put the weakest number in the most visible spot.

**3. What all five missed:**
- **Power BI.** The job asks for it and the repo has `/exports` plus `docs/POWERBI_GUIDE.md`. No one opened them.
- **The real audience.** This is at a demo stage, not ready to roll out. The two hours should go to what the Growth Intelligence lead sees in a 10-minute demo, which makes most of B's hosting fixes (#2–5) and E's #3–4 lower priority.
- **Real feeds.** No one asked whether the app's mappings would hold up against the actual NielsenIQ, Numerator or retailer POS file layouts.

### Review 2
**1. Strongest: E (Senior data analyst).** It's the only response grounded in running the tool week after week. It found a real internal inconsistency: the reconciliation table shows Lakeshore QC with 10 flagged weeks, while the log and chart show 5. Its fixes (feed freshness, discrepancy log that remembers, `make weekly`, "since last Monday") turn a demo into a routine. B comes a close second. Its SQL bypass holds up: `nlq.guard`'s table regex needs an unquoted name starting `[a-z_]`, so a quoted file path gets through. But it judges a local demo by production-hosting standards.

**2. Biggest blind spot: D (Growth Intelligence lead).** It says "yes" and spends the two hours on reordering and storytelling. It never looks at whether the numbers are right (margin vs sales, the 10-vs-5 mismatch, gross upside before listing fees) or at security. Putting the $404K in front makes it the first number challenged, and A shows that figure is gross and can't be defended yet.

**3. All five missed:**
- **Power BI and Excel.** The role names them, and a real team would ask why this isn't built in the tools they already use.
- **The real audience.** It's the lead deciding whether to adopt it, not every future user. Fixes should be ranked by what the demo shows.
- **The 2-hour budget.** Nobody costed their fixes. Four of five agree on one promo number with its scope labelled; that is the clear first fix.

### Review 3
**1. Strongest: E.** It is the only response that tests the tool against a real Monday. It finds a new defect that nobody else caught: the reconciliation table shows Lakeshore QC with 10 flagged weeks, while the log and the chart show 5. Its fixes (feed freshness, issue memory, `make weekly`) are what turns a demo into a habit. B is a close second. Its bypass is real: in `growthlens/nlq.py`, `guard()` only matches unquoted table names, so `FROM 'data/raw/…csv'` gets through. But B's fixes don't tell anyone whether the team would adopt the tool.

**2. Biggest blind spot: D.** It says "yes" and calls the trust layer "already strong", but E shows the trust screen contradicting itself. D also ranks a marketing tile above the promo contradiction that A, C and E treat as the deciding issue. It never mentions margin, which A shows decides whether finance acts on anything.

**3. What all five missed:** none compared Growth Lens with what the team already uses. The role names Power BI and Excel. No one asked why the team would adopt a separate Next.js app instead of the Power BI export (`/api/powerbi`). No one ranked the fixes across all five stakeholders to fit the 2-hour budget either. The overlap is clear: making the promo figures agree is #1 for four of the five, and it is cheap. Finally, no one noted that the first audience is a lead who knows the real feeds, so the synthetic data has to look like real NielsenIQ and Numerator data.

### Review 4
1. Strongest: E (senior data analyst). It is the only response that tests the claim "this replaces my Monday work" against how the work actually happens: feed freshness, a discrepancy log that remembers past runs, a one-command weekly run, and whether a resend file appends or replaces. It also caught a real internal contradiction: the reconciliation table shows 10 flagged weeks for Lakeshore QC, while the log and chart show 5. Every fix it proposes is concrete and easy to check. B comes a close second: its guard bypass holds up, because the regex in `growthlens/nlq.py` only matches unquoted table names.

2. Biggest blind spot: D (Growth Intelligence lead). It answers "yes" and wants $404K moved onto the landing page, but that figure is gross sales. The case study admits it "ignores listing fees and shelf space," and A flags it as the first number finance would challenge. Putting an unvetted figure at the top would weaken the trust layer that D itself calls the tool's strongest asset. D also skips security and how the tool would be run week to week.

3. What all five missed: the person who actually decides is the lead, not each adopter. No response combines its fixes into a 2-hour plan, even though the promo-number fix appears in four of the five lists. None asks whether the tool fits the team's existing Power BI and Excel workflow (there is an `/api/powerbi` export) rather than adding another app to maintain.

### Review 5
**1. Strongest: E (Senior data analyst).** It ties every fix to the weekly work the job description lists (reconcile, validate, recurring reports). It is also the only response to find a second contradiction: the reconciliation table shows Lakeshore QC with 10 flagged weeks, but the log and chart show 5. Its fixes (feed freshness, a log that remembers past issues, "since last Monday") turn a demo into something you could run every week. B is a close second. Its exploit is real: `guard()` in `growthlens/nlq.py` only matches unquoted `FROM`/`JOIN` names, so a quoted file path gets through. But security hardening matters less at the demo stage.

**2. Biggest blind spot: D.** Its top fix puts "$404K listing upside" on the landing page. That figure is gross sales, and the case study itself says it "ignores listing fees and shelf space" (CASE_STUDY.md:46). A already flags this as the first line finance would challenge. D would put the weakest number at the top of the landing page. D also says "yes, adopt" without dealing with the jargon C raises.

**3. What all five missed:** The first audience is the lead deciding whether the team adopts it. Nobody asked how a new reader gets from the README to the proof in 60 seconds with no hosted link. Nobody noticed that the promo-scope fix (raised by A, C, D and E) is one fix that should take most of the 2 hours, ahead of everything else.
