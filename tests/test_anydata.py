"""Any sales or price file: what its columns are, what is left out, and the analyses it allows. All data here is made up."""
import io
import json
from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest

from growthlens import anydata, anyview, askfile, filereport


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


def seasonal(tmp_path, n=130, monthly=False, start="2023-07-08"):
    """Growing 10% a year, with sales three times as high in December."""
    ds = pd.date_range(start, periods=n, freq="MS" if monthly else "7D")
    p = tmp_path / "seasonal.csv"
    pd.DataFrame({"Date": ds.strftime("%Y-%m-%d"), "Product": "White",
                  "Sales $": [round(1000 * 1.1 ** ((d - ds[0]).days / 365) * (3 if d.month == 12 else 1), 2) for d in ds]}).to_csv(p, index=False)
    return p


def test_a_forecast_after_christmas_does_not_carry_christmas_on(tmp_path):
    meta = add(seasonal(tmp_path, 131))                                            # ends on 3 January 2026
    f = anyview.view(meta["id"])["forecast"]
    assert meta["last"] == "2026-01-03" and f["next"][0]["period"] == "2026-01-10" and len(f["next"]) == 13
    assert f["total"]["change"] == pytest.approx(0.10, abs=0.03)
    assert f["total"]["low"] <= f["total"]["value"] <= f["total"]["high"] and f["backtest"]["origins"] == 13 and f["tested"] == 37


def test_a_forecast_by_month(tmp_path):
    f = anyview.view(add(seasonal(tmp_path, 30, monthly=True, start="2023-01-01"))["id"])["forecast"]
    assert (f["n"], f["one"], [x["period"] for x in f["next"]]) == (3, "month", ["2025-07-01", "2025-08-01", "2025-09-01"])
    assert f["total"]["change"] == pytest.approx(0.10, abs=0.02)


def test_forecasts_side_by_side_match_each_part_alone(tmp_path):
    a = pd.read_csv(seasonal(tmp_path, 131))
    b = a.assign(Product="Rye", **{"Sales $": a["Sales $"] * 2}).iloc[60:]                   # launched later, too short to forecast
    c = a.assign(Product="Bun", **{"Sales $": a["Sales $"].iloc[::-1].to_numpy()})
    pd.concat([a, b, c]).to_csv(tmp_path / "three.csv", index=False)
    id = add(tmp_path / "three.csv")["id"]
    rows = {r["name"]: r for r in anyview.view(id, by="product")["forecasts"]}
    assert set(rows) == {"White", "Rye", "Bun"} and "there are 71" in rows["Rye"]["why"]
    alone = anyview.view(id, by="product", only="product", value="White")
    assert rows["White"] == {"name": "White", **alone["forecast"]}
    assert alone["forecasts"] == []                                                         # nothing to compare


def test_no_forecast_is_explained(tmp_path):
    def why(**k):
        v = anyview.view(**k)
        assert v["forecast"] is None
        return next(m["why"] for m in v["missing"] if m["name"] == "Forecast")
    short = add(weekly(tmp_path, 60))["id"]
    assert "needs 86 weeks" in why(dataset_id=short) and "there are 60" in why(dataset_id=short)
    assert "not prices" in why(dataset_id=short, measure="price")
    assert "there are 52" in why(dataset_id=add(weekly(tmp_path, 104))["id"], only="product", value="Rye")      # counted from its first sale


def test_what_a_file_cannot_show_is_listed_with_the_reason(tmp_path):
    v = anyview.view(add(write(tmp_path, "Product,Price\nLoaf,3\nBun,4\n"))["id"])
    why = {m["name"]: m["why"] for m in v["missing"]}
    assert why["Trend over time"] == "the file has no date column" and "no units or sales value" in why["Sales, share and growth"]
    assert v["trend"] == [] and v["compare"] is None and [r["value"] for r in v["breakdown"]] == [4, 3]                  # equal, so by name


