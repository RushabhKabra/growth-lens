# Recon: Crisp and NIQ Discover, against Growth Lens

Researched 2026-12-23 with `/replica-recon`, `/replica-entrepreneur` and `/replica-diff`, from public pages only. No account and no login were used. This is a gap analysis for Growth Lens, an internal tool. We are not building a copy of either product.

## Scope

| | Crisp | NIQ Discover |
|---|---|---|
| What it is | Retail POS and inventory data platform for CPG suppliers and retailers, organized as role "desks" with AI agents | NielsenIQ's analytics platform over its retail measurement and consumer panel data, with the Optiq AI assistant |
| Slice studied | Analyst-facing analytics and reporting | Analyst-facing analytics and reporting |
| Closest Growth Lens overlap | POS, promotions, distribution gaps, scheduled reports | Share, pricing, promotions, panel, natural-language questions |

## Sources

| Source | URL | Status |
|---|---|---|
| Crisp retail analytics | https://gocrisp.com/retail-analytics | read |
| Crisp agents | https://www.gocrisp.com/agents | read |
| Crisp capabilities | https://www.gocrisp.com/our-platform/capabilities | read |
| Crisp for suppliers / retailers | https://www.gocrisp.com/for-suppliers , https://www.gocrisp.com/for-retailers | read |
| Crisp data destinations | https://www.gocrisp.com/data-destinations | read |
| Crisp pricing | https://www.gocrisp.com/pricing | 404, no public pricing |
| Crisp G2 features and reviews | https://www.g2.com/products/crisp-data-platform | 403, blocked; aggregate counts only, through a search summary |
| NIQ Discover | https://nielseniq.com/global/en/products/discover | read |
| NIQ panel integration release (Jul 2024) | https://nielseniq.com/global/en/news-center/2024/nielseniq-niq-unleashes-the-power-of-a-connected-user-experience-with-consumer-panel-and-retail-measurement-data-integrated-on-the-niq-discover-platform/ | read |
| NIQ Optiq | https://nielseniq.com/global/en/products/optiq/ , https://nielseniq.com/global/en/products/optiq/how-it-works/ | read |
| Optiq live in Discover (Sep 2026) | https://nielseniq.com/global/en/news-center/2026/niqs-optiq-goes-live-in-discover-expanding-access-to-trusted-consumer-intelligence/ | read |
| NIQ reviews | G2 Byzzer, Gartner | 403, blocked; https://www.rfp.wiki/vendors/nielseniq read (aggregate only) |

Limit: these are marketing pages and press releases. No public page shows screen layouts, filters or menus for either product, so no screen inventory with states can be made. The named workspaces are listed below instead.

## Named workspaces (instead of a screen inventory)

| ID | Product | Workspace | What it covers |
|---|---|---|---|
| C01 | Crisp | Central Desk | Cross-retailer sales, inventory, demand forecasting, sales heatmap |
| C02 | Crisp | Customer Desk | One retailer: out-of-stocks, in-stock %, on-time-in-full |
| C03 | Crisp | Commercial Desk | Promo performance, TPRs, what-if scenarios, smart pricing, demand decomposition |
| C04 | Crisp | Category Desk | Planograms, shelf space, assortment, store clusters |
| C05 | Crisp | Agents chat | Questions in plain English, saved prompts, Missions, scheduled tasks, Slack/Teams |
| N01 | NIQ | Report templates | Pre-built reports with charts |
| N02 | NIQ | Guided flows / report builder | Step-by-step analysis across retail and panel data |
| N03 | NIQ | KPI alerts | Monitoring business KPIs |
| N04 | NIQ | Configuration Manager | User enrichment of product data |
| N05 | NIQ | Data Delivery Manager / Excel add-in | Extracts to BI tools and data lakes |
| N06 | NIQ | Optiq Chat | Questions in plain English with follow-ups and cited answers |

## Main flows (inferred from marketing copy, low confidence on steps)

- **F01 Weekly business check.** Crisp: a "Weekly Business Health Summary" prompt or a scheduled agent. NIQ: a KPI alert, then a report template. Growth Lens: This week's story, then the Monday report. Growth Lens covers this.
- **F02 Why did sales move?** Both: ask in plain English, then ask a follow-up about the drivers. Growth Lens: /ask answers one question with SQL, and you can't ask a follow-up.
- **F03 Did the promotion pay?** Both: promo lift against baseline. Crisp adds what-if. Growth Lens covers this and adds ROI ranges, cannibalization and the retailer's side, which neither public page claims.
- **F04 Get data into BI.** Both: extracts to Power BI and data lakes. Growth Lens covers this.

