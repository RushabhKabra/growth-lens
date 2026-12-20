# Council 01: what to build

_Run 2026-12-19 with the llm-council skill: 5 advisors in parallel, 5 anonymized peer reviews, 1 chairman. All sub-agents (no external API key). Synthetic-data project._

_Wording edited on 2026-12-20: the project is framed as a working tool for a Growth Intelligence Analyst's day-to-day job, so references to a job search were reworded to the people who use its numbers. The advice and verdicts are unchanged._

# Council Verdict

## Where the Council Agrees
- **Keep the web app and the current stack.** All five say switching to an extension or CLI now would cost weeks and win nothing. The form debate is settled.
- **Eleven features in 5 minutes is a tour, not a demo.** Four of five advisors say the demo should follow one storyline with reconciliation (B) at its center. They put it as: "POS down 40%, syndicated or shipments flat. Here's why, and here's the methods note."
- **The report (I), with its Assumptions & limitations section, is the payoff.** It is the closing step in nearly every proposed flow.
- **"Opens from a link" is unproven.** Contrarian, Outsider and Executor all point out that `make dev` contradicts it. A hosted demo plus a recorded fallback is required.
- **Plant a specific, believable error in the synthetic data**, such as a retailer calendar offset or a cases-vs-units mismatch, so the reconciliation finds something real.
- **Hide the rest, don't delete it.** Keep the other features as Q&A answers, not demo slides.

## Where the Council Clashes
- **Power BI export (K): lead with it or hide it?** The Contrarian and Expansionist say K is the only feature that fits the team's real workflow ("why run a second BI tool?"). The Executor hides it. Both are reasonable: K answers the strongest objection but adds nothing visual to the story. Resolution: one spoken line, no screen time.
- **Opportunity finder (H): closer or cut?** The Expansionist says it's the only feature that puts a dollar figure on growth. All five reviewers rejected this: a "$X upside" built on data the candidate invented is the easiest number in the demo to attack.
- **Full-stack signal.** The Contrarian says Next.js and TypeScript show skills the posting didn't ask for. Everyone else says keep them. Both are right: keep the stack, but show the SQL and Python, not the React.

## Blind Spots the Council Caught
- **The analyst's own SQL and Python are never shown.** The role depends on those skills. Open /sql and the statsmodels fit on screen at least once.
- **Excel is missing.** The posting lists it, and no advisor showed the Excel output of the report (I).
- **The rigged-data attack cuts both ways.** Publish the data generator so the planted discrepancies are open and deliberate, not hidden.
- **The posting was never verified.** REQUIREMENTS.md rests on a summary of a page that could not be fetched.
- **End on judgment.** Show one case where the tool's answer is uncertain and explain why. That is the clearest proof of "assumptions and limits."
- **Ask the lead which pain hurts most** (reconciliation, promos or share) and lead with that thread.
- **Defend every design choice.** Add a short decisions/trade-offs page to the repo. The "NielsenIQ data-processing background" hook one reviewer raised is the analyst's own history to use or skip.

## The Recommendation
- **Form:** Web app, hosted (Vercel for Next.js, Render or Fly for FastAPI, DuckDB file baked in), with a recorded 5-minute video as backup.
- **Stack:** Keep it unchanged: DuckDB with visible /sql, Python (pandas, statsmodels), FastAPI, Next.js + TypeScript, pytest + Playwright.
- **Demo MVP, one storyline, under 4:30:**
  1. **B, reconciliation (60s):** the planted POS vs syndicated discrepancy, drill-down, auto methods note.
  2. **C + D, sales and share (60s):** share lost at Retailer X and who took it.
  3. **F, promotions (60s):** lift, post-promo dip, ROI.
  4. **I, weekly report (60s):** PDF and Excel, Assumptions & limitations visible.
  5. **J, plain-English SQL (30s):** a question with its SQL shown, as proof of SQL skill.
- **Kept but not shown:** A, E, G, H, K stay built for Q&A. Mention K in one sentence ("drops a star schema into your Power BI").
- **Rename screens by the question they answer** ("Why don't our numbers agree?"), not by module letter. Put "fictional bakery, synthetic NielsenIQ-style data" on the landing screen.
- **Prepare two-sentence defences** of the elasticity CI and the promo baseline method.

## The One Thing to Do First
Deploy the app with the planted reconciliation discrepancy preloaded and a demo-mode landing page that opens on the B flag. A link that works and opens on the strongest story fixes the biggest risk before anything else.