def test_products_in_too_few_stores_are_counted_as_left_out(tmp_path):
    lines = [f"{d},{item},Shop {s},10" for d in days("2025-01-04", 10, 7) for item, n in (("Loaf", 6), ("Bun", 5), ("Rye", 4)) for s in range(n)]
    reach = anyview.view(add(write(tmp_path, "date,product,store,units\n" + "\n".join(lines)))["id"])["reach"]
    assert (reach["stores"], reach["products"], reach["everywhere"], reach["left_out"]) == (6, 2, 1, 1)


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


HEAD = "Date,Product,Shop,Units,Sales\n"


def rows(first, n, units=2, shop="North", items=("Loaf", "Bun")):
    return "".join(f"{d},{i},{shop},{units},{units * 3}\n" for d in days(first, n) for i in items)


def facts(meta):
    return pd.read_parquet(anydata.folder_of(meta["id"]) / "facts.parquet").sort_values(["period", "product", "store"]).reset_index(drop=True)


def more(tmp_path, meta, text, how="add", name="more.csv"):
    return anydata.add_more(meta["id"], anydata.Source([write(tmp_path, text, name)]), how)


def test_adding_a_file_gives_what_loading_both_together_gives(tmp_path):
    a, b = rows("2024-01-01", 40), rows("2024-02-10", 30, 5)
    whole = add(write(tmp_path, HEAD + a + b, "whole.csv"))
    part = add(write(tmp_path, HEAD + a))
    src = anydata.Source([write(tmp_path, HEAD + b, "next.csv")])
    found = anydata.check_more(part["id"], src)
    assert (found["usable"], found["first"], found["overlap"], found["suggest"], found["stranger"]) == (60, "2024-02-10", None, "add", False)
    both = anydata.add_more(part["id"], src, "add")
    pd.testing.assert_frame_equal(facts(whole), facts(both))
    assert (both["used"], both["last"], both["files"]) == (140, "2024-03-10", ["f.csv", "next.csv"])


def test_days_already_there_are_replaced_or_added_up_and_undo_brings_them_back(tmp_path):
    first = add(write(tmp_path, HEAD + rows("2024-01-01", 40) + rows("2024-01-01", 40, 7, "South")))
    before = facts(first)
    text = HEAD + rows("2024-02-05", 10, 9)                                     # 5 days are there already, in North only
    found = anydata.check_more(first["id"], anydata.Source([write(tmp_path, text, "n.csv")]))
    assert found["overlap"] == {"days": 5, "rows": 10, "same": 10} and found["suggest"] == "replace"
    done = more(tmp_path, first, text, "replace")
    assert facts(done)["units"].sum() == 35 * 2 * 2 + 10 * 2 * 9 + 40 * 2 * 7      # South keeps its days
    assert {"rows": 10, "text": "were replaced by a file added later"} in done["left_out"]
    back = anydata.undo_more(first["id"])
    pd.testing.assert_frame_equal(before, facts(back))
    assert len(back["parts"]) == 1 and not (anydata.folder_of(first["id"]) / "lines-2.parquet").exists()
    assert facts(more(tmp_path, first, text, "add"))["units"].sum() == before["units"].sum() + 180
    with pytest.raises(anydata.CantRead, match="replace"):
        more(tmp_path, first, text, "overwrite")


def test_other_products_for_the_same_days_are_suggested_as_an_addition(tmp_path):
    first = add(write(tmp_path, HEAD + rows("2024-01-01", 40)))
    found = anydata.check_more(first["id"], anydata.Source([write(tmp_path, HEAD + rows("2024-01-01", 40, items=("Bagel",)), "b.csv")]))
    assert found["suggest"] == "add" and found["overlap"]["same"] == 0 and found["stranger"]


def test_columns_may_move_but_not_go_missing(tmp_path):
    first = add(write(tmp_path, HEAD + rows("2024-01-01", 40)))
    moved = more(tmp_path, first, "SHOP,units,sales,product,date\nNorth,4,12,Loaf,2024-02-10\n")
    assert (moved["used"], moved["last"]) == (81, "2024-02-10")
    with pytest.raises(anydata.CantRead, match="no column called Sales"):
        more(tmp_path, first, "Date,Product,Shop,Units\n2024-02-11,Loaf,North,4\n")
    with pytest.raises(anydata.CantRead, match="None of the rows"):
        anydata.check_more(first["id"], anydata.Source([write(tmp_path, HEAD + "x,Loaf,North,,\n", "bad.csv")]))
    assert [d["used"] for d in anydata.saved()] == [81] and not list(anydata.root().glob(".*"))


