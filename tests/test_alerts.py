"""KPI alerts (growthlens/alerts.py): the rules find the planted problems, keep their status
across checks, and only analysts can take ownership of one."""
import json

import pytest
from fastapi.testclient import TestClient

import api.main as main
from growthlens import alerts, auth

PW = "correct horse battery"


@pytest.fixture
def register(monkeypatch, tmp_path):
    """Each test gets its own alert register, so the demo's register is never touched."""
    monkeypatch.setattr(alerts, "REGISTER_PATH", tmp_path / "alert_register.json")
    return tmp_path / "alert_register.json"


@pytest.fixture(scope="module")
def fired():
    return alerts.check()


def find(firing, rule_id, scope):
    return next((a for a in firing if a["rule_id"] == rule_id and a["scope"] == scope), None)


# ------------------------------------------------------------------ rules
def test_shipped_rules_are_valid():
    rules = alerts.load_rules()
    assert {r["metric"] for r in rules} <= set(alerts.METRICS)
    assert len({r["id"] for r in rules}) == len(rules)


@pytest.mark.parametrize("bad, says", [
    ({"metric": "nope"}, "metric must be"),
    ({"by": "store"}, "by must be"),
    ({"metric": "promo_net", "by": "banner"}, "by must be"),
    ({"op": ">="}, "op must be"),
    ({"threshold": "low"}, "threshold must be"),
    ({"weeks": 0}, "weeks must be"),
    ({"weeks": 2.5}, "weeks must be"),
    ({"high": 0.0}, "high must be further"),
])
def test_bad_rules_are_refused_with_a_reason(bad, says):
    good = {"id": "r", "metric": "sales_yoy", "by": "banner", "op": "<", "threshold": -0.05}
    with pytest.raises(ValueError, match=says):
        alerts.validate({**good, **bad})


def test_duplicate_rule_ids_are_refused(tmp_path):
    r = {"id": "same", "metric": "sales_yoy", "by": "banner", "op": "<", "threshold": -0.05}
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"rules": [r, r]}))
    with pytest.raises(ValueError, match="unique"):
        alerts.load_rules(p)


# ------------------------------------------------------------------ what fires
def test_planted_retailer_decline_fires_high(fired):
    latest, firing = fired
    a = find(firing, "sales-drop-retailer", "Lakeshore Foods")
    assert a and a["severity"] == "high" and a["value"] < -0.10
    assert latest == "2026-12-12"
    assert "Lakeshore Foods: our sales" in a["message"]


def test_planted_bagel_collapse_fires_on_sales_share_and_price(fired):
    _, firing = fired
    for rule in ("sales-drop-segment", "share-loss-segment", "price-index-jump"):
        assert find(firing, rule, "Bagels"), rule


def test_promotions_losing_money_fire_by_segment(fired):
    _, firing = fired
    promo = [a for a in firing if a["rule_id"] == "promo-losing-money"]
    assert promo and all(a["value"] < -10000 for a in promo)


def test_healthy_scopes_stay_quiet(fired):
    _, firing = fired
    assert not find(firing, "sales-drop-retailer", "Northway Grocers")   # -0.6%: inside the threshold
    assert not find(firing, "sales-drop-segment", "Sourdough")           # premium is growing


def test_tiny_scopes_are_skipped():
    rule = alerts.validate({"id": "x", "metric": "sales_yoy", "by": "segment", "op": ">", "threshold": -1,
                            "min_dollars_ya": 10 ** 12})
    _, firing = alerts.check([rule])
    assert firing == []


# ------------------------------------------------------------------ lifecycle
def _alert(key="k1", value=-0.2):
    return {"alert_key": key, "rule_id": "r", "scope": "S", "label": "L", "value": value,
            "severity": "high", "message": "m"}


def test_status_follows_the_data_week_not_the_number_of_checks(register):
    assert alerts.sync("2026-12-05", [_alert()])[0]["status"] == "new"
    assert alerts.sync("2026-12-05", [_alert()])[0]["status"] == "new"       # checked again, same week
    assert alerts.sync("2026-12-12", [_alert()])[0]["status"] == "ongoing"   # still firing a week later


