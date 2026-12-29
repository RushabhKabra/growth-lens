import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from api.main import app
from growthlens import config, powerbi, report

client = TestClient(app)


def test_endpoints_respond():
    for path in ["/api/health", "/api/filters", "/api/overview", "/api/sales?dim=banner", "/api/share",
                 "/api/pricing", "/api/promotions", "/api/quality", "/api/panel", "/api/opportunities",
                 "/api/hub/sources"]:
        assert client.get(path).status_code == 200, path


def test_overview_story():
    o = client.get("/api/overview").json()
    assert o["our_share_chg_pts"] < 0 < o["pl_share_chg_pts"]   # private label is taking share


def test_ask_blocks_writes():
    r = client.post("/api/ask", json={"question": "x", "sql": "DELETE FROM v_sales"})
    assert r.status_code == 400


def test_file_download_is_sandboxed():
    assert client.get("/api/files/../growthlens/config.py").status_code == 404


def test_report_has_assumptions_section():
    meta = report.run()
    wb = load_workbook(config.ROOT / meta["xlsx"])
    assert "Assumptions" in wb.sheetnames
    assert (config.ROOT / meta["pdf"]).stat().st_size > 10_000
    assert all(any(ch.isdigit() for ch in line) for line in meta["headlines"])


def test_powerbi_export():
    import pandas as pd

    from growthlens import analytics
    r = powerbi.run()
    assert r["tables"]["FactMarketSales"] > 0
    assert (config.EXPORT_DIR / "powerbi" / "measures.dax").exists()
    assert {"FactPromoEvent", "FactPromoPlan", "SwitchRates", "FactDataQuality", "FactReconciliation",
            "DimHoliday", "FactWeather", "KpiOverview"} <= set(r["tables"])
    k = pd.read_parquet(config.EXPORT_DIR / "powerbi" / "parquet" / "KpiOverview.parquet").iloc[0]
    assert k.OurShare == pytest.approx(analytics.overview()["our_share_l52"])
    # the promo table gives the same totals as the app for the latest 52 weeks
    ev = pd.read_parquet(config.EXPORT_DIR / "powerbi" / "parquet" / "FactPromoEvent.parquet")
    latest = pd.Timestamp(analytics.overview()["latest_week"])
    l52 = ev[ev.StartWeek > latest - pd.Timedelta(weeks=52)]
    s = analytics.promo_portfolio(52)["summary"]
    assert len(l52) == s["events"]
    assert l52.Spend.sum() == pytest.approx(s["total_spend"])
    assert l52.RetailerGain.sum() == pytest.approx(s["retailer_gain"])
    assert ev.UPC.notna().all()                       # every event links to DimProduct
    wx = pd.read_parquet(config.EXPORT_DIR / "powerbi" / "parquet" / "FactWeather.parquet")
    assert wx.WeekEnding.max() <= latest              # no made-up future weather
    import duckdb  # one-file copy for DuckDB tools
    with duckdb.connect(str(config.EXPORT_DIR / "powerbi" / "growthlens_bi.duckdb"), read_only=True) as bi:
        assert bi.execute("SELECT count(*) FROM FactPromoEvent").fetchone()[0] == len(ev)


def test_promotions_are_measured_per_market():
    from growthlens import analytics
    r = analytics.promotions("Maple Hearth", "Hamburger Buns", "Northway Grocers - Ontario")
    assert r["market"] == "Northway Grocers - Ontario" and r["summary"]["events"] > 5
    ev = r["events"][0]
    assert {"breakeven_lift", "breakeven_funded_pct", "competitor_promo_weeks"} <= ev.keys()


def test_lift_close_to_generator_truth():
    """The generator's true promo multiplier is (1 - depth)^-2.6 x 1.12. Lift measured
    against the rolling baseline should land near it (a sanity check, not proof)."""
    import pandas as pd

    from growthlens import analytics
    ev = pd.DataFrame(analytics.promotions("Maple Hearth", "White Loaf", "Northway Grocers - Ontario")["events"])
    ev = ev[ev.weeks == 1]
    true_lift = (1 - ev.depth_pct) ** -2.6 * 1.12 - 1
    assert abs(ev.lift_pct.median() - true_lift.median()) < 0.35


def test_sql_endpoint_serves_only_sql_files():
    assert client.get("/api/sql/share_change").json()["sql"].startswith("-- Uses v_sales_lfl")
    assert client.get("/api/sql/..%2Fgrowthlens%2Fconfig").status_code == 404


def test_one_promo_story_everywhere():
    """Council 3: the landing page, the API and the report must quote the same portfolio figure."""
    pf = client.get("/api/promotions/portfolio").json()
    assert pf["scope"].startswith("All our items in all markets")
    meta = report.run()
    line = next(h for h in meta["headlines"] if h.startswith("Promotions, all our items"))
    assert f"({pf['events']} events)" in line and f"so {pf['events_paying_back']} paid back" in line


def test_price_increase_margin_check():
    from growthlens import analytics
    m = analytics.price_margin("Maple Hearth", "White Loaf", "2026-03-07")
    assert m["before"]["weeks"] == m["after"]["weeks"] == 26
    assert m["price_change_pct"] > 0 > m["units_change_pct"]
    # margin per week = units x (net price - cost); check the reported change is consistent
    assert m["margin_change_per_week"] == pytest.approx(m["after"]["margin"] - m["before"]["margin"])


def test_overview_names_what_not_to_quote():
    o = client.get("/api/overview").json()
    assert any("Lakeshore Foods - Quebec POS" in x for x in o["do_not_quote"])
    assert o["our_brands"] == "Maple Hearth + Hearthstone"


