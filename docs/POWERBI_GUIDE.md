# Connecting the export to Power BI

_Synthetic demo data. Labels: [Confirmed] = checked in this build, [Assumption], [Unknown]._

[Unknown] This guide was written without Power BI Desktop at hand (it runs on Windows only). The file layout and DAX follow standard star-schema practice, but they were not loaded into Power BI during this build.

## 1. Create the files

```bash
make powerbi          # or the "Export star schema" button on the Power BI export page
```

[Confirmed] This writes `exports/powerbi/`:

```
parquet/  loaded data:  DimProduct, DimMarket, DimWeek, FactMarketSales, FactPOS, FactShipments, FactPanel
          app results: FactPromoEvent, FactPromoPlan, SwitchRates, FactDataQuality, FactReconciliation,
                       DimHoliday, FactWeather, KpiOverview (the app's headline figures)
csv/      the same tables as CSV (Tableau Public, Looker Studio and Excel read these; see docs/TABLEAU_GUIDE.md)
growthlens_bi.duckdb   every table in one DuckDB file (bi/evidence reads it)
measures.dax
manifest.json   row counts
```

## 2. Load the tables

1. Power BI Desktop → **Get data → Parquet** (or **Folder** and pick `exports/powerbi/parquet`). Load all fifteen tables.
2. In Power Query, check types: `WeekEnding` = Date, `UPC` = Text (keep leading zeros), money columns = Decimal.

## 3. Relationships (Model view)

All are many-to-one, single direction, from the fact to the dimension:

| From | To |
|---|---|
| FactMarketSales[UPC], FactPOS[UPC], FactShipments[UPC] | DimProduct[UPC] |
| FactMarketSales[Market], FactPOS[Market], FactShipments[Market] | DimMarket[Market] |
| FactMarketSales[WeekEnding], FactPOS[WeekEnding], FactShipments[WeekEnding] | DimWeek[WeekEnding] |
| FactPromoEvent[UPC], FactPromoPlan[UPC] | DimProduct[UPC] |
| FactPromoEvent[Market], FactPromoPlan[Market], FactReconciliation[Market] | DimMarket[Market] |
| FactPromoEvent[StartWeek], FactReconciliation[WeekEnding] | DimWeek[WeekEnding] |

[Assumption] Don't mark DimWeek as a date table: it holds one row per week, not per day, and the measures don't use built-in time intelligence. Year-ago is done with a 364-day shift in `Sales $ YA` instead, which keeps the weeks aligned (same weekday, same week of year).

Leave these unjoined: FactPromoPlan[StartWeek] and DimHoliday run past the last week in DimWeek (the plan year and holidays to 2035); FactWeather and DimHoliday are by region, not market; SwitchRates is one row per rate. Slice them on their own pages, or add a DimRegion if you want them alongside the sales.

[Confirmed] FactPromoEvent gives the same totals as the app: for the latest 52 weeks, its event count, trade spend and retailer gain match the promotions pages exactly (tested). Its rows hold each event's gross and net lift, our spend and margin, the retailer's gain and the funding range where both sides gain, plus rough 95% ranges (`*Low95`, `*High95`) on lift, ROI, our net and the joint value. The `Promo Net Low 95` and `Promo Net High 95` measures add those ranges up, assuming events are independent. FactWeather stops at the latest sales week; its Source column says whether it is real Open-Meteo history or the synthetic stand-in.

FactPanel sits at brand × region × 4-week period and doesn't join to the weekly facts. Use it on its own page, or add a small DimBrand if you want to slice it with the others.

## 4. Measures

Create an empty table named `_Measures`, then paste each line of `measures.dax` as a new measure. The file covers sales $, units, average price, YoY, dollar share, L52 vs P52 share change, %ACV, velocity, promo share of sales and the POS-to-shipments ratio; trade spend, promo net, the retailer's gain, joint value, median gross and net lift, events paying back and events where both sides gain; the plan's margin for us and the retailer; open and high data-quality issues and flagged POS weeks; and temperature against normal.

## 5. A first report page

- Card: `Our Sales $`, `Our Share %`, `Share Chg pts`
- Line: `Sales $` by `DimWeek[WeekEnding]`, legend `DimProduct[Brand]`
- Matrix: rows `DimMarket[Banner]`, values `Sales $ L52`, `Sales $ YoY %`
- Slicers: `DimProduct[Segment]`, `DimMarket[Region]`

A second page for trade spend: cards `Trade Spend`, `Promo Net`, `Retailer Gain`, `Events Both Sides Gain`; a matrix of `DimProduct[Segment]` by `DimMarket[Banner]` with `Promo Joint Value`; and a table of FactPromoPlan for next year.

## 6. Refresh

Re-run `make powerbi` after new data loads, then **Refresh** in Power BI. [Assumption] For a shared workspace you would publish the Parquet files to SharePoint or OneDrive and point Power BI at that folder so the gateway can refresh on a schedule.
