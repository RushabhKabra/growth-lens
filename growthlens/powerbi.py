"""Power BI export (feature K): star schema as Parquet + CSV, plus a DAX measures file.

Two kinds of table: the loaded data (straight from DuckDB) and the results the app works out
(promo events with switching and the retailer's side, the plan, holidays, weather, data
quality), so a Power BI report shows the same numbers as the app.

Run:  python -m growthlens.powerbi      -> exports/powerbi/
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import pandas as pd

from . import company, config
from .db import connect, limit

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
    "FactDataQuality": "SELECT check_name AS CheckName, severity AS Severity, entity AS Entity, week_ending AS WeekEnding, "
                       "detail AS Detail, rows_affected AS RowsAffected, action AS Action, status AS Status, "
                       "owner AS Owner, first_seen AS FirstSeen FROM dq_issues",
    "FactReconciliation": "SELECT banner || ' - ' || region AS Market, week_ending AS WeekEnding, syn_units AS SyndicatedUnits, "
                          "pos_units AS POSUnits, ship_units AS ShipmentUnits, pos_to_ship AS POSToShipRatio, "
                          "pos_to_ship_norm AS POSToShipNorm, flag_pos_vs_ship AS FlagPOSvsShip, "
                          "flag_syn_vs_pos AS FlagSyndicatedVsPOS FROM recon_weekly",
    "DimHoliday": "SELECT region AS Region, holiday_date AS HolidayDate, holiday AS Holiday, label AS HolidayGroup, "
                  "kind AS Kind, week_ending AS ShoppingWeekEnding FROM dim_holiday",
    "FactWeather": "SELECT region AS Region, week_ending AS WeekEnding, temp_c AS TempC, temp_normal_c AS TempNormalC, "
                   "temp_anomaly_c AS TempVsNormalC, precip_mm AS PrecipMm, source AS Source FROM fact_weather "
                   "WHERE week_ending <= (SELECT max(week_ending) FROM dim_week)",
}


EVENT_COLUMNS = ["brand", "segment", "market", "start", "weeks", "depth_pct", "baseline", "units", "incremental",
                 "net_incremental", "category_incremental", "lift_pct", "net_lift_pct", "dip_units", "lift_low", "lift_high",
                 "spend", "incremental_margin", "roi", "roi_low", "roi_high", "our_net", "our_net_low", "our_net_high",
                 "our_net_shared", "joint_value", "joint_value_low", "joint_value_high", "breakeven_lift",
                 "breakeven_funded_pct", "retailer_gain", "retailer_breakeven_funded_pct", "win_win", "own_switch_rate",
                 "comp_switch_rate"]


def _results() -> dict[str, pd.DataFrame]:
    """Tables the app works out in Python, renamed for Power BI."""
    from . import analytics, planner, switching
    ev = analytics.add_roi(analytics._portfolio_events(104))
    if ev.empty:                                       # no promotions of ours: an empty table, columns kept
        ev = pd.DataFrame(columns=EVENT_COLUMNS)
    con = connect(read_only=True)
    try:
        # events are per brand and segment; with several items there, they hang on the best seller, once
        upc = con.execute("""SELECT p.brand, p.segment, arg_max(p.upc, coalesce(s.dollars, 0)) AS upc FROM dim_product p
                             LEFT JOIN (SELECT upc, sum(dollars) AS dollars FROM fact_market_sales GROUP BY 1) s USING (upc)
                             WHERE p.is_ours GROUP BY 1, 2""").df()
    finally:
        con.close()
    ev = ev.merge(upc, on=["brand", "segment"], how="left")
    promo = pd.DataFrame({
        "UPC": ev.upc, "Brand": ev.brand, "Segment": ev.segment, "Market": ev.market,
        "StartWeek": pd.to_datetime(ev.start), "Weeks": ev.weeks, "DiscountPct": ev.depth_pct,
        "BaselineUnits": ev.baseline, "PromoUnits": ev.units, "IncrementalUnits": ev.incremental,
        "NetIncrementalUnits": ev.net_incremental, "CategoryIncrementalUnits": ev.category_incremental,
        "LiftPct": ev.lift_pct, "NetLiftPct": ev.net_lift_pct, "DipUnits": ev.dip_units,
        "LiftLow95": ev.lift_low, "LiftHigh95": ev.lift_high,
        "Spend": ev.spend, "IncrementalMargin": ev.incremental_margin, "ROI": ev.roi,
        "ROILow95": ev.roi_low, "ROIHigh95": ev.roi_high, "OurNet": ev.our_net,
        "OurNetLow95": ev.our_net_low, "OurNetHigh95": ev.our_net_high, "OurNetSharedBias95": ev.our_net_shared,
        "JointValue": ev.joint_value, "JointValueLow95": ev.joint_value_low, "JointValueHigh95": ev.joint_value_high,
        "BreakevenLiftPct": ev.breakeven_lift, "BreakevenFundedPct": ev.breakeven_funded_pct,
        "RetailerGain": ev.retailer_gain, "RetailerBreakevenFundedPct": ev.retailer_breakeven_funded_pct,
        "WinWin": ev.win_win, "OwnSwitchRate": ev.own_switch_rate, "CompetitorSwitchRate": ev.comp_switch_rate})
    p = planner.plan()
    yr = p["year"]
    sl = pd.DataFrame(p["slots"], columns=None if p["slots"] else [        # an empty plan keeps its columns
        "brand", "segment", "market", "week_ending", "weeks", "holiday", "depth", "fair_funded_pct", "f_retailer",
        "f_us", "net_incremental", "our_margin", "retailer_gain", "joint_value"])
    plan = sl.merge(upc, on=["brand", "segment"], how="left").pipe(lambda d: pd.DataFrame({
        "PlanYear": p["year"], "UPC": d.upc, "Brand": d.brand, "Segment": d.segment, "Market": d.market,
        "StartWeek": pd.to_datetime(d.week_ending), "Weeks": d.weeks, "Holiday": d.holiday, "DiscountPct": d.depth,
        "FundingSharePct": d.fair_funded_pct, "FundingMinPct": d.f_retailer, "FundingMaxPct": d.f_us,
        "NetIncrementalUnits": d.net_incremental, "OurMargin": d.our_margin, "RetailerGain": d.retailer_gain,
        "JointValue": d.joint_value}))
    sw = switching.summary()
    rates = pd.DataFrame(
        [{"Type": "Own items", "AppliesTo": k, **v} for k, v in sw["own_rate"].items()]
        + [{"Type": "Competitors", "AppliesTo": k, **v} for k, v in sw["competitor_rate"].items()],
        columns=["Type", "AppliesTo", "rate", "low", "high", "events"]
    ).rename(columns={"rate": "Rate", "low": "Low95", "high": "High95", "events": "Events"})
    o = analytics.overview()
    pf = analytics.promo_portfolio(52)["summary"]
    kpi = pd.DataFrame([{
        "LatestWeek": pd.Timestamp(o["latest_week"]), "OurSalesL52": o["our_dollars_l52"], "OurSalesYoY": o["our_yoy"],
        "CategoryYoY": o["cat_yoy"], "OurShare": o["our_share_l52"], "OurShareChgPts": o["our_share_chg_pts"],
        "PrivateLabelShare": o["pl_share_l52"], "PrivateLabelShareChgPts": o["pl_share_chg_pts"],
        "PromoEventsL52": pf.get("events", 0), "TradeSpendL52": pf.get("total_spend"), "PromoNetL52": pf.get("net_after_spend"),
        "PromoNetL52Low95": pf.get("net_after_spend_low"), "PromoNetL52High95": pf.get("net_after_spend_high"),
        "PromoEventsCouldPayBack": pf.get("events_could_pay_back"),
        "RetailerGainL52": pf.get("retailer_gain"), "MedianLift": pf.get("median_lift_pct"),
        "MedianNetLift": pf.get("median_net_lift_pct"), f"Plan{yr}Events": len(plan),
        f"Plan{yr}OurMargin": float(plan.OurMargin.sum()) if len(plan) else 0.0,
        f"Plan{yr}RetailerGain": float(plan.RetailerGain.sum()) if len(plan) else 0.0,
        "Basis": "Like-for-like, latest 52 weeks vs prior 52; same figures as the app's landing page"}])
    return {"FactPromoEvent": promo, "FactPromoPlan": plan, "SwitchRates": rates, "KpiOverview": kpi}


DAX = """// Growth Lens measures. Paste into a new measure table in Power BI Desktop.
// LABEL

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