def test_what_if_assumptions_move_the_answer():
    base = client.get("/api/trade-spend").json()["summary"]
    low = client.get("/api/trade-spend?funded_pct=0.25").json()["summary"]
    assert low["funded_pct"] == 0.25 and low["events_paying_back"] > base["events_paying_back"]
    assert low["total_spend"] < base["total_spend"]
    assert client.get("/api/trade-spend?funded_pct=2").status_code == 400      # out of range
    # break-even funding is a property of each event, not of the assumed funding
    assert low["median_breakeven_funded_pct"] == pytest.approx(base["median_breakeven_funded_pct"])


def test_trade_spend_pnl_adds_up():
    d = client.get("/api/trade-spend").json()
    seg = d["pnl"]["by_segment"]
    assert sum(r["spend"] for r in seg) == pytest.approx(d["summary"]["total_spend"])
    assert sum(r["net"] for r in seg) == pytest.approx(d["summary"]["net_after_spend"])


def test_opportunity_net_margin():
    from growthlens import analytics, config
    r = analytics.opportunities(5)["rows"][0]
    a = config.ASSUMPTIONS
    expect = r["upside_annual"] * (1 - a["retailer_margin_pct"]) * a["gross_margin_pct"] - a["listing_fee_per_item_market"]
    assert r["year1_net_margin"] == pytest.approx(expect)


def test_lift_interval_contains_lift():
    from growthlens import analytics
    ev = analytics.promotions()["events"]
    assert all(e["lift_low"] <= e["lift_pct"] <= e["lift_high"] for e in ev if e["lift_low"] is not None)
    assert all(e["roi_low"] <= e["roi"] <= e["roi_high"] for e in ev if e["roi_low"] is not None)
    assert all(e["joint_value_low"] <= e["joint_value"] <= e["joint_value_high"] for e in ev if e["roi_low"] is not None)


def test_portfolio_range_brackets_net():
    from growthlens import analytics
    s = analytics.promo_portfolio()["summary"]
    assert s["net_after_spend_low"] <= s["net_after_spend"] <= s["net_after_spend_high"]
    assert s["events_paying_back"] <= s["events_could_pay_back"] <= s["events"]


def test_shared_baseline_bias_adds_up_instead_of_cancelling(monkeypatch):
    from growthlens import analytics, config
    band = config.BASELINE_BIAS["band"]
    assert 0 < band < 0.05                                   # measured by make tune on held-out weeks
    ev = pd.DataFrame(analytics.promo_portfolio()["events"])
    s = analytics.promo_portfolio()["summary"]
    assert s["net_after_spend_shared_bias"] == pytest.approx(ev.our_net_shared.sum())
    half = (s["net_after_spend_high"] - s["net_after_spend_low"]) / 2
    assert half == pytest.approx(np.hypot(s["net_after_spend_noise_only"], s["net_after_spend_shared_bias"]))
    # by hand for one event: slope per extra unit x baseline x band
    e = ev.iloc[0]
    slope = (e.our_net_high - e.our_net_low) / ((e.lift_high - e.lift_low) * e.baseline)
    assert e.our_net_shared == pytest.approx(slope * e.baseline * band)
    # with no shared bias the range is the noise alone
    monkeypatch.setitem(config.BASELINE_BIAS, "band", 0.0)
    s0 = analytics.promo_portfolio()["summary"]
    assert (s0["net_after_spend_high"] - s0["net_after_spend_low"]) / 2 == pytest.approx(s0["net_after_spend_noise_only"])


def test_talking_points_are_plain_sentences():
    d = client.get("/api/talking-points").json()
    assert len(d["banners"]) >= 3
    for b in d["banners"]:
        text = " ".join(b["points"])
        assert "our dollar share" in text and "SELECT" not in text and "p-value" not in text.lower()


def test_premium_view_shows_growth():
    d = client.get("/api/premium").json()
    assert {s["segment"] for s in d["segments"]} >= {"Sourdough"}
    assert max(s["yoy"] for s in d["segments"]) > 0.05      # planted: premium sourdough grows


def test_report_has_sales_edition():
    meta = client.get("/api/report/latest").json()
    assert meta.get("sales_pdf", "").endswith(".pdf")
    r = client.get(f"/api/files/{meta['sales_pdf']}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_calendar_weather_and_drivers_endpoints():
    cal = client.get("/api/calendar?region=Ontario&year=2027").json()
    vic = next(w for w in cal["weeks"] if w["group"] == "spring_long_weekend")
    assert vic["week_ending"] == "2027-05-22" and vic["effects"]["Hamburger Buns"] > 0.1
    assert client.get("/api/calendar?region=Mars").status_code == 400
    assert client.get("/api/calendar?year=2040").status_code == 400
    wx = client.get("/api/weather").json()
    assert "source" in wx and "forecast" in wx and len(wx["recent"]) > 0
    d = client.get("/api/drivers?segment=Hamburger%20Buns").json()
    assert len(d["season"]) == 52 and d["weather_per_degree"]["effect"] > 0.01
    p_on = client.get("/api/promotions").json()
    p_off = client.get("/api/promotions?seasonal=false").json()
    assert p_on["summary"]["baseline_method"].startswith("seasonal")
    assert p_off["summary"]["baseline_method"].startswith("plain")
    assert any(e.get("holiday") for e in p_on["events"])


def test_money_in_sentences_puts_the_minus_first():
    from growthlens.analytics import money
    assert [money(x) for x in (-146_000, -2_500_000, -0.2, 0, 9_763)] == ["-$146K", "-$2.50M", "$0", "$0", "$9,763"]