def test_dates_that_read_both_ways_follow_the_dataset(tmp_path):
    first = add(write(tmp_path, "Date,Product,Units\n" + "".join(f"{d:%d/%m/%Y},Loaf,2\n" for d in days("2024-01-01", 60))))
    done = more(tmp_path, first, "Date,Product,Units\n03/04/2024,Loaf,2\n04/04/2024,Loaf,2\n")
    assert done["last"] == "2024-04-04"


def test_numbered_days_carry_on_from_where_the_first_file_stopped(tmp_path):
    wide = lambda a, b: "item," + ",".join(f"d_{i}" for i in range(a, b)) + "\nLoaf," + ",".join("1" for _ in range(a, b)) + "\n"
    first = add(write(tmp_path, wide(1, 11)), {"start": "2024-01-01"})
    assert first["last"] == "2024-01-10"
    done = more(tmp_path, first, wide(11, 21))
    assert (done["first"], done["last"], done["used"]) == ("2024-01-01", "2024-01-20", 20)


def test_a_dataset_from_before_has_to_be_loaded_again(tmp_path):
    first = add(write(tmp_path, HEAD + rows("2024-01-01", 40)))
    p = anydata.folder_of(first["id"]) / "meta.json"
    p.write_text(json.dumps({k: v for k, v in json.loads(p.read_text()).items() if k != "parts"}))
    with pytest.raises(anydata.CantRead, match="Load its file again"):
        more(tmp_path, first, HEAD + rows("2024-03-01", 2))
    with pytest.raises(anydata.CantRead, match="Load its file again"):
        anydata.undo_more(first["id"])


def test_files_are_added_and_undone_over_the_api_and_the_page_shows_it(client, tmp_path):
    first = add(write(tmp_path, HEAD + rows("2024-01-01", 40)))
    units = lambda: client.get("/api/datasets/view", params={"id": first["id"], "measure": "units"}).json()["totals"]["units"]["value"]
    assert units() == 160
    found = client.post("/api/datasets/more/look", params={"id": first["id"]}, files={"file": ("w.csv", io.BytesIO((HEAD + rows("2024-02-10", 5)).encode()))}).json()
    ask = {"id": first["id"], "upload_id": found["upload_id"], "filename": "w.csv", "how": found["suggest"]}
    assert client.post("/api/datasets/more", json=ask | {"how": "x"}).status_code == 400
    assert client.post("/api/datasets/more", json=ask).json()["used"] == 90 and units() == 180
    assert not list((tmp_path / "pending").iterdir())
    assert client.post("/api/datasets/undo", json={"id": first["id"]}).status_code == 200 and units() == 160
    assert client.post("/api/datasets/undo", json={"id": first["id"]}).status_code == 400
    bad = client.post("/api/datasets/more/look", params={"id": first["id"]}, files={"file": ("c.csv", io.BytesIO(b"Colour\nred\n"))})
    assert bad.status_code == 400 and not list((tmp_path / "pending").iterdir())


def test_bad_requests_are_refused(client):
    assert client.post("/api/datasets/look", files={"file": ("x.exe", io.BytesIO(b"x"))}).status_code == 400
    assert client.get("/api/datasets/view", params={"id": "../../etc"}).status_code == 404
    assert client.post("/api/datasets/remove", json={"id": ".."}).status_code == 404


def test_only_analysts_load_and_the_online_demo_never_does():
    from api import main
    for path in ("/api/datasets/look", "/api/datasets/add", "/api/datasets/remove", "/api/datasets/more/look", "/api/datasets/more", "/api/datasets/undo"):
        assert main.ROLE_NEEDED[path] == "analyst" and path in main.OFF_IN_PUBLIC_DEMO


# ------------------------------------------------------------ questions in plain English

