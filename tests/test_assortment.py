"""Assortment review: risk ranking by sales per point, the cost of a cut, and competitor openings."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import assortment as A

client = TestClient(app)


@pytest.fixture(scope="module", params=["ValuMax", "Northway Grocers"])
def rv(request):
    r = A.review(request.param)
    return r, pd.DataFrame(r["items"])


def test_every_item_at_the_retailer_is_ranked_once(rv):
    r, d = rv
    assert len(d) == d["items"].iloc[0] == 26 and d.is_ours.sum() == 10
    assert sorted(d.per_point_rank) == list(range(1, 27))
    assert d.sort_values("per_point_rank").per_point.is_monotonic_decreasing


def test_bottom_quarter_is_at_risk_and_gets_a_call(rv):
    _, d = rv
    assert set(d[d.at_risk].per_point_rank) == set(range(20, 27))
    ours = d[d.is_ours]
    assert set(ours[ours.at_risk].verdict) <= {"defend", "watch"}
    assert set(ours[~ours.at_risk].verdict) <= {"keep", "grow"}
    assert (ours[ours.verdict == "watch"].yoy_pct >= A.GROWING).all()
    assert set(d[~d.is_ours & d.at_risk].verdict) == {"opening"}


def test_cut_costs_are_sales_less_what_we_keep(rv):
    _, d = rv
    o = d[d.is_ours]
    # we_keep_pct is sent rounded to 4 places, so allow that much of the item's sales
    assert ((o.cut_cost_us - o.dollars_l52 * (1 - o.we_keep_pct)).abs() <= o.dollars_l52 * 1e-4).all()
    assert ((o.we_keep_pct >= 0) & (o.we_keep_pct < 1)).all()
    # Maple Hearth buns: no other brand of ours makes buns, so a cut costs us all of it
    buns = o[o.description.str.contains("Buns")]
    assert (buns.we_keep_pct == 0).all()
    c = d[~d.is_ours]
    assert (c.gain_if_cut <= c.dollars_l52).all() and (c.gain_if_cut >= 0).all()


def test_shoppers_follow_the_switching_study():
    sw = A._switching()
    stay, ours = A._where_shoppers_go("Hearthstone", {"Maple Hearth", "Sunfield", "Prairie Oven"}, sw)
    assert stay == pytest.approx(0.85)
    assert ours == pytest.approx(31 / (31 + 22 + 12))
    # no brand of the segment in the study: falls back to every brand it names
    _, ours_any = A._where_shoppers_go("Hearthstone", set(), sw)
    assert ours_any == pytest.approx(31 / 85)


def test_the_item_to_offer_is_a_falling_one():
    r = A.review("ValuMax")
    offer = next(l for l in r["lines"] if l.startswith("If the buyer asks"))
    assert "English Muffins" in offer
    assert r["summary"]["defend"] == 3 and r["summary"]["at_risk"] == 5


def test_buyer_safe_and_api():
    r = client.get("/api/assortment", params={"banner": "Cedar Market"})
    assert r.status_code == 200
    text = " ".join(r.json()["lines"]).lower() + r.json()["method"].lower()
    assert not any(w in text for w in ("margin", "roi", "trade spend", "funding"))
    assert client.get("/api/assortment", params={"banner": "Nope"}).status_code == 400