---

## Council 1 framed question: what to build

## The decision

For a Growth Intelligence Analyst at a Canadian bakery CPG company, should this tool be a web app, a Chrome extension or a desktop/CLI tool? Which stack? Which features make the MVP so that a Growth Intelligence team sees its value in a 5-minute demo?

## Context

**The role** (Etobicoke, Ontario; posting summary, the live page could not be fetched):
- Combine NielsenIQ, Numerator, retailer POS and internal sales data
- Clean and validate data, investigate discrepancies, document methods
- Analyze sales, market share, pricing, promotions and consumer trends to find growth opportunities
- Build dashboards, recurring reports and automated processes
- Present findings with their assumptions and limits
- Tools: strong SQL, Python and/or Power BI, Excel, statistics

**Who builds it and why:** one analyst building the tool a Growth Intelligence Analyst needs for the day-to-day job. They must be able to explain every part. All data is synthetic (a fictional bakery, "NielsenIQ-style" files, never real data).

**Candidate features:**
- A. Data hub: upload CSV/Excel, auto-map columns to one model (product, geography, retailer, week), save mappings
- B. Data quality and reconciliation: rule checks, POS vs syndicated vs shipments variance, drill-down, discrepancy log, auto methods note per run
- C. Sales performance: $, units, YoY, contribution by brand, retailer, region
- D. Market share: share change, gainers/losers, who took our share
- E. Pricing: average price, price gaps, log-log elasticity with CI
- F. Promotions: baseline vs incremental, lift, ROI, post-promo dip, promo calendar
- G. Consumer panel: penetration, buy rate, switching
- H. Growth opportunity finder: SKU x retailer gaps ranked by $ upside
- I. Automated weekly report: PDF + Excel, headline insights, required Assumptions & limitations section; an LLM may only rephrase given numbers
- J. Ask in plain English: question -> read-only SQL over DuckDB, SQL always shown
- K. Power BI export: star schema Parquet/CSV, DAX measures, guide

**Default stack** (keep unless there is a strong case): web app (opens from a link, nothing to install); DuckDB with SQL kept visible in /sql; Python (pandas, statsmodels); FastAPI; Next.js + TypeScript + a chart library; pytest + Playwright; one command `make dev`.

**Current state (fact):** a first version already exists with all of A-K built on the default stack, 35 pytest + 18 Playwright tests passing, and it is on GitHub. The question is whether the form, stack and MVP cut are right, and what to change, not whether to start.

**Requirements table:** REQUIREMENTS.md in the repo maps each duty to a pain point, feature and priority (MVP = A-F + I; v2 = G, H, J, K).

## What's at stake

The demo is 5 minutes in front of a Growth Intelligence lead. If the form or MVP cut is wrong, the analyst spends the demo on the wrong things, or the reviewer sees an over-built toy instead of a tool their team would use.

---

# Advisor responses

### The Contrarian
The fatal flaw: you built a product for a team that already has one. A Growth Intelligence team at a CPG bakery already runs Power BI, NielsenIQ's Connect/Discover portal, and Numerator's own dashboards. Your app copies all three with a weaker UI. The lead won't ask "would my team use this?" They'll ask "why would we run a second BI tool next to Power BI?" Right now K, the Power BI export, is the only feature that fits their real workflow, and you've filed it under v2. That's backwards.

Second flaw: eleven features in five minutes works out to about 27 seconds each. That's a tour, not a demo, and it reads as "over-built toy." It also creates a trap: they'll quiz you on the elasticity CI, the promo baseline method, and the attribution of share loss to gainers. With A-K all live, every one of those is attack surface you have to defend under pressure.

Third: the web app plus FastAPI plus Next.js plus Playwright stack tells them "I'm a full-stack developer." The posting asks for SQL, Python, Power BI and Excel. You're showing off skills they didn't ask for and hiding the ones they did. A TypeScript front end is your code, not theirs. Nobody on that team will maintain it.

Fourth: "opens from a link, nothing to install." Does it actually? If it isn't deployed, that promise is false. If it is, who's paying for hosting? And corporate laptops often block unknown domains, so if the link dies mid-meeting, you're done.

Fifth: synthetic data shapes the result. If you generated it, your reconciliation "finds" discrepancies you planted. A sharp lead will ask exactly that.

