"""The Assistant on questions people really type: each is read right, or not answered and other questions offered."""
import pytest
from fastapi.testclient import TestClient

from growthlens import alerts, analytics, askpages, availability, forecast, nlq, stores
from growthlens.nlq import NotUnderstood

READ = {  # question: how it must be understood
    "are our sales up or down this year?": "change in sales by brand · our brands · 1 January 2026 to",
    "why are bagel sales down?": "change in sales by brand · Bagels · latest 52 weeks against",
    "compare Maple Hearth and Pantry Select in Quebec": "sales by brand · Maple Hearth, Pantry Select · Quebec",
    "Quebec vs Ontario sales": "sales by region · Ontario, Quebec",
    "which products sell over $500K": "sales by product · over $500,000",
    "products under $3": "average price by product · under $3.00",
    "brands with share above 20%": "dollar share by brand · over 20.0%",
    "sales by brand and region": "sales by brand and region · latest 52 weeks",
    "monthly sales by brand": "sales by brand and month",
    "sales in March 2026": "sales by brand · March 2026",
    "sales in December": "sales by brand · 1 December 2026 to 12 December 2026",
    "sales last quarter": "sales by brand · July to September 2026",
    "sales in Q2 2026 by retailer": "sales by retailer · April to June 2026",
    "sales between January and March 2026": "sales by brand · January to March 2026",
    "sales from November to January": "sales by brand · November 2025 to January 2026",
    "sales last 6 months by region": "sales by region · last 26 weeks",
    "share by brand excluding Quebec": "dollar share by brand · without Quebec",
    "everything but Quebec sales by brand": "sales by brand · without Quebec",
    "average price of bagels at Lakeshore vs Northway": "average price by retailer · Bagels · Lakeshore Foods, Northway Grocers",
    "what percent of our sales are on promotion?": "share of sales on promotion by brand · our brands",
    "who is the best retailer for Hearthstone?": "sales by retailer · Hearthstone",
    "best week for hot dog buns": "top 5: sales by week · Hot Dog Buns · all weeks, highest first",
    "worst week for our brands": "lowest 5: sales by week · our brands · all weeks, lowest first",
    "sales of sourdogh in quebec": "sales by brand · Sourdough · Quebec",
    "our sales vs Sunfield by month": "sales by month and brand · Hearthstone, Maple Hearth, Sunfield",
    "which product is falling fastest at ValuMax in Ontario?": "change in sales by product · ValuMax · Ontario",
    "sales per unit by brand": "average price by brand",
    "buns sales by region": "sales by region · Hamburger Buns, Hot Dog Buns",
    "what is our profit?": "what our promotions earned by segment",
    "did our promotions pay for themselves?": "what our promotions earned by segment",
    "which promotions lost the most money?": "what our promotions earned by promotion",
    "how much are we spending on trade?": "what our promotions earned by segment",
    "which retailer needs a call this week?": "alerts firing by retailer",
    "what should I do this week?": "alerts firing",
    "are we doing better or worse than the market?": "our sales against the whole market",
    "how are we doing?": "our sales against the whole market",
    "which product should we ask a retailer to stock more widely?": "distribution gaps",
    "where are our biggest distribution gaps?": "distribution gaps",
    "what will sales be next month?": "forecast of our sales, next 4 weeks",
    "forecast for bagels": "forecast of our sales (Bagels), next 13 weeks",
    "which stores are out of stock?": "out of stock now",
    "where do shoppers go when they leave Maple Hearth?": "where shoppers leaving Maple Hearth went",
    "is our price higher than competitors?": "our regular price against competitors",
    "top stores by sales": "our sales by store",
}
REFUSED = ["profit = 0", "asdf", "hello", "tell me a joke", "how many products do we have", "sales excluding private label", "sales in the summer",
           "average weekly sales", "2025 vs 2026 sales", "sales in March 2023", "sales in 2019", "compare sales with last month", "products with share over $500K",
           "brands growing more than 5%", "sales by brand by retailer by region", "forecast for next year", "forecast for bagels in Quebec", "profit last quarter",
           "what is out of stock at ValuMax", "which retailer is losing sales in 2025", "share by month", "how did LON015 do"]


@pytest.mark.parametrize("q", READ)
def test_hard_questions_are_read_right(q):
    r = nlq.ask(q)
    assert r["understood"].startswith(READ[q]) and r["ignored"] == [] and r["rows"] and r["answer"]


@pytest.mark.parametrize("q", REFUSED)
def test_what_it_cannot_answer_gets_questions_it_can(q):
    with pytest.raises(NotUnderstood) as e:
        nlq.ask(q)
    assert 3 <= len(e.value.suggestions) <= 5 and q not in e.value.suggestions


def test_every_question_it_can_offer_works():
    v = nlq._vocab()
    offers = {q for _k, q in askpages.catalogue(v)}
    for f in ("segment", "banner", "region", "brand"):
        for name in v[f]:
            offers |= set(askpages.suggest("x", {"filters": {f: [name]}}, v)[:1])
    assert len(offers) > 30
    for q in offers:
        r = nlq.ask(q)
        assert r["rows"] and not r["ignored"], q
    assert "did our promotions make money" in askpages.suggest("profit = 0", {}, v)


