"""Product attributes: the team's own tags, stored outside the model and usable as filters."""
import json

import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import analytics, attributes as A

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_tags(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "PATH", tmp_path / "product_attributes.json")


def segs(upcs):
    return {p["segment"] for p in A.products() if p["upc"] in upcs}


def test_starter_tags_come_from_segments():
    assert A.names() == ["Better-for-you", "Breakfast", "Barbecue season"]
    assert segs(A.members("Breakfast")) == {"Bagels", "English Muffins"}
    assert all(a["starter"] for a in json.loads(A.PATH.read_text())["attributes"])


def test_create_assign_remove_delete():
    A.create("New this year", "Launched in 2026", "tester")
    upcs = [p["upc"] for p in A.products() if p["is_ours"]][:2]
    A.assign("new this year", upcs, True, "tester")          # names match case-insensitively
    assert sorted(A.members("New this year")) == sorted(upcs)
    A.assign("New this year", upcs[:1], False, "tester")
    assert A.members("New this year") == upcs[1:]
    reg = json.loads(A.PATH.read_text())
    assert reg["updated_by"] == "tester"
    A.delete("New this year", "tester")
    assert "New this year" not in A.names()


@pytest.mark.parametrize("bad", ["", "All", "no tag", "x" * 41, "<script>", "a;drop"])
def test_bad_names_refused(bad):
    with pytest.raises(ValueError):
        A.create(bad, "", "tester")


def test_duplicates_and_unknowns_refused():
    with pytest.raises(ValueError):
        A.create("breakfast", "", "tester")
    with pytest.raises(ValueError):
        A.assign("Breakfast", ["000000000000"], True, "tester")
    with pytest.raises(ValueError):
        A.members("Nope")


def test_sales_filtered_to_a_tag():
    r = analytics.sales("segment", "all", attr="Breakfast")
    assert {x["name"] for x in r["by"]} == {"Bagels", "English Muffins"}
    assert len(r["trend"]) == 52
    whole = analytics.sales("segment", "all")
    assert sum(x["dollars_l52"] for x in r["by"]) == pytest.approx(
        sum(x["dollars_l52"] for x in whole["by"] if x["name"] in ("Bagels", "English Muffins")))


def test_sales_by_tag_counts_overlaps_against_the_true_total():
    upc = A.members("Breakfast")[0]
    A.assign("Better-for-you", [upc], True, "tester")             # now in two tags
    r = analytics.sales("attribute", "all")
    names = {x["name"] for x in r["by"]}
    assert {"Better-for-you", "Breakfast", "Barbecue season", "No tag"} <= names
    total = analytics.sales("brand", "all")
    true_change = sum(x["contribution_pct"] for x in total["by"])
    assert sum(x["contribution_pct"] for x in r["by"]) != pytest.approx(true_change)   # overlap is visible
    assert r["overlap_note"]


def test_share_within_a_tag_adds_to_one():
    sh = analytics.share(attr="Barbecue season")
    assert sum(c["share_l52"] for c in sh["change"]) == pytest.approx(1)


def test_empty_tag_returns_nothing_not_an_error():
    A.create("Empty", "", "tester")
    assert analytics.sales("brand", "all", attr="Empty")["by"] == []


def test_api_round_trip_and_errors():
    r = client.get("/api/attributes")
    assert r.status_code == 200 and len(r.json()["products"]) == 26
    r = client.post("/api/attributes/create", json={"name": "Gluten-free", "description": "No wheat"})
    assert r.status_code == 200 and "Gluten-free" in [a["name"] for a in r.json()["attributes"]]
    upc = r.json()["products"][0]["upc"]
    r = client.post("/api/attributes/assign", json={"name": "Gluten-free", "upcs": [upc]})
    assert next(p for p in r.json()["products"] if p["upc"] == upc)["tags"][-1] == "Gluten-free"
    assert client.post("/api/attributes/create", json={"name": "All"}).status_code == 400
    assert client.get("/api/sales", params={"attr": "Nope"}).status_code == 400
    assert client.get("/api/share", params={"attr": "Gluten-free"}).status_code == 200
    assert "Gluten-free" in client.get("/api/filters").json()["attributes"]
    assert client.post("/api/attributes/delete", json={"name": "Gluten-free"}).status_code == 200