What to change: open with B, reconciliation plus the methods note. That's the most painful duty and it's credible. Follow with one deep analysis (F, promo ROI with the post-promo dip), then land it in Power BI through K. Demo J for 30 seconds because the visible SQL proves SQL skill. Hide everything else. And have a local fallback (a recorded video plus `make dev`) in case the link fails.

### The First Principles Thinker
You're asking the wrong question. "Web app vs extension vs CLI, and which stack" is an engineering question. The real question is: what single thing does a Growth Intelligence lead need to believe about this candidate after 5 minutes? The answer: "this person can be trusted with our numbers." That's the whole job. Every duty in the posting (combine, clean, reconcile, document, state assumptions) is about trust before it's about insight.

So the product isn't an 11-module analytics suite. It's a tool that answers one painful question: **"Why don't our numbers agree, and which one should I believe?"** That's feature B, with A as its intake. Everything else is a commodity. The lead already has Power BI dashboards for sales, share and pricing (C, D, E). NielsenIQ and Numerator sell promo lift and panel reports (F, G). Your versions are weaker copies of tools they already pay for, built on synthetic data. Show them and you look like the "over-built toy."

Look at what you have: A-K all built, 53 tests. That's the sign of building to a feature list, not to a problem. Five minutes can't hold eleven features. It can hold one story: "Here are four messy files. Here's the discrepancy: POS down 40%, shipments flat. Here's the drill-down to the cause (a retailer calendar offset, a case/unit mismatch). Here's the methods note it wrote." Then one hop: the reconciled data drives a weekly report (I) with assumptions printed on it. Done.

Form and stack hardly matter. A web app from a link is fine, so keep it and stop debating it. The change that matters is cutting the demo, not the code. Hide C-H and J-K behind "also built" and only show them if asked. Plant a believable, specific data error in the synthetic files so the reconciliation finds something real. Trust is won by one discrepancy found live, not by eleven modules.

### The Expansionist
The form question is mostly settled: a web app from a link wins a 5-minute demo. The bigger miss is the framing. You're treating this as "a tool with 11 features." Treat it as "your team's Monday morning, automated." That's what gets it used.

**Reorder the demo around one story, not features.** Open with a deliberate mess: POS shows the brand down 40%, syndicated shows it flat. The tool reconciles it (B), finds the cause (a missing banner week or a cases-vs-units error), corrects the share number (D), and writes the Monday report on its own (I), with the assumptions printed. That's 3 minutes, and it shows the core duties of the role in one flow. Every other feature is a 15-second "and it also does..."

**Promote H (Opportunity finder) to MVP, and make it the closer.** It's the only feature that names a dollar figure for growth. The job title has "Growth" in it. "Here are the top 5 SKU x retailer gaps, worth $X a year" is what a Growth Intelligence lead remembers after you leave. Burying it in v2 undersells it badly.

**J (plain-English SQL with the SQL shown) is the attention-getter. Show it for 20 seconds.** It shows SQL skill and AI fluency together, which is a rare combination for this role.

**K (Power BI export) is the bridge into their stack.** Say: "Your team lives in Power BI, so this drops a star schema into it on day one." That changes the story from "outsider's toy" to "fits our workflow."

**The bigger upside:** this isn't only a one-off tool. With synthetic data built for any category, it becomes a reusable "CPG analyst starter kit." Re-skin it for dairy or snacks and you have a template for any CPG insights team. Host a demo link so colleagues can click it before a meeting.

### The Outsider
Reading this cold, the first thing I notice is that the question is about form and stack, but the doc already says all 11 features are built, tested and on GitHub. So the real risk isn't picking the wrong framework. It's that you know this tool too well to see it the way a stranger will.

Some places where the curse of knowledge shows:

1. **The letters A-K mean nothing to the reviewer.** A Growth Intelligence lead won't think "feature B." They'll think "why doesn't our Nielsen number match our POS number?" Each screen has to be named after the question it answers, not the module it is.

2. **"Synthetic" has to be explained in the first 10 seconds.** Otherwise they'll sit there wondering whether the data is real, how you got it, and whether the numbers mean anything. Say "fictional bakery, NielsenIQ-style files I generated" on the landing screen and keep it visible.

3. **"`make dev`" and "opens from a link" contradict each other.** Is there a hosted URL or not? If colleagues can't click it after the meeting, a web app is no better than a CLI. A deployed link they can open on their own is the actual reason to pick a web app. Without one, the question of form is moot.

