"""Out-of-stock signals, checked against the outages planted in the demo POS (_generator_oos.csv)."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import alerts, availability as A, config

client = TestClient(app)


@pytest.fixture(scope="module")
def key():
    k = pd.read_csv(config.RAW_DIR / "_generator_oos.csv", dtype={"upc_as_sent": str})
    k["first_week"] = pd.to_datetime(k.first_week)
    k["last_week"] = pd.to_datetime(k.last_week)
    return k


def planted_weeks(key):
    out = set()
    for r in key.itertuples():
        for w in pd.date_range(r.first_week, r.last_week, freq="7D"):
            out.add((r.store, r.upc_as_sent, w))
    return out


def found_weeks():
    return {(r.store, r.upc, r.week_ending) for r in A.store_weeks().itertuples()}


def same_item(sent: str, upc: str) -> bool:      # Lakeshore sends UPCs without the check digit
    return upc.startswith(sent)


def test_finds_every_planted_week_and_nothing_else(key):
    planted = planted_weeks(key)
    found = found_weeks()
    assert len(found) == len(planted)
    for store, sent, w in planted:
        assert any(s == store and same_item(sent, u) and fw == w for s, u, fw in found), (store, sent, w)


def test_feed_gaps_are_not_out_of_stocks():
    """Six Lakeshore Quebec stores sent nothing for five weeks: Data health, not empty shelves."""
    d = A.store_weeks()
    gap = d[(d.store.isin([f"LQC{i:03d}" for i in (1, 3, 5, 8, 11, 13)]))
            & d.week_ending.between("2026-09-05", "2026-10-03")]
    assert gap.empty


def test_outages_group_back_to_back_weeks(key):
    e = A.events()
    assert len(e) == len(key)
    for r in key.itertuples():
        m = e[(e.store == r.store) & (e.first_week == r.first_week)]
        assert len(m) == 1, r
        got = m.iloc[0]
        assert got.weeks == r.weeks and got.kind == r.kind and bool(got.still_out) == bool(r.still_out)
        assert got.lost_units == pytest.approx(r.units_lost, rel=0.35)


def test_view_out_now_and_repeat_problems(key):
    v = A.view()
    now = key[key.still_out]
    assert [o["store"] for o in v["out_now"]] == now.store.tolist()
    rep = key.groupby("store").size()
    assert [c["store"] for c in v["chronic"]] == rep[rep >= 3].index.tolist()
    assert v["summary"]["lost_52"] == pytest.approx(sum(x["lost_dollars"] for x in v["weekly"]), abs=1)
    assert v["coverage"]["not_covered"] == ["Cedar Market", "ValuMax"]
    with pytest.raises(ValueError):
        A.view("ValuMax")


def test_alert_fires_only_where_shelves_are_empty_now():
    rule = next(r for r in alerts.load_rules() if r["metric"] == "oos_lost")
    _, firing = alerts.check([rule])
    assert [a["scope"] for a in firing] == ["Northway Grocers"]
    assert "still out in the latest week" in firing[0]["message"]


def test_alert_rule_validation():
    ok = {"id": "x", "metric": "oos_lost", "by": "market", "op": ">", "threshold": 50}
    assert alerts.validate(ok)["by"] == "market"
    with pytest.raises(ValueError):
        alerts.validate({**ok, "by": "segment"})


def test_api():
    r = client.get("/api/availability")
    assert r.status_code == 200 and r.json()["summary"]["out_now"] == 1
    assert client.get("/api/availability", params={"banner": "Lakeshore Foods"}).json()["summary"]["out_now"] == 0
    assert client.get("/api/availability", params={"banner": "ValuMax"}).status_code == 400