// Promotions: same numbers as the app (FactPromoEvent, one row per event)
Promo Events = COUNTROWS ( FactPromoEvent )
Trade Spend = SUM ( FactPromoEvent[Spend] )
Promo Incremental Margin = SUM ( FactPromoEvent[IncrementalMargin] )
Promo Net = [Promo Incremental Margin] - [Trade Spend]
Retailer Gain = SUM ( FactPromoEvent[RetailerGain] )
Promo Joint Value = [Promo Net] + [Retailer Gain]
Lift % (median) = MEDIAN ( FactPromoEvent[LiftPct] )
Net Lift % (median) = MEDIAN ( FactPromoEvent[NetLiftPct] )
Events Paying Back = CALCULATE ( [Promo Events], FactPromoEvent[ROI] > 0 )
Events Could Pay Back = CALCULATE ( [Promo Events], FactPromoEvent[ROIHigh95] > 0 )
// Rough 95% range on Promo Net: event errors added in quadrature (assumes independent events)
Promo Net SE = SQRT ( SUMX ( FactPromoEvent, ( ( FactPromoEvent[OurNetHigh95] - FactPromoEvent[OurNetLow95] ) / 3.92 ) ^ 2 ) )
// A baseline error shared by every series doesn't cancel across events, so its part adds up
Promo Net Shared Bias 95 = SUM ( FactPromoEvent[OurNetSharedBias95] )
Promo Net Half Range 95 = SQRT ( ( 1.96 * [Promo Net SE] ) ^ 2 + [Promo Net Shared Bias 95] ^ 2 )
Promo Net Low 95 = [Promo Net] - [Promo Net Half Range 95]
Promo Net High 95 = [Promo Net] + [Promo Net Half Range 95]
Events Both Sides Gain = CALCULATE ( [Promo Events], FactPromoEvent[WinWin] = TRUE () )

