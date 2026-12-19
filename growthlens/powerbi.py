"""Power BI export (feature K): star schema as Parquet + CSV, plus a DAX measures file.

Run:  python -m growthlens.powerbi      -> exports/powerbi/
"""
from __future__ import annotations

import json
import shutil

from . import config
from .db import connect

TABLES = {
    "DimProduct": "SELECT upc AS UPC, sku AS SKU, description AS Product, brand AS Brand, manufacturer AS Manufacturer, "
                  "segment AS Segment, category AS Category, is_ours AS IsOurs, is_private_label AS IsPrivateLabel, "
                  "units_per_case AS UnitsPerCase, list_price AS ListPrice FROM dim_product",
    "DimMarket": "SELECT market AS Market, banner AS Banner, region AS Region FROM dim_market",
    "DimWeek": "SELECT week_ending AS WeekEnding, year AS Year, week_of_year AS WeekOfYear, period_4wk AS Period4Wk, "
               "l52_bucket AS L52Bucket FROM dim_week",
    "FactMarketSales": "SELECT week_ending AS WeekEnding, market AS Market, upc AS UPC, dollars AS Dollars, units AS Units, "
                       "base_price AS BasePrice, acv AS ACV, on_promo AS OnPromo FROM fact_market_sales",
    "FactPOS": "SELECT week_ending AS WeekEnding, banner || ' - ' || region AS Market, store AS Store, upc AS UPC, "
               "units AS Units, dollars AS Dollars FROM fact_pos",
    "FactShipments": "SELECT week_ending AS WeekEnding, banner || ' - ' || region AS Market, upc AS UPC, sku AS SKU, "
                     "cases AS Cases, units AS Units, net_dollars AS NetDollars FROM fact_shipments WHERE upc IS NOT NULL",
    "FactPanel": "SELECT brand AS Brand, region AS Region, period AS Period, period_end AS PeriodEnd, "
                 "penetration_pct AS PenetrationPct, buy_rate AS BuyRate, trips_per_buyer AS TripsPerBuyer, "
                 "buyers_000 AS Buyers000 FROM fact_panel",
}

DAX = """// Growth Lens measures. Paste into a new measure table in Power BI Desktop.
// Synthetic demo data only.

Sales $ = SUM ( FactMarketSales[Dollars] )
Sales Units = SUM ( FactMarketSales[Units] )
Avg Price = DIVIDE ( [Sales $], [Sales Units] )

Sales $ YA =
CALCULATE ( [Sales $],
    TREATAS ( SELECTCOLUMNS ( VALUES ( DimWeek[WeekEnding] ), "w", DimWeek[WeekEnding] - 364 ), DimWeek[WeekEnding] ) )
Sales $ YoY % = DIVIDE ( [Sales $] - [Sales $ YA], [Sales $ YA] )

Category $ = CALCULATE ( [Sales $], REMOVEFILTERS ( DimProduct ) )
Dollar Share % = DIVIDE ( [Sales $], [Category $] )
Our Sales $ = CALCULATE ( [Sales $], DimProduct[IsOurs] = TRUE () )
Our Share % = DIVIDE ( [Our Sales $], [Category $] )

Sales $ L52 = CALCULATE ( [Sales $], DimWeek[L52Bucket] = "L52" )
Sales $ P52 = CALCULATE ( [Sales $], DimWeek[L52Bucket] = "P52" )
Share L52 % = DIVIDE ( [Sales $ L52], CALCULATE ( [Sales $ L52], REMOVEFILTERS ( DimProduct ) ) )
Share P52 % = DIVIDE ( [Sales $ P52], CALCULATE ( [Sales $ P52], REMOVEFILTERS ( DimProduct ) ) )
Share Chg pts = ( [Share L52 %] - [Share P52 %] ) * 100

// %ACV: average weekly distribution across the weeks in context
Pct ACV = AVERAGEX ( VALUES ( DimWeek[WeekEnding] ), CALCULATE ( MAX ( FactMarketSales[ACV] ) ) )
// Velocity: $ per point of %ACV per week
Velocity = DIVIDE ( [Sales $], [Pct ACV] * DISTINCTCOUNT ( DimWeek[WeekEnding] ) )

Promo $ = CALCULATE ( [Sales $], FactMarketSales[OnPromo] = TRUE () )
Promo Share of Sales % = DIVIDE ( [Promo $], [Sales $] )

POS Units = SUM ( FactPOS[Units] )
Shipment Units = SUM ( FactShipments[Units] )
POS to Shipments Ratio = DIVIDE ( [POS Units], [Shipment Units] )
"""


def run() -> dict:
    out = config.EXPORT_DIR / "powerbi"
    if out.exists():
        shutil.rmtree(out)
    (out / "parquet").mkdir(parents=True)
    (out / "csv").mkdir()
    con = connect(read_only=True)
    counts = {}
    try:
        for name, sql in TABLES.items():
            con.execute(f"COPY ({sql}) TO '{out / 'parquet' / name}.parquet' (FORMAT parquet)")
            con.execute(f"COPY ({sql}) TO '{out / 'csv' / name}.csv' (HEADER)")
            counts[name] = con.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
    finally:
        con.close()
    (out / "measures.dax").write_text(DAX)
    (out / "README.txt").write_text(
        "Star schema for Power BI. See docs/POWERBI_GUIDE.md.\n" + config.SYNTHETIC_LABEL + "\n"
        "Relationships: Fact*[UPC] -> DimProduct[UPC]; Fact*[Market] -> DimMarket[Market]; "
        "Fact*[WeekEnding] -> DimWeek[WeekEnding] (all many-to-one, single direction).\n")
    (out / "manifest.json").write_text(json.dumps(counts, indent=2))
    return {"folder": str(out.relative_to(config.ROOT)), "tables": counts}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
