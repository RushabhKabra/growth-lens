"""Any sales or price file: what its columns are, what is left out, and the analyses it allows. All data here is made up."""
import io
import json
from datetime import date, timedelta

import pandas as pd
import pytest

from growthlens import anydata, anyview


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(anydata, "root", lambda: tmp_path / "datasets")
    anyview._view.cache_clear()


def guess(path):
    found = anydata.look(anydata.Source([path]))
    return {r: m["column"] for r, m in found["mapping"].items()}, found


def add(path, options=None, **fix):
    src = anydata.Source([path])
    mapping, found = guess(path)
    mapping = {r: c for r, c in (mapping | fix).items() if c}
    meta = anydata.load(src, "Test", mapping, found["options"] | (options or {}))
    src.tidy()
    return meta


def write(tmp_path, text, name="f.csv", enc="utf-8"):
    p = tmp_path / name
    p.write_bytes(text.encode(enc))
    return p


def days(start, n, step=1):
    return [date.fromisoformat(start) + timedelta(days=i * step) for i in range(n)]


def weekly(tmp_path, weeks=104, stores=2):
    """Two loaves. In the second year White costs 10% more and sells the same; Rye is new halfway through."""
    rows = []
    for i, d in enumerate(days("2024-01-06", weeks, 7)):
        for s in range(stores):
            rows.append((d, f"Shop {s + 1}", "White", 100, 200.0 if i < 52 else 220.0))
            if i >= 52:
                rows.append((d, f"Shop {s + 1}", "Rye", 10, 50.0))
    p = tmp_path / "weekly.csv"
    pd.DataFrame(rows, columns=["Week Ending", "Store", "Product", "Units", "Sales $"]).to_csv(p, index=False)
    return p


# ------------------------------------------------------------ what each column is

@pytest.mark.parametrize("header, row, expected", [
    ("invoice_id,ordered_on,store_no,store_name,county_name,category_name,vendor_name,item_no,im_desc,pack,sales_bottles,sales_dollars,sales_liters",
     "INV-1,2025-01-01,2505,Corner,BOONE,TEQUILA,ACME,87510,SILVER,12,3,74.25,2.25",
     {"date": "ordered_on", "store": "store_no", "store_name": "store_name", "region": "county_name", "category": "category_name", "brand": "vendor_name",
      "product": "item_no", "product_name": "im_desc", "units": "sales_bottles", "sales": "sales_dollars"}),
    ("Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country", "489434,85048,LIGHTS,12,2009-12-01 07:45:00,6.95,13085,France",
     {"date": "InvoiceDate", "product": "StockCode", "product_name": "Description", "units": "Quantity", "price": "Price", "region": "Country"}),
    ("date,vendor,product_name,brand,upc,current_price,old_price", "20240622,Shop A,Loaf,Acme,1234,2.99,3.99",
     {"date": "date", "store": "vendor", "product": "upc", "product_name": "product_name", "brand": "brand", "price": "current_price", "old_price": "old_price"}),
    ("Date,Item,Unit Price,Total Price,Qty", "2024-01-01,Loaf,2.5,5,2", {"date": "Date", "product": "Item", "price": "Unit Price", "sales": "Total Price", "units": "Qty"}),
])
def test_columns_are_recognised_by_name_and_content(tmp_path, header, row, expected):
    assert guess(write(tmp_path, header + "\n" + (row + "\n") * 3))[0] == expected


def test_a_doubtful_column_is_marked_for_checking(tmp_path):
    _, found = guess(write(tmp_path, "REF_DATE,GEO,Products,VALUE\n2024-01,Ontario,Loaf,3.5\n"))
    assert found["mapping"]["sales"]["confidence"] < anydata.SURE <= found["mapping"]["date"]["confidence"]


def test_text_in_a_number_column_rules_it_out(tmp_path):
    assert "units" not in guess(write(tmp_path, "Product,Units,Sales\nLoaf,450g,3\nBun,6 pack,4\n"))[0]


# ------------------------------------------------------------ odd files

def test_semicolons_decimal_commas_accents_and_day_first(tmp_path):
    m = add(write(tmp_path, "Date;Produit;Product;Sales\n" + "".join(f"{d}/02/2024;x;Pâté;1.234,50\n" for d in range(1, 29)), enc="cp1252"))
    v = anyview.view(m["id"], by="product")
    assert v["totals"]["sales"]["value"] == pytest.approx(28 * 1234.5)
    assert v["breakdown"][0]["name"] == "Pâté" and (m["first"], m["last"]) == ("2024-02-01", "2024-02-28")


