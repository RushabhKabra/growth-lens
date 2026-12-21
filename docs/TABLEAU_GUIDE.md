# Building the Growth Lens views in Tableau Public

_Synthetic demo data. Labels: [Confirmed] = checked in this build, [Assumption], [Unknown]._

[Unknown] Tableau doesn't run in the workspace where Growth Lens was built, so these steps follow Tableau's documented behaviour but weren't clicked through. Tell me where a step differs and I'll fix the guide.

## Why Tableau Public, and the one rule

- It's free and runs on Mac (Power BI Desktop is Windows only).
- [Assumption] **Anything you publish to Tableau Public is public.** That's fine for this synthetic data. Never load a real company's data into it; use Tableau Desktop with a company licence, or the Evidence dashboards in `bi/evidence`, for that.

## 1. Make the files

```bash
make powerbi
```

[Confirmed] This writes `exports/powerbi/csv/` (one CSV per table, with headers) and `exports/powerbi/growthlens_bi.duckdb`. Tableau Public reads the CSVs; it doesn't open Parquet without a paid add-on connector.

## 2. Connect

1. Open Tableau Public → **Connect → To a File → Text file** → pick `exports/powerbi/csv/FactMarketSales.csv`.
2. In the data source pane, drag in `DimProduct.csv`, `DimMarket.csv` and `DimWeek.csv`. Tableau draws a relationship (a noodle) for each; set the fields:

| Relate | On |
|---|---|
| FactMarketSales ↔ DimProduct | UPC = UPC |
| FactMarketSales ↔ DimMarket | Market = Market |
| FactMarketSales ↔ DimWeek | WeekEnding = WeekEnding |

3. Check types: `WeekEnding` = Date, `UPC` = String (keep leading zeros), `IsOurs` / `IsPrivateLabel` = Boolean.
4. Add the app's results as separate data sources (**Data → New Data Source**), one each: `FactPromoEvent.csv`, `FactPromoPlan.csv`, `FactDataQuality.csv`, `FactReconciliation.csv`, `KpiOverview.csv`. They're already at the grain you'll chart, so they don't need relationships.

## 3. Calculated fields (the DAX measures, in Tableau)

On the sales source:

```
Sales $            SUM([Dollars])
Our Sales $        SUM(IF [Is Ours] THEN [Dollars] END)
Our Share %        [Our Sales $] / SUM([Dollars])          // with no product field in the view
Sales $ L52        SUM(IF [L52 Bucket] = "L52" THEN [Dollars] END)
Sales $ P52        SUM(IF [L52 Bucket] = "P52" THEN [Dollars] END)
Sales YoY %        [Sales $ L52] / [Sales $ P52] - 1
```

On FactPromoEvent:

```
Promo Net          SUM([Incremental Margin]) - SUM([Spend])
Both Sides         [Promo Net] + SUM([Retailer Gain])
Events Both Gain   SUM(IF [Win Win] THEN 1 ELSE 0 END)
Promo Net SE       SQRT(SUM((([Our Net High95] - [Our Net Low95]) / 3.92) ^ 2))
Promo Net Shared   SUM([Our Net Shared Bias95])
Promo Net Half 95  SQRT((1.96 * [Promo Net SE]) ^ 2 + [Promo Net Shared] ^ 2)
Promo Net Low 95   [Promo Net] - [Promo Net Half 95]
Promo Net High 95  [Promo Net] + [Promo Net Half 95]
```

[Assumption] These raw sums don't drop the weeks that one year is missing, so the YoY here can differ by a few tenths of a point from the app's like-for-like figure. For the headline numbers, use `KpiOverview.csv`: it holds the app's own figures.

## 4. Three sheets worth building first

1. **Share trend:** `Our Share %` by `WeekEnding` (continuous, week), colour by `Brand` on a second sheet for the brand split.
2. **Who gained from promotions:** from FactPromoEvent, a bar chart of `Promo Net` and `SUM(Retailer Gain)` by `Segment`, filtered to the latest 52 weeks (`StartWeek` ≥ the latest week minus 364 days).
3. **Data quality:** FactDataQuality as a text table (Severity, Check Name, Entity, Detail), plus `POS To Ship Ratio` and `POS To Ship Norm` by week from FactReconciliation, with `Market` as a filter.

Put them on a dashboard and add a text box: "Synthetic demo data for a fictional bakery. NielsenIQ-style and Numerator-style files, not real data."

## 5. Refresh

Re-run `make powerbi`, then **Data → Refresh All Extracts** in Tableau.
