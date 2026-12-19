import pandas as pd

from growthlens import mapping


def test_detects_each_source_type():
    assert mapping.detect(["Market", "UPC", "Period Ending", "Dollar Sales", "Unit Sales", "%ACV Dist"])["source_type"] == "syndicated"
    assert mapping.detect(["BANNER", "STORE_NBR", "ITEM_UPC", "WK_END_DT", "POS_QTY", "POS_AMT"])["source_type"] == "pos"
    assert mapping.detect(["Customer", "SKU", "Fiscal Week Ending", "Cases Shipped", "Net Sales $"])["source_type"] == "shipments"
    p = mapping.detect(["Retailer", "Site #", "Prov", "Barcode", "Week End Date", "Scan Units", "Scan Dollars"])
    assert p["source_type"] == "pos" and not p["missing_required"]


def test_dates_in_vendor_formats():
    s = pd.Series(["W/E 12/21/24", "2024-12-21", "12/21/2024"])
    assert all(str(d) == "2024-12-21" for d in mapping.parse_date(s))


def test_signature_ignores_column_order_and_case():
    assert mapping.signature(["UPC", "Market"]) == mapping.signature(["market", "upc"])
