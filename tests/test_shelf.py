"""Brand prices: our brands against others in the same shop and kind of product. All prices here are made up."""
from datetime import date, timedelta

import pandas as pd
import pytest

from growthlens import anydata, anyview, shelf


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(anydata, "root", lambda: tmp_path / "datasets")
    anyview._view.cache_clear()
    shelf._view.cache_clear()


def add(tmp_path, rows, cols=("date", "vendor", "product_name", "brand", "upc", "size", "current_price", "old_price")):
    p = tmp_path / "p.csv"
    pd.DataFrame(rows, columns=list(cols)).to_csv(p, index=False)
    src = anydata.Source([p])
    found = anydata.look(src)
    return anydata.load(src, "Prices", {r: m["column"] for r, m in found["mapping"].items()}, found["options"])


def facts(meta, sql):
    import duckdb
    return duckdb.execute(sql.format(f=f"'{anydata.folder_of(meta['id']) / 'facts.parquet'}'")).fetchall()


SHELF = [("Ours", "White Bread", "1001", "500g", 2.0), ("Ours", "Plain Bagels", "1002", "400 g", 4.0),
         ("Rival A", "Soft White Bread", "2001", "500g", 4.0), ("Rival B", "White Bread Loaf", "2002", "1 kg", 8.0), ("Rival C", "Old Style White Bread", "2003", "500g", 40.0 / 11),
         ("Rival A", "Bagels", "2004", "400g", 3.2)]


def year(shop="Shop 1", weeks=70, items=SHELF, factor=1.0, was=None):
    out = []
    for i in range(weeks):
        d = date(2024, 1, 6) + timedelta(days=7 * i)
        for brand, name, upc, size, price in items:
            on = was and brand == "Ours" and i % 4 == 0
            out.append((d, shop, name, brand, upc, size, round(price * factor, 4), round(price * factor * 2, 4) if on else None))
    return out


# ------------------------------------------------------------ reading the file

@pytest.mark.parametrize("text, grams", [("675g", 675), ("6 un - 450\u00a0g", 450), ("6 x 75 g", 450), ("1.8 kg., 4 Each", 1800), ("White Bread, 675 Gram", 675), ("large 6 pack384g", 384),
                                         ("20g protein bagels, 340 g", 340), ("1 lb", 453.6), ("6 each", None), ("8un", None), ("100% whole grains", None), ("", None), (None, None)])
def test_pack_sizes(text, grams):
    assert anydata.grams(text) == grams


@pytest.mark.parametrize("name, kind", [
    ("Thick Slice Original White Bread", "White bread"), ("White with Whole Grains Bread", "Whole wheat and grain bread"), ("White Bread with added Oat Hull Fibre", "White bread"),
    ("Italian Style 100% Whole Wheat Bread", "Whole wheat and grain bread"), ("Gluten Free White Bread", "Gluten-free or keto"), ("Cinnamon Raisin Bagels", "Bagels"), ("Hot Dog Buns", "Buns and rolls"),
    ("Large Tortillas", "Tortillas and wraps"), ("Bread Crumbs", None), ("Bread Basket", None), ("Pizza Bagel Bites", None), (None, None)])
def test_kinds_of_bread(name, kind):
    assert shelf.kind(name) == kind


def test_a_barcode_with_or_without_leading_zeros_is_one_product(tmp_path):
    m = add(tmp_path, [("2024-01-06", "A", "Loaf", "Ours", "063400050105", "500g", 2, None), ("2024-01-06", "B", "Loaf", "Ours", "63400050105", "500g", 3, None)] * 3)
    assert m["counts"]["product"] == 1 and any("leading zeros" in n for n in m["notes"])


def test_a_missing_brand_is_read_from_the_name_but_not_from_an_ordinary_word(tmp_path):
    branded = [("2024-01-06", "A", n, b, None, "500g", 2, None) for n, b in (("Rye Loaf", "Old Mill"), ("White Bread", "Old Mill"), ("White Buns", "Old Mill"), ("Cake", "White"))]
    bare = [("2024-01-06", "B", n, None, None, "500g", 2, None) for n in ("OLD MILL - Rye", "Old Mill® Bagels", "White Rolls", "Unknown Rye")]
    got = dict(facts(add(tmp_path, branded + bare), "SELECT product, brand FROM {f} WHERE store = 'B'"))
    assert got == {"OLD MILL - Rye": "Old Mill", "Old Mill® Bagels": "Old Mill", "White Rolls": None, "Unknown Rye": None}


