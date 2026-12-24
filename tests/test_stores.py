"""Store-level view: size index, like-for-like year-on-year, listing gaps and the store explanations."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import stores as S
from growthlens.db import connect

client = TestClient(app)


@pytest.fixture(scope="module")
def card():
    return pd.DataFrame(S.scorecard()["stores"])


def test_every_store_in_the_master_is_listed(card):
    con = connect(read_only=True)
    try:
        master = con.execute("SELECT count(*) FROM dim_store").fetchone()[0]
        with_rows = {r[0] for r in con.execute("SELECT DISTINCT store FROM fact_pos").fetchall()}
    finally:
        con.close()
    assert len(card) == master
    assert set(card[card.status == "no_data"].store).isdisjoint(with_rows)
    assert set(card[card.status != "no_data"].store) == with_rows


def test_size_index_averages_100_by_size_in_each_market(card):
    d = card[card.size_index.notna()]
    for (b, r), g in d.groupby(["banner", "region"]):
        assert (g.acv_weight * g.size_index).sum() / g.acv_weight.sum() == pytest.approx(100, abs=0.01), (b, r)


def test_ranks_follow_the_index_and_skip_stores_without_data(card):
    assert card[card.status == "no_data"].rank_in_region.isna().all()
    for _, g in card[card.size_index.notna()].groupby(["banner", "region"]):
        g = g.sort_values("rank_in_region")
        assert list(g.rank_in_region) == list(range(1, len(g) + 1))
        assert g.size_index.is_monotonic_decreasing


def test_feed_gaps_do_not_show_as_sales_drops(card):
    """Six Lakeshore Quebec stores missed five weeks; like-for-like yoy keeps them in line with peers."""
    q = card[(card.banner == "Lakeshore Foods") & (card.region == "Quebec") & card.yoy_pct.notna()]
    gap = q[q.status == "feed_gap"]
    assert len(gap) >= 4
    assert (gap.yoy_pct - q.yoy_pct.median()).abs().max() < 0.05
    t = pd.DataFrame(S.detail("LQC001")["trend"])
    assert len(t) == 52 and t.dollars.isna().sum() == 5


def test_listing_gaps_explain_a_low_index():
    d = S.detail("NAB014")
    gaps = [i for i in d["items"] if i["listing_gap"]]
    assert {i["description"].split()[0] for i in gaps} == {"Hearthstone"}
    assert d["store"]["size_index"] < 90 and d["listing_gap_sales"] > 0
    assert any("not on shelf here" in w for w in d["why"])


def test_out_of_stocks_and_no_data_explanations():
    assert any("out-of-stock" in w for w in S.detail("NAB005")["why"])
    none = S.detail("LQC003")
    assert none["store"]["status"] == "no_data"
    assert "aren't listed" in none["why"][0] and len(none["why"]) == 1


def test_api():
    assert client.get("/api/stores", params={"banner": "Northway Grocers", "region": "West"}).json()["summary"]["stores"] == 24
    assert client.get("/api/stores", params={"banner": "ValuMax"}).status_code == 400
    assert client.get("/api/stores", params={"banner": "Lakeshore Foods", "region": "West"}).status_code == 400
    assert client.get("/api/stores/NAB005").status_code == 200
    assert client.get("/api/stores/NOPE1").status_code == 404