def two_brands(tmp_path):
    """Shop 1 sells less in the second year, Shop 2 more. ON is a region, and one brand is called Best."""
    rows = [(d, f"Shop {s}", "ON" if s == 1 else "Quebec", b, f"{b} {kind}", 10, 10.0 * k * (0.9 if s == 1 and i >= 52 else 1.2 if i >= 52 else 1))
            for i, d in enumerate(days("2024-01-06", 104, 7)) for s in (1, 2) for b, k in (("Oak & Rye", 3), ("Best", 1)) for kind in ("Rye Bread", "Buns")]
    p = tmp_path / "two.csv"
    pd.DataFrame(rows, columns=["Week Ending", "Store", "Region", "Brand", "Product", "Units", "Sales $"]).to_csv(p, index=False)
    return add(p)["id"]


def first(answer):
    return list(answer["rows"][0].values())


def test_questions_agree_with_the_datasets_page(tmp_path):
    i = two_brands(tmp_path)
    for measure in ("sales", "units", "price"):
        for by in ("store", "brand", "product", "region"):
            page = {r["name"]: r for r in anyview.view(i, measure, by)["breakdown"]}
            said = askfile.ask(i, f"change in {'average price' if measure == 'price' else measure} by {by}")
            assert len(said["rows"]) == len(page)
            for r in said["rows"]:
                assert r["change %"] == pytest.approx(100 * page[r[by]]["change"], abs=0.06)
    assert askfile.ask(i, "total sales")["rows"][0]["sales ($)"] == pytest.approx(anyview.view(i, "sales")["totals"]["sales"]["value"], abs=0.01)
    losing = askfile.ask(i, "which store is losing sales?")
    assert (first(losing)[0], losing["rows"][0]["change %"], losing["ignored"]) == ("Shop 1", -10.0, [])
    assert first(askfile.ask(i, "which store is growing"))[0] == "Shop 2"
    assert askfile.ask(i, "share by brand")["rows"] == [{"brand": "Oak & Rye", "share (%)": 75.0}, {"brand": "Best", "share (%)": 25.0}]
    assert {r["share (%)"] for r in askfile.ask(i, "share of Oak & Rye by store")["rows"]} == {75.0}


def test_names_and_dates_in_a_question(tmp_path):
    i = two_brands(tmp_path)
    ask = lambda q, c=None: askfile.ask(i, q, c)
    assert ask("sales in ON by brand")["context"]["filters"] == {"region": ["ON"]}
    assert "filters" not in ask("sales growth on last year by brand")["context"]                 # the word 'on' isn't the region
    assert ask("sales of rye bread by brand")["row_count"] == 2                                  # part of a name finds every product with it
    assert ask("units in December")["ignored"] == ["december"] and ask("sales of muffins")["ignored"] == ["muffins"]
    assert ask("units last 13 weeks")["rows"][0]["units"] == 13 * 8 * 10
    assert ask("lowest 1 store by sales")["rows"][0]["store"] == "Shop 1"
    a = ask("units by brand last 13 weeks")
    b = ask("only Shop 1", a["context"])
    assert b["follow_up"] and b["rows"][0]["units"] == 13 * 2 * 10
    assert ask("every store", b["context"])["rows"] == a["rows"]


def test_what_a_file_cannot_answer_is_said(tmp_path):
    i = add(write(tmp_path, "Item,Price\nLoaf,2\nBun,1\n"))["id"]
    assert first(askfile.ask(i, "which product is cheapest")) == ["Bun", 1.0]
    for q in ("sales by product", "price by store", "price by month", "which product price rose", "forecast the price", "how many products", "hello there"):
        with pytest.raises(anydata.CantRead):
            askfile.ask(i, q)


def test_a_reply_it_does_not_understand_is_not_answered_with_the_last_answer(tmp_path):
    i = two_brands(tmp_path)
    last = askfile.ask(i, "units by brand")["context"]
    with pytest.raises(anydata.CantRead, match="didn't understand"):
        askfile.ask(i, "hello there", last)
    assert askfile.ask(i, "every brand", last)["follow_up"]