4. **Eleven features in five minutes is about 27 seconds each.** That's a feature tour, and nobody remembers a tour. An outsider remembers one story: "The POS and syndicated numbers disagreed by 8%. Here's the log of why, here's the corrected share, here's the promo that actually lost money, here's the weekly report it produced." That's B → D → F → I as a single thread. Everything else goes behind a "there's more" tab.

5. **Terms like "log-log elasticity with CI", "star schema" and "DAX measures"** mean nothing to someone who hasn't lived in your head. If the reviewer can't repeat what the screen means in plain words, it didn't land.

Keep the stack. Fix the first screen, the hosted link and the single storyline.

### The Executor
Stop debating the form. It's built, it's tested and it's on GitHub. Switching to a Chrome extension or a CLI now would cost weeks and gain nothing for the people using it. Keep the web app. The one real problem is "opens from a link". If the plan is `make dev` on a laptop in a meeting room, that's a liability: Docker hiccups, a port clash or bad wifi, and the demo dies in minute one. Monday's job: deploy it with the synthetic data preloaded (Render or Fly for FastAPI, Vercel for Next.js, DuckDB file baked in). Then record a 5-minute screen capture as a fallback.

On the MVP cut, the question is what fits in 5 minutes, not what's built. Eleven features is a tour, not a demo. Run one storyline in this order:
1. **B, 60s:** "POS says down 40%, shipments flat." Show the reconciliation flag, drill into it and open the auto-written methods note. This is the analyst's daily pain, and nobody else's portfolio has it.
2. **C+D, 60s:** the real driver. We lost share at Retailer X, and here's who took it.
3. **F, 60s:** the promo that caused it. Lift, post-promo dip, ROI.
4. **I, 60s:** one click makes the Monday PDF + Excel, with the Assumptions & limitations section visible.
5. **J, 30s, only if asked:** a plain-English question, with the SQL shown.

A, E, G, H and K stay built but go unmentioned unless the reviewer asks. They're answers for the Q&A, not demo slides.

This week:
- Write the demo script with exact clicks and seed the synthetic data so the reconciliation discrepancy is obvious.
- Add a "demo mode" landing page that starts on the B flag.
- Time 3 run-throughs, and cut anything that pushes it past 4:30.
- Make sure the analyst can explain the elasticity CI and the baseline method in two sentences each, because someone will ask.

---

# Peer reviews

Anonymization key: A = The Outsider, B = The Contrarian, C = The Executor, D = The First Principles Thinker, E = The Expansionist.

### Review 1
**1. Strongest: C.** It is the only one you can act on right away. It gives a timed storyline (B → C+D → F → I, then J if asked, all under 4:30). It makes the hosted link concrete (Render/Fly plus Vercel, with the DuckDB file baked in) and adds a recorded fallback. It also has a "this week" list: seed an obvious discrepancy, start demo mode on the B flag, and rehearse two-sentence answers on elasticity CI and baseline. It keeps the built work as Q&A ammunition instead of throwing it away.

**2. Biggest blind spot: E.** It adds scope to a demo that is already too crowded. It promotes H, pitches J and K, and floats a re-skinnable "starter kit", but never says how all that fits in 5 minutes. It also skips the planted-data problem that B raises: H's "$X a year" upside comes from synthetic numbers the candidate made up himself. A sharp lead will discount it.

**3. What all five missed:**
- **The analyst's own Python and SQL.** No response asks the analyst to open /sql or a notebook and walk through a query or the statsmodels fit himself. The role depends on SQL and Python skill, not app polish.
- **Excel.** The posting lists it, and no response showed I's Excel output or an Excel-native view.
- **The team's real data.** No response proposed asking what discrepancy the team hit last month and mapping it live, which would beat any planted case.
- **What happens after the demo.** No one planned a one-page leave-behind (README or demo GIF) for the reviewer to share internally.

### Review 2
**1. Strongest: C.** It's the only response that turns the shared insight into something you can do. The others mostly agree on the core point: 11 features in 5 minutes is a tour, so build the demo around one reconciliation story. C adds a timed script (B, then C+D, F, I, with J only if asked), a deploy target (Render/Fly plus Vercel, with the DuckDB file baked in), a demo-mode landing page, a recorded fallback and three timed run-throughs. It also flags the Q&A risk on the elasticity CI and the baseline method.