def test_dates_that_read_both_ways_are_asked_about(tmp_path):
    p = write(tmp_path, "Date,Units\n" + "".join(f"0{i}/04/2024,1\n" for i in range(1, 10)))
    found = guess(p)[1]
    assert found["ask_order"] and found["options"]["order"] == "day"          # nine days in April, not nine months
    assert add(p, {"order": "month"})["last"] == "2024-09-04"


def test_title_rows_above_the_header_are_skipped(tmp_path):
    m = add(write(tmp_path, 'Sales report\n"Made on\nMonday"\n\nWeek Ending,Brand,Dollars\nW/E 01/06/24,Acme,"$1,000.50"\nW/E 01/13/24,Acme,(100.50)\n'))
    assert m["used"] == 2 and anyview.view(m["id"])["totals"]["sales"]["value"] == 900


@pytest.mark.parametrize("text, first, last", [
    ("Year,Month,Units\n2024,1,5\n2024,2,6\n2025,1,7\n", "2024-01-01", "2025-01-01"),
    ("Year,Month,Units\n2024,Jan,5\n2024,March,6\n", "2024-01-01", "2024-03-01"),
    ("Year,Week,Units\n2024,1,5\n2024,2,6\n", "2024-01-01", "2024-01-08"),
    ("Week,Units\n2024-W01,5\n2024-W10,6\n", "2024-01-01", "2024-03-04"),
    ("Date,Units\n45292,5\n45293,6\n", "2024-01-01", "2024-01-02"),                            # Excel's own numbers for dates
    ("Date,Units\nJan 5 2024,5\n\"Feb 6, 2024\",6\n", "2024-01-05", "2024-02-06"),
])
def test_dates_in_many_forms(tmp_path, text, first, last):
    m = add(write(tmp_path, text))
    assert (m["first"], m["last"]) == (first, last)


def test_one_column_per_date(tmp_path):
    m = add(write(tmp_path, "Product,2024-01-06,2024-01-13,2024-01-20,2024-01-27\nLoaf,1,2,3,4\nBun,5,,7,8\n"))
    assert m["used"] == 7 and m["grain"] == "week" and anyview.view(m["id"])["totals"]["units"]["value"] == 30


def test_counted_columns_need_the_first_date(tmp_path):
    p = write(tmp_path, "item_id," + ",".join(f"d_{i}" for i in range(1, 11)) + "\nA," + ",".join(["2"] * 10) + "\n")
    with pytest.raises(anydata.CantRead, match="date of the first one"):
        add(p)
    assert add(p, {"start": "2011-01-29"})["last"] == "2011-02-07"
    assert not list((tmp_path / "datasets").glob(".*"))                                         # the failed try left nothing


def test_sheets_that_overlap_are_counted_once(tmp_path):
    p = tmp_path / "book.xlsx"
    a = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02"], "Product": ["Loaf", "Loaf"], "Units": [1, 2]})
    b = pd.DataFrame({"Date": ["2024-01-02", "2024-01-03"], "Product": ["Loaf", "Loaf"], "Units": [2, 4]})
    with pd.ExcelWriter(p) as w:
        a.to_excel(w, sheet_name="one", index=False)
        b.to_excel(w, sheet_name="two", index=False)
        pd.DataFrame({"note": ["ignore me"]}).to_excel(w, sheet_name="notes", index=False)
    m = add(p)
    assert (m["rows"], m["used"]) == (4, 3) and anyview.view(m["id"])["totals"]["units"]["value"] == 7
    assert "earlier sheet" in m["left_out"][0]["text"] and [f.name for f in tmp_path.glob("*.csv")] == []


def test_a_file_with_nothing_to_measure_says_so(tmp_path):
    with pytest.raises(anydata.CantRead, match="nothing to measure"):
        add(write(tmp_path, "Product,Colour\nLoaf,brown\n"))
    for text in ("", "Product,Units\n"):
        with pytest.raises(anydata.CantRead):
            anydata.look(anydata.Source([write(tmp_path, text)]))