def test_acknowledged_stays_acknowledged_while_firing(register):
    alerts.sync("2026-12-05", [_alert()])
    out = alerts.acknowledge("k1", "  Priya  ", "calling the buyer")
    assert out["owner"] == "Priya" and out["status"] == "acknowledged"
    again = alerts.sync("2026-12-12", [_alert()])[0]
    assert again["status"] == "acknowledged" and again["owner"] == "Priya"


def test_cleared_then_fires_again_as_new(register):
    alerts.sync("2026-12-05", [_alert()])
    alerts.acknowledge("k1", "Priya")
    alerts.sync("2026-12-12", [])
    reg = json.loads(register.read_text())
    assert reg["k1"]["status"] == "cleared" and reg["k1"]["cleared_week"] == "2026-12-12"
    back = alerts.sync("2026-12-19", [_alert()])[0]
    assert back["status"] == "new" and back["owner"] is None and back["fired_before"] is True


def test_acknowledge_needs_an_owner_and_a_live_alert(register):
    alerts.sync("2026-12-05", [_alert()])
    with pytest.raises(ValueError, match="Owner"):
        alerts.acknowledge("k1", "   ")
    with pytest.raises(KeyError):
        alerts.acknowledge("nope", "Priya")
    alerts.sync("2026-12-12", [])
    with pytest.raises(ValueError, match="cleared"):
        alerts.acknowledge("k1", "Priya")


def test_alert_keys_are_stable():
    assert alerts.alert_key("r", "Bagels") == alerts.alert_key("r", "Bagels")
    assert alerts.alert_key("r", "Bagels") != alerts.alert_key("r", "Bagel")


# ------------------------------------------------------------------ API
def test_api_lists_alerts_and_acknowledges(register):
    c = TestClient(main.app)
    data = c.get("/api/alerts").json()
    assert data["latest_week"] == "2026-12-12" and data["alerts"] and data["rules"]
    assert [a["severity"] for a in data["alerts"]] == sorted((a["severity"] for a in data["alerts"]),
                                                            key=alerts.SEVERITY_ORDER.get)
    key = data["alerts"][0]["alert_key"]
    r = c.post("/api/alerts/ack", json={"alert_key": key, "owner": "Priya", "note": "on it"})
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"
    assert c.post("/api/alerts/ack", json={"alert_key": "nope", "owner": "Priya"}).status_code == 404
    assert c.post("/api/alerts/ack", json={"alert_key": key, "owner": ""}).status_code == 400


def test_only_analysts_can_acknowledge(register, monkeypatch, tmp_path):
    monkeypatch.setenv("GL_AUTH", "accounts")
    monkeypatch.setenv("GL_SESSION_SECRET", "x" * 40)
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setattr(auth, "_FAILS", {})
    auth.add_user("vera", PW, "viewer")
    auth.add_user("ana", PW, "analyst")
    c = TestClient(main.app)
    c.post("/api/auth/login", json={"username": "vera", "password": PW})
    key = c.get("/api/alerts").json()["alerts"][0]["alert_key"]   # viewers can read
    assert c.post("/api/alerts/ack", json={"alert_key": key, "owner": "Vera"}).status_code == 403
    c.post("/api/auth/login", json={"username": "ana", "password": PW})
    assert c.post("/api/alerts/ack", json={"alert_key": key, "owner": "Ana"}).status_code == 200


def test_scorecard_by_retailer_matches_alert_metrics():
    c = TestClient(main.app)
    r = c.get("/api/scorecard?by=banner&weeks=4")
    assert r.status_code == 200
    rows = {x["scope"]: x for x in r.json()["rows"]}
    assert set(rows) == {"Northway Grocers", "ValuMax", "Lakeshore Foods", "Cedar Market"}
    lake = rows["Lakeshore Foods"]
    assert lake["sales_yoy"] < -0.10 and lake["share_chg_pts"] < -2
    assert c.get("/api/scorecard?by=store").status_code == 400
    assert c.get("/api/scorecard?weeks=0").status_code == 400
