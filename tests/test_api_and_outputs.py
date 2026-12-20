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
    r = powerbi.run()
    assert r["tables"]["FactMarketSales"] > 0
    assert (config.EXPORT_DIR / "powerbi" / "measures.dax").exists()


def test_promotions_are_measured_per_market():
    from growthlens import analytics
    r = analytics.promotions("Maple Hearth", "Hamburger Buns", "Northway Grocers - Ontario")
    assert r["market"] == "Northway Grocers - Ontario" and r["summary"]["events"] > 5
    ev = r["events"][0]
    assert {"breakeven_lift", "breakeven_funded_pct", "competitor_promo_weeks"} <= ev.keys()


def test_lift_close_to_generator_truth():
    """The generator's true promo multiplier is (1 - depth)^-2.6 x 1.12. Lift measured
    against the rolling baseline should land near it (a sanity check, not proof)."""
    from growthlens import analytics
    import pandas as pd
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