def test_column_names_cannot_reach_the_database(tmp_path):
    nasty = 'units"); DROP TABLE line; --'
    m = add(write(tmp_path, f'Product,"{nasty.replace(chr(34), chr(34) * 2)}"\nIt\'s,5\n'), units=nasty)
    assert anyview.view(m["id"], only="product", value="It's")["totals"]["units"]["value"] == 5


# ------------------------------------------------------------ what is left out

def test_rows_left_out_are_counted_with_the_reason(tmp_path):
    m = add(write(tmp_path, "Date,Store,Units\n2024-01-01,A,1\n2024-01-02,B,2\nsoon,A,3\n2024-01-03,A,\n2024-01-03,Total,6\n" + "2024-01-04,A,1\n" * 20))
    assert m["used"] == 22 and m["rows"] == 25
    assert {x["text"].split(",")[0]: x["rows"] for x in m["left_out"]} == {"had no number to measure": 1, "had no date that could be read": 1, "were totals of other rows": 1}


def test_a_country_row_beside_its_regions_is_not_counted_twice(tmp_path):
    rows = [f"{d},{r},{n + i}" for i, d in enumerate(days("2024-01-06", 6, 7)) for r, n in (("East", 10), ("West", 20), ("North", 30))]
    rows += [f"{d},Canada,{60 + 3 * i}" for i, d in enumerate(days("2024-01-06", 6, 7))]
    m = add(write(tmp_path, "Date,Region,Units\n" + "\n".join(rows)))
    assert m["counts"]["region"] == 3 and "Canada" in m["left_out"][0]["text"]


def test_price_errors_are_not_used_but_real_sales_always_are(tmp_path):
    prices = "Date,Product,Price\n" + "".join(f"{d},Loaf,2.98\n" for d in days("2024-01-01", 30)) + "2024-02-01,Loaf,298\n"
    m = add(write(tmp_path, prices))
    assert anyview.view(m["id"])["totals"]["price"]["value"] == pytest.approx(2.98) and "look like errors" in m["notes"][0]
    m = add(write(tmp_path, "Date,Product,Price,Quantity\n" + "".join(f"{d},Fee,1,1\n" for d in days("2024-01-01", 30)) + "2024-02-01,Fee,500,1\n"))
    assert anyview.view(m["id"])["totals"]["sales"]["value"] == 530


def test_spellings_of_one_brand_are_joined(tmp_path):
    m = add(write(tmp_path, "Brand,Units\n" + "Rudolph's,1\n" * 3 + "RUDOLPHS,1\nOther,1\n"))
    assert m["counts"]["brand"] == 2 and anyview.view(m["id"])["breakdown"][0] | {} == {"name": "Rudolph's", "value": 4, "was": None, "share": 0.8, "change": None, "adds": None}


def test_two_products_with_one_name_stay_two(tmp_path):
    m = add(write(tmp_path, "SKU,Product Name,Units\n1,Loaf,1\n2,Loaf,2\n3,Bun,3\n"))
    assert {r["name"] for r in anyview.view(m["id"], by="product")["breakdown"]} == {"Loaf (1)", "Loaf (2)", "Bun"}


# ------------------------------------------------------------ the analyses

def test_a_year_is_compared_with_the_year_before(tmp_path):
    v = anyview.view(add(weekly(tmp_path))["id"], by="product")
    assert v["compare"]["seasonal"] and v["compare"]["label"] == "latest 52 weeks"
    assert v["totals"]["units"]["change"] == pytest.approx(0.10)                                # the new rye
    assert v["totals"]["price"]["change"] == pytest.approx(0.10)                                # white only: rye has no before
    d = v["drivers"]
    assert d["price"] == pytest.approx(52 * 2 * 20) and d["new"] == pytest.approx(52 * 2 * 50)
    assert d["volume"] == pytest.approx(0, abs=1e-6) and d["gone"] == pytest.approx(0, abs=1e-6)
    assert d["was"] + d["price"] + d["volume"] + d["new"] + d["gone"] == pytest.approx(d["now"])
    assert sum(r["adds"] for r in v["breakdown"]) == pytest.approx(v["totals"]["sales"]["change"])


def test_a_half_covered_last_week_is_not_read_as_a_fall(tmp_path):
    text = "Date,Units\n" + "".join(f"{d},10\n" for d in days("2024-01-07", 7 * 8 + 2))          # eight full weeks, then a Sunday and a Monday
    v = anyview.view(add(write(tmp_path, text))["id"])
    assert v["partial"] == ["2024-03-09"] and v["totals"]["units"]["change"] == pytest.approx(0) and v["unusual"] == []