def test_a_brand_one_letter_off_a_much_bigger_one_is_joined(tmp_path):
    rows = [("2024-01-06", "A", f"Loaf {i}", b, None, "500g", 2, None) for b, n in (("Country Harvest", 20), ("County Harvest", 2), ("Rival", 9), ("Rivals", 1)) for i in range(n)]
    assert {b for (b,) in facts(add(tmp_path, rows), "SELECT DISTINCT brand FROM {f}")} == {"Country Harvest", "Rival", "Rivals"}


# ------------------------------------------------------------ the comparison

def test_brands_are_compared_by_weight_in_the_same_shop_and_kind(tmp_path):
    m = add(tmp_path, year() + year("Dear shop", factor=2))
    anydata.choose_brands(m["id"], ["Ours"])
    v = shelf.view(m["id"])
    white = [r for r in v["by_kind"] if r["kind"] == "White bread"]
    assert white[0]["gap"] == pytest.approx(-0.5)                       # 0.40 against 0.80 per 100 g; the kilo loaf isn't "twice the price"
    assert [r["kind"] for r in v["by_kind"]] == ["White bread"]         # only one other bagel: too few to say
    assert {r["store"]: round(r["gap"], 3) for r in v["by_shop"]} == {"Dear shop": -0.5, "Shop 1": -0.5}
    one = shelf.view(m["id"], against="Rival A")
    assert {r["kind"]: round(r["gap"], 3) for r in one["by_kind"]} == {"White bread": -0.5, "Bagels": 0.25}


def test_a_case_at_many_times_the_usual_price_is_left_out(tmp_path):
    m = add(tmp_path, year(items=[*SHELF, ("Ours", "White Bread Case", "1009", "500g", 90.0)]))
    anydata.choose_brands(m["id"], ["Ours"])
    v = shelf.view(m["id"])
    assert v["counted"]["items"] - v["counted"]["fair"] == 1 and v["total"]["gap"] == pytest.approx(-0.5)


def test_sales_are_counted_only_where_the_shop_shows_them(tmp_path):
    m = add(tmp_path, year(was=True) + year("Silent shop"))
    anydata.choose_brands(m["id"], ["Ours"])
    s = shelf.view(m["id"], weeks=52)["sale"]
    ours = next(b for b in s["brands"] if b["brand"] == "Ours")
    assert s["shops"] == ["Shop 1"] and ours["share"] == pytest.approx(0.25, abs=0.03) and ours["depth"] == pytest.approx(0.5)


def test_the_same_product_in_two_shops(tmp_path):
    m = add(tmp_path, year() + year("Dear shop", factor=1.5) + year("New shop", factor=3)[-6:])      # one week only: not compared
    anydata.choose_brands(m["id"], ["Ours"])
    r = next(x for x in shelf.view(m["id"])["shops"] if x["product"] == "White Bread")
    assert r["prices"] == {"Shop 1": 2, "Dear shop": 3} and r["spread"] == pytest.approx(0.5) and r["grams"] == 500


def test_nothing_is_guessed_about_which_brands_are_ours(tmp_path):
    m = add(tmp_path, year())
    v = shelf.view()
    assert v["ours"] == [] and v["by_brand"] == [] and v["dataset"]["id"] == m["id"]
    with pytest.raises(anydata.CantRead, match="no brand called"):
        anydata.choose_brands(m["id"], ["Nope"])


def test_a_file_without_sizes_is_not_offered(tmp_path):
    assert shelf.view() == {"datasets": [], "dataset": None}
    m = add(tmp_path, [r[:5] + (None,) + r[6:] for r in year()])
    assert shelf.view()["dataset"] is None
    with pytest.raises(anydata.CantRead, match="pack sizes"):
        shelf.view(m["id"])


def test_over_the_api(tmp_path):
    from fastapi.testclient import TestClient

    from api import main
    c = TestClient(main.app)
    assert c.get("/api/datasets").json()["brand_prices"] is False
    m = add(tmp_path, year())
    assert c.get("/api/datasets").json()["brand_prices"] is True
    assert c.post("/api/datasets/brands", json={"id": m["id"], "brands": ["Nope"]}).status_code == 400
    assert c.post("/api/datasets/brands", json={"id": "../x", "brands": []}).status_code == 404
    assert c.post("/api/datasets/brands", json={"id": m["id"], "brands": ["Ours"]}).json() == {"ours": ["Ours"]}
    assert c.get("/api/datasets/brand-prices").json()["total"]["gap"] == pytest.approx(-0.5)
    assert c.get("/api/datasets/brand-prices", params={"weeks": 7}).status_code == 400
    assert main.ROLE_NEEDED["/api/datasets/brands"] == "analyst" and "/api/datasets/brands" in main.OFF_IN_PUBLIC_DEMO