def test_context_from_the_browser_is_not_trusted(client, tmp_path):
    i = two_brands(tmp_path)
    bad = {"metric": "dollars; DROP", "dim": "period) --", "filters": {"brand": ["x' OR 1=1", 3], "d": ["y"]}, "time": {"kind": "year", "y": "2024 OR 1"}, "top": True}
    r = client.post("/api/datasets/ask", json={"id": i, "question": "what about units", "context": bad})
    assert r.status_code == 200 and r.json()["context"] == {"metric": "units"}
    assert client.post("/api/datasets/ask", json={"id": "../x", "question": "total sales"}).status_code == 404


# ------------------------------------------------------------ the report

def test_the_report_says_what_the_page_says(client, tmp_path):
    i = two_brands(tmp_path)
    v = anyview.view(i, "sales", "brand")
    up, down = (filereport.movers(v["dataset"], "sales", "store", d) for d in (False, True))
    assert ([r["name"] for r in up], [r["name"] for r in down], down[0]["pct"]) == (["Shop 2"], ["Shop 1"], pytest.approx(-0.1))
    said = " ".join(filereport.headlines(v, "store", up, down))
    assert f"Sales were {filereport.show(v['totals']['sales']['now'], 'sales', '$')} in the latest 52 weeks, up 5.0% on a year earlier." in said
    assert "came from prices" in said and "The store or retailer that lost most was Shop 1: −$416 (−10.0%)." in said and "next 13 weeks" in said
    v["forecast"]["backtest"]["total_error"] = 9                                                # a forecast that did worse than last year says so
    assert "Treat it with care" in " ".join(filereport.headlines(v, "store", up, down))
    r = client.get("/api/datasets/report", params={"id": i})
    assert r.content.startswith(b"%PDF") and "test-report-2025-12-27.pdf" in r.headers["content-disposition"]
    assert client.get("/api/datasets/report", params={"id": "../x"}).status_code == 404


@pytest.mark.parametrize("text", ["Item,Price\nLoaf,2\nBun,1\n", "Units\n3\n4\n", "Item,Units\n<b>Łódź & ₹ 'x',3\nBun,-1\n",
                                  "Date,Item,Units\n2024-01-01,Loaf,3\n2024-01-02,Loaf,0\n"])
def test_a_small_or_odd_file_still_gets_a_report(tmp_path, text):
    assert filereport.pdf(add(write(tmp_path, text))["id"])[0].startswith(b"%PDF")


def test_how_the_report_writes_numbers():
    assert [filereport.show(x, "sales", "$") for x in (-0.001, 19_640, 20_000, 99_990, 123_456)] == ["$0", "$19.6K", "$20K", "$100K", "$123K"] and filereport.show(-1234567, "sales", "£") == "−£1.23M" and filereport.pct(-0.05) == "−5.0%"


def test_a_dataset_deleted_while_reading_is_a_404(client, tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("date,product,units\n" + "".join(f"2026-01-{d:02},Loaf,{d}\n" for d in range(1, 29)))
    meta = add(p)
    (anydata.root() / meta["id"] / "facts.parquet").unlink()
    r = client.get("/api/datasets/view", params={"id": meta["id"]})
    assert r.status_code == 404 and "no longer there" in r.json()["detail"]


def test_a_dataset_swapped_while_reading_is_read_again(tmp_path, monkeypatch):
    p = tmp_path / "s.csv"
    p.write_text("date,product,units\n" + "".join(f"2026-01-{d:02},Loaf,{d}\n" for d in range(1, 29)))
    meta, real, tries = add(p), anyview.View, []

    def garbled_once(*a):
        tries.append(a)
        if len(tries) == 1:
            raise duckdb.Error("don't know what type")
        return real(*a)
    monkeypatch.setattr(anyview, "View", garbled_once)
    assert anyview.view(meta["id"])["measure"] == "units" and len(tries) == 2


def test_a_dataset_deleted_while_listing_is_skipped(tmp_path, monkeypatch):
    class Listed:
        def glob(self, _):
            return [tmp_path / "gone" / "meta.json"]
    monkeypatch.setattr(anydata, "root", Listed)
    assert anydata.saved() == []
