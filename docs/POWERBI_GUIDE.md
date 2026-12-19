# Connecting the export to Power BI

_Synthetic demo data. Labels: [Confirmed] = checked in this build, [Assumption], [Unknown]._

[Unknown] This guide was written without Power BI Desktop at hand (it runs on Windows only). The file layout and DAX follow standard star-schema practice, but they were not loaded into Power BI during this build.

## 1. Create the files

```bash
make powerbi          # or the "Export star schema" button on the Power BI export page
```

[Confirmed] This writes `exports/powerbi/`:

```
parquet/  DimProduct, DimMarket, DimWeek, FactMarketSales, FactPOS, FactShipments, FactPanel
csv/      the same tables as CSV
measures.dax
manifest.json   row counts
```

## 2. Load the tables

1. Power BI Desktop → **Get data → Parquet** (or **Folder** and pick `exports/powerbi/parquet`). Load all seven tables.
2. In Power Query, check types: `WeekEnding` = Date, `UPC` = Text (keep leading zeros), money columns = Decimal.

## 3. Relationships (Model view)

All are many-to-one, single direction, from the fact to the dimension:

| From | To |
|---|---|
| FactMarketSales[UPC], FactPOS[UPC], FactShipments[UPC] | DimProduct[UPC] |
| FactMarketSales[Market], FactPOS[Market], FactShipments[Market] | DimMarket[Market] |
| FactMarketSales[WeekEnding], FactPOS[WeekEnding], FactShipments[WeekEnding] | DimWeek[WeekEnding] |

[Assumption] Don't mark DimWeek as a date table: it holds one row per week, not per day, and the measures don't use built-in time intelligence. Year-ago is done with a 364-day shift in `Sales $ YA` instead, which keeps the weeks aligned (same weekday, same week of year).

FactPanel sits at brand × region × 4-week period and doesn't join to the weekly facts. Use it on its own page, or add a small DimBrand if you want to slice it with the others.

## 4. Measures

Create an empty table named `_Measures`, then paste each line of `measures.dax` as a new measure. The file covers sales $, units, average price, YoY, dollar share, L52 vs P52 share change, %ACV, velocity, promo share of sales and the POS-to-shipments ratio.

## 5. A first report page

- Card: `Our Sales $`, `Our Share %`, `Share Chg pts`
- Line: `Sales $` by `DimWeek[WeekEnding]`, legend `DimProduct[Brand]`
- Matrix: rows `DimMarket[Banner]`, values `Sales $ L52`, `Sales $ YoY %`
- Slicers: `DimProduct[Segment]`, `DimMarket[Region]`

## 6. Refresh

Re-run `make powerbi` after new data loads, then **Refresh** in Power BI. [Assumption] For a shared workspace you would publish the Parquet files to SharePoint or OneDrive and point Power BI at that folder so the gateway can refresh on a schedule.