// The plan (FactPromoPlan)
Plan Events = COUNTROWS ( FactPromoPlan )
Plan Our Margin = SUM ( FactPromoPlan[OurMargin] )
Plan Retailer Gain = SUM ( FactPromoPlan[RetailerGain] )

// Data quality
Open Issues = CALCULATE ( COUNTROWS ( FactDataQuality ), FactDataQuality[Status] <> "resolved" )
High Issues = CALCULATE ( [Open Issues], FactDataQuality[Severity] = "high" )
Flagged POS Weeks = CALCULATE ( COUNTROWS ( FactReconciliation ), FactReconciliation[FlagPOSvsShip] = TRUE () )

// Weather
Temp vs Normal C = AVERAGE ( FactWeather[TempVsNormalC] )
"""


def run() -> dict:
    """Export beside the old folder, then swap: two people exporting at once each get a whole one."""
    final = config.EXPORT_DIR / "powerbi"
    out = config.EXPORT_DIR / f".powerbi-{uuid.uuid4().hex[:8]}"
    old = out.with_name(out.name + "-old")
    try:
        counts = _write(out)
        for attempt in range(20):
            try:
                if final.exists():
                    final.rename(old)
                out.rename(final)
                break
            except OSError:                                # somebody else swapped theirs in at the same moment
                shutil.rmtree(old, ignore_errors=True)
                if attempt == 19:
                    raise
    finally:
        for p in (out, old):
            shutil.rmtree(p, ignore_errors=True)
    return {"folder": config.rel(final), "tables": counts}


def _write(out: Path) -> dict[str, int]:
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
    for name, df in _results().items():
        df.to_parquet(out / "parquet" / f"{name}.parquet", index=False)
        df.to_csv(out / "csv" / f"{name}.csv", index=False)
        counts[name] = int(len(df))
    # every table in one DuckDB file too, for tools that read DuckDB (bi/evidence, Tableau via JDBC);
    # written in an older storage format so older DuckDB engines can open it
    import duckdb
    bi = out / "growthlens_bi.duckdb"
    bc = limit(duckdb.connect())
    try:
        bc.execute(f"ATTACH '{bi}' AS bi (STORAGE_VERSION 'v1.0.0')")
        for name in counts:
            bc.execute(f"CREATE TABLE bi.{name} AS SELECT * FROM read_parquet('{out / 'parquet' / name}.parquet')")
        bc.execute("DETACH bi")
    finally:
        bc.close()
    (out / "measures.dax").write_text(DAX.replace("LABEL", "Synthetic demo data only." if config.IS_DEMO else company.label()))
    (out / "README.txt").write_text(
        "Star schema for Power BI. See docs/POWERBI_GUIDE.md.\n" + company.label() + "\n"
        "Relationships: Fact*[UPC] -> DimProduct[UPC]; Fact*[Market] -> DimMarket[Market]; "
        "Fact*[WeekEnding] -> DimWeek[WeekEnding] (all many-to-one, single direction). "
        "FactPromoEvent[StartWeek] -> DimWeek[WeekEnding]. FactPromoPlan, DimHoliday, FactWeather and SwitchRates "
        "stand alone: they reach beyond the weeks in DimWeek or sit at another grain.\n")
    (out / "manifest.json").write_text(json.dumps(counts, indent=2))
    return counts


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