## Inferred data model (what the references track that Growth Lens does not)

- **Inventory** (store, DC, item, week, on-hand, in-stock flag). Evidence: Crisp OOS detection, inventory monitoring. Confidence: high. Growth Lens has no inventory feed.
- **Alert rule** (metric, scope, threshold, channel, owner). Evidence: NIQ KPI alerts, Crisp Missions. Confidence: medium, since no screen detail is public.
- **Conversation** (question, answer, follow-ups, cited sources). Evidence: Optiq Chat, Crisp agents. Confidence: high.
- **Product attribute** (user-defined, for example "better-for-you" or "pack type"). Evidence: NIQ Configuration Manager, Crisp Custom Attribution. Confidence: medium.

## Feature matrix

`replica/features.csv`, 44 rows. The `clone` column means "Growth Lens has it", and `reference` says which product it came from.

## What the users say (`/replica-entrepreneur`, thin evidence)

`reviews.py` was not run, because it needs one linked row per review and every review site blocked automated reading. All we have are aggregate counts, which the tool would mark as thin:

- **Crisp, G2** (about 140 to 150 reviews, 4.4/5, mostly small businesses). The most-cited cons are Time-Consuming (10), Slow Loading (9), Slow Performance (9), Data Management Issues (8) and Inadequate Reporting (8). A G2 summary also says the number of reports overwhelms occasional users. The top pro is Ease of Use (47).
- **NIQ Discover.** We found no public B2B reviews. The Trustpilot complaints are about NIQ's consumer panel rewards, not Discover.

What this suggests for Growth Lens, to be confirmed by real reviews: stay fast, keep a short guided path instead of a wall of reports, and keep showing the method behind each number.

To make this solid, export or paste 20 or more Crisp reviews from G2 (with their links) into `replica/reviews.csv`, then run `python3 ~/.claude/skills/replica-entrepreneur/reviews.py replica/reviews.csv`.

## Parity (`/replica-diff`)

| | Score | Must-haves |
|---|---|---|
| Both | 73.4 | 10 of 11 |
| Crisp | 72.5 | 9 of 10 |
| NIQ Discover | 78.6 | 8 of 9 |

Weakest areas are monitoring (50), AI (56) and integration (57). Reporting (92) and analysis (77) are strong.

## Out of scope

NIQ's measured data itself (licensed), replenishment and ordering, planograms, EDI, broker commissions, and retailer-side supplier portals.

## Where Growth Lens is ahead

Neither public page claims these: elasticity with confidence intervals, promo ROI ranges, cannibalization and the retailer's side of each promotion, the funding split planner, a methods note on every run, and labelled assumptions in every report.

## Improvement plan, in order

| # | Gap | Why first | Size |
|---|---|---|---|
| 1 | **KPI alerts**: rules on sales, share, price index and promo ROI by retailer and segment, checked on each weekly run, shown on the landing page and in the Monday report | The only must-have that's missing. Both products have it. It builds on the existing issue register and weekly run | M |
| 2 | **(Done) Follow-up questions in /ask**: keep the conversation context and allow "why?" and "split by retailer" | Both products lead with this. /ask already has the SQL guard | M |
| 3 | **(Done) Forward sales forecast**: baseline plus calendar plus weather, 13 weeks out, with a range | Both claim it. The baseline, season and weather models already exist | M |
| 4 | **(Done) Buyer deck export**: the Monday report and talking points as PPTX | Crisp sells this. It reuses the report content | S |
| 5 | **(Done) User product attributes**: tag SKUs (for example better-for-you) and slice every page by them | Both have it. Small change to the model | S |
| 6 | **(Done) Store-level view** for retailers that send store POS | Crisp's main drill-down. Store ids are already in the data | M |
| 7 | **(Done) Out-of-stock signals from POS** (zero-sale weeks where the item normally sells) | The closest thing to Crisp OOS that works without inventory feeds | M |
| Later | MCP connector, Slack/Teams delivery, saved prompts, trial and repeat | "Could" items | |