**2. Biggest blind spot: E.** It pushes the demo the wrong way. It promotes H and gives J and K stage time on top of the B→D→I story, which fills the 5 minutes again. It never deals with synthetic data: a "$X a year" upside built on invented data is the easiest number to attack. It also says nothing about defending the methods, and its "starter kit" upside is about the candidate, not the reviewer.

**3. What all five missed:**
- **The analyst's own NielsenIQ data-processing experience.** Making that the opening hook would be more credible than any feature.
- **How the code shows in a technical round.** A reviewer may open the repo, so the quality of /sql and of the notebooks matters as much as the UI.
- **The full posting.** It couldn't be fetched, so the cut rests on a summary. Checking the real posting should come before re-cutting the MVP.

B alone raised planted discrepancies, but nobody suggested publishing the data generator as an answer to that.

### Review 3
1. **Strongest: C.** It's the only one that turns the shared point (one storyline, not a feature tour) into something you can act on: a timed script (B→C+D→F→I, with J only if asked), a concrete deploy plan (Render/Fly + Vercel, DuckDB file baked in), a recorded fallback, a "demo mode" landing page, 3 timed run-throughs and two-sentence prep for elasticity and baseline questions. B is close but doesn't say how to execute.

2. **Biggest blind spot: E.** It adds scope (promote H and J, a starter kit for other CPG categories) even though the stated risk is an "over-built toy." It never asks whether the synthetic data was rigged to produce the results. That is the attack B raises: the ranked $ upside in H, and the discrepancy found in B, are only as believable as the generator behind them.

3. **What all five missed:** none of them say the demo should end with the analyst's own judgment. No one suggests showing a result that disagrees with itself, or a case where the tool's answer is wrong or uncertain and the analyst explains why. The posting asks for "assumptions and limits," and that is the clearest proof of it. They also never question the 5-minute format itself: does the lead drive, or does the analyst? And none suggest showing the REQUIREMENTS.md duty-to-feature map as an artifact that proves the analyst understands the role.

### Review 4
**1. Strongest: C.** It is the only response that turns the shared view (keep the web app, cut the demo to one storyline) into steps someone can actually carry out. It gives a timed B→C+D→F→I flow with J held back for questions. It treats the `make dev` vs. hosted-link problem as the first job and names concrete hosts. It also adds a demo-mode landing page, timed run-throughs with a 4:30 limit, and two-sentence prep for the elasticity CI and the baseline method.

**2. Biggest blind spot: E.** It says the demo needs one story, then promotes H, J and K and adds an extra "and it also does..." for each. That brings back the feature tour A–D warned about. E also never addresses B's planted-data trap. H names a "$X a year" figure, but on synthetic data the candidate made up that dollar amount, and a sharp lead will discount it straight away.

**3. What all five missed:** None of them asked what the Growth Intelligence lead will probe in the Q&A after the demo. That means the analyst's own role in the code: what was hand-written vs. AI-assisted, and why this design. The brief says the analyst "must be able to explain every part." Eleven built features also means eleven sets of design choices to defend, not just modules to hide. No one suggested a short decisions/trade-offs page in the repo to show judgment beyond the code.

### Review 5
**1. Strongest: C.** It is the only answer that accepts the facts (A-K built, 53 tests) and turns the advice into an executable plan. It gives a timed storyline (B → C+D → F → I, J only if asked), real deploy targets, a recorded fallback, a "demo mode" landing page, timed run-throughs capped at 4:30, and prep for the elasticity and baseline questions. B and D reach the same diagnosis but stop short of a schedule.

**2. Biggest blind spot: E.** It adds scope when everyone else cuts it. It promotes H, J and K, plus a reusable "starter kit", to a demo that already runs past five minutes. It never asks whether the H dollar figure holds up when it comes from synthetic data. It also ignores the defend-every-method risk that B raises.

**3. What all five missed:** none of them has a fallback for the posting itself. The live page "could not be fetched", so the duty list is a summary that hasn't been checked, and REQUIREMENTS.md rests on it. None of them suggests asking the lead, before or at the start of the demo, which of their pains (reconciliation, promos, share) hurts most, then showing that thread first. None of them mentions Excel. The posting lists it, and Excel output (I) may matter more than Power BI. Finally, none checks that the methods behind I's "Assumptions & limitations" section are correct, not just present.
