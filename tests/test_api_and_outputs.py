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