def test_a_week_missing_last_year_is_left_out_of_both_sides(tmp_path):
    ds = [d for i, d in enumerate(days("2024-01-06", 104, 7)) if i != 20]
    v = anyview.view(add(write(tmp_path, "Date,Units\n" + "".join(f"{d},10\n" for d in ds)))["id"])
    assert v["compare"]["left_out"] == 1 and v["totals"]["units"]["change"] == pytest.approx(0)


@pytest.mark.parametrize("on, off, name", [("0.8", "1.0", "discount"), ("20", "0", "discount"), ("yes", "no", "promo")])
def test_promotions_are_read_from_a_discount_or_a_flag(tmp_path, on, off, name):
    rows = [f"{d},P{p},{15 if i % 4 == 0 else 10},{on if i % 4 == 0 else off}" for i, d in enumerate(days("2024-01-01", 40)) for p in range(12)]
    p = anyview.view(add(write(tmp_path, f"Date,Product,Units,{name}\n" + "\n".join(rows)))["id"])["promotions"]
    assert p["share"] == 0.25 and p["lift"] == pytest.approx(0.5) and p["depth"] == (None if name == "promo" else pytest.approx(0.2))


def test_what_a_file_cannot_show_is_listed_with_the_reason(tmp_path):
    v = anyview.view(add(write(tmp_path, "Product,Price\nLoaf,3\nBun,4\n"))["id"])
    why = {m["name"]: m["why"] for m in v["missing"]}
    assert why["Trend over time"] == "the file has no date column" and "no units or sales value" in why["Sales, share and growth"]
    assert v["trend"] == [] and v["compare"] is None and [r["value"] for r in v["breakdown"]] == [4, 3]                  # equal, so by name


def test_one_part_of_the_data_can_be_looked_at_alone(tmp_path):
    v = anyview.view(add(weekly(tmp_path))["id"], measure="units", by="product", only="store", value="Shop 1")
    assert v["totals"]["units"]["value"] == 104 * 100 + 52 * 10
    json.dumps(v, allow_nan=False)


# ------------------------------------------------------------ the API

@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from api import main
    monkeypatch.setattr(main, "PENDING", tmp_path / "pending")            # uploads that are never loaded stay out of other tests
    return TestClient(main.app)


def test_load_look_at_and_remove_over_the_api(client, tmp_path):
    body = weekly(tmp_path).read_bytes()
    look = client.post("/api/datasets/look", files={"file": ("my sales.csv", io.BytesIO(body))}).json()
    assert look["before"] is None
    ask = {"upload_id": look["upload_id"], "filename": "my sales.csv", "name": "My sales", "mapping": {r: m["column"] for r, m in look["mapping"].items()}, **look["options"]}
    assert client.post("/api/datasets/add", json=ask | {"mapping": {"units": "nope"}}).status_code == 400
    made = client.post("/api/datasets/add", json=ask).json()
    assert [d["name"] for d in client.get("/api/datasets").json()["datasets"]] == ["My sales"]
    assert client.get("/api/datasets/view", params={"id": made["id"]}).json()["totals"]["units"]["value"] == 21840
    assert not list((tmp_path / "pending").iterdir())
    again = client.post("/api/datasets/look", files={"file": ("next.csv", io.BytesIO(body))}).json()
    assert again["before"]["name"] == "My sales"                                                # the same layout is remembered
    assert client.post("/api/datasets/remove", json={"id": made["id"]}).json() == {"removed": "My sales"}
    assert client.get("/api/datasets/view", params={"id": made["id"]}).status_code == 404


def test_bad_requests_are_refused(client):
    assert client.post("/api/datasets/look", files={"file": ("x.exe", io.BytesIO(b"x"))}).status_code == 400
    assert client.get("/api/datasets/view", params={"id": "../../etc"}).status_code == 404
    assert client.post("/api/datasets/remove", json={"id": ".."}).status_code == 404


def test_only_analysts_load_and_the_online_demo_never_does():
    from api import main
    for path in ("/api/datasets/look", "/api/datasets/add", "/api/datasets/remove"):
        assert main.ROLE_NEEDED[path] == "analyst" and path in main.OFF_IN_PUBLIC_DEMO