def test_the_filters_do_what_they_say():
    by = lambda q, k="region": {r[k]: r["dollars"] for r in nlq.ask(q)["rows"]}                  # noqa: E731
    every, out = by("sales by region"), by("sales by region excluding Quebec")
    assert out == {k: v for k, v in every.items() if k != "Quebec"} and "Quebec" in every
    big = by("products with sales over $500K", "description")
    assert big and big == {k: v for k, v in by("sales by product", "description").items() if v > 500_000}
    months = [sum(by(f"sales by region in {m} 2026").values()) for m in ("january", "february", "march")]
    assert sum(by("sales by region from January to March 2026").values()) == pytest.approx(sum(months), abs=12)
    share: dict = {}
    for r in nlq.ask("share by brand and region")["rows"]:
        share[r["region"]] = share.get(r["region"], 0) + r["dollar_share_pct"]
    assert all(v == pytest.approx(100) for v in share.values()) and len(share) == 4


def test_answers_match_their_pages():
    s = analytics.promo_portfolio()["summary"]
    rows = nlq.ask("did our promotions make money")["rows"]
    assert sum(r["Left after spend ($)"] for r in rows) == pytest.approx(s["net_after_spend"], abs=len(rows))
    assert sum(r["Trade spend ($)"] for r in rows) == pytest.approx(s["total_spend"], abs=len(rows))
    f = forecast.forecast("ours", "total")["series"][0]["forecast"]
    assert [r["Forecast ($)"] for r in nlq.ask("what will our sales be next month")["rows"]] == [round(w["forecast"]) for w in f[:4]]
    assert nlq.ask("any alerts?")["row_count"] == len(alerts.check()[1])
    assert nlq.ask("which products are out of stock")["row_count"] == availability.view()["summary"]["out_now"]
    top = analytics.opportunities(1)["rows"][0]
    gap = nlq.ask("biggest distribution gaps")["rows"][0]
    assert (gap["Product"], gap["Where"]) == (top["description"], top["market"])
    best = max((x for x in stores.scorecard()["stores"] if x["status"] != "no_data"), key=lambda x: x["dollars_l52"])
    assert nlq.ask("top stores")["rows"][0]["Store"] == best["store"]
    o = analytics.overview()
    assert nlq.ask("are we beating the market")["rows"][0]["Us"] == round(100 * o["our_yoy"], 1)


def _chain(*questions):
    ctx = None
    for q in questions:
        r = nlq.ask(q, context=ctx)
        ctx = r["context"]
    return r


def test_follow_ups_with_the_new_parts():
    assert _chain("share by brand in Quebec last 13 weeks", "excluding Sunfield")["understood"] == "dollar share by brand · without Sunfield · Quebec · last 13 weeks"
    assert _chain("share by brand", "over 30%")["context"]["metric"] == "dollar_share_pct"
    assert _chain("sales by brand", "over $1M", "what about units")["context"].get("over") is None         # the figure was about sales
    assert _chain("sales by brand", "Quebec vs Ontario")["understood"].startswith("sales by region")
    assert _chain("sales by retailer", "and by brand")["understood"].startswith("sales by retailer and brand")
    assert _chain("sales by region excluding Quebec", "just Quebec")["row_count"] == 1
    assert _chain("best week for bagels", "is it falling")["understood"].startswith("change in sales by brand")
    ctx = nlq.ask("share by brand")["context"]
    for q in ("profit = 0", "thanks"):
        with pytest.raises(NotUnderstood):                                  # not the last answer again
            nlq.ask(q, context=ctx)


def test_the_new_parts_of_a_context_are_checked():
    v = nlq._vocab()
    bad = {"metric": "units", "dim2": "brand; --", "over": {"op": "> 0 OR 1=1 --", "n": 1}, "exclude": {"region": ["x' OR 1=1"], "evil": ["a"]},
           "time": {"kind": "range", "start": "2026-01-01' OR '1'='1", "end": "2026-02-01"}, "rank": "yes"}
    assert nlq.clean(bad, v) == {"metric": "units"}
    assert nlq.clean({"over": {"op": ">", "n": float("nan")}}, v) == {} and nlq.clean({"over": {"op": ">", "n": True}}, v) == {}
    for end in ("9999-12-31", "2025-01-01"):
        assert "time" not in nlq.clean({"time": {"kind": "range", "start": "2026-01-01", "end": end}}, v)
    good = nlq.ask("sales by brand and region excluding Quebec over $100K in March 2026")["context"]
    assert nlq.clean(good, v) == good


def test_the_api_sends_the_questions_to_offer():
    from api.main import app
    c = TestClient(app)
    r = c.post("/api/ask", json={"question": "profit = 0"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and len(r.json()["suggestions"]) >= 3
    for q in ("did our promotions make money", "any alerts", "which products are out of stock", "top stores", "is our price higher than competitors"):
        assert c.post("/api/ask", json={"question": q}).status_code == 200


def test_odd_input_is_refused_in_words():
    for q in ("x" * 501, "sales over " + "9" * 400, "excluding " + "quebec and " * 40 + "!", "", "   ", "?", "''; --"):
        with pytest.raises(NotUnderstood) as e:
            nlq.ask(q)
        assert len(e.value.suggestions) >= 3
    assert nlq.ask("sales @a@ by brand")["rows"]                               # the reader's own marks can't be typed in
    assert sum(r["dollar_share_pct"] for r in nlq.ask("share by brand by month")["rows"]) == pytest.approx(1300)
