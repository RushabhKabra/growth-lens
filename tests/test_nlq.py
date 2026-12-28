import pytest

from growthlens import analytics, nlq


@pytest.mark.parametrize("sql", [
    "DROP TABLE v_sales", "SELECT 1; DELETE FROM v_sales", "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM secrets", "COPY v_sales TO 'x.csv'", "INSTALL httpfs",
    "SELECT * FROM 'data/raw/syndicated_market.csv'",           # Council 3: quoted path bypass
    "SELECT * FROM v_sales JOIN 'data/raw/pos_store_weekly.csv' USING (upc)",
    "SELECT * FROM read_text('/etc/passwd')", "SELECT * FROM sniff_csv('x.csv')",
])
def test_guard_blocks(sql):
    with pytest.raises(nlq.UnsafeSQL):
        nlq.guard(sql)


def test_guard_allows_cte():
    nlq.guard("WITH x AS (SELECT brand FROM v_sales) SELECT * FROM x")


def test_rule_based_share_question():
    r = nlq.ask("share by brand in Quebec last 13 weeks")
    assert "region IN ('Quebec')" in r["sql"]
    assert abs(sum(row["dollar_share_pct"] for row in r["rows"]) - 100) < 1e-6


def test_top_n_products():
    r = nlq.ask("top 5 products by sales for our brands")
    assert r["row_count"] == 5 and "is_ours" in r["sql"]


def test_unknown_question_explains():
    with pytest.raises(ValueError):
        nlq.ask("tell me a joke")


def test_sandbox_blocks_files_even_if_the_guard_misses():
    con = nlq.sandboxed_connection()
    try:
        assert con.execute("SELECT count(*) FROM v_sales").fetchone()[0] > 0
        with pytest.raises(Exception, match="(?i)permission|disabled"):
            con.execute("SELECT * FROM 'data/raw/syndicated_market.csv'")
        with pytest.raises(Exception):
            con.execute("SET enable_external_access = true")
    finally:
        con.close()


def test_ask_endpoint_refuses_quoted_path():
    with pytest.raises(nlq.UnsafeSQL):
        nlq.ask("x", "SELECT * FROM 'data/raw/syndicated_market.csv'")


def _chain(*questions):
    ctx, out = None, []
    for q in questions:
        r = nlq.ask(q, context=ctx)
        ctx = r["context"]
        out.append(r)
    return out


def test_follow_up_changes_only_what_it_mentions():
    first, region, units, retailer = _chain("share by brand in Quebec last 13 weeks", "now just Ontario",
                                            "what about units", "by retailer")
    assert not first["follow_up"] and region["follow_up"]
    assert "region IN ('Ontario')" in region["sql"] and "Quebec" not in region["sql"]
    assert "dollar_share_pct" in region["sql"] and "INTERVAL 91 DAY" in region["sql"]   # kept from the first question
    assert "sum(units) AS units" in units["sql"] and "region IN ('Ontario')" in units["sql"]
    assert retailer["sql"].startswith("SELECT banner") and retailer["understood"] == "units by retailer · Ontario · last 13 weeks"


def test_follow_up_scope_add_and_clear():
    _, ours, both, every = _chain("units by retailer in Ontario", "only our brands", "also Quebec", "all regions")
    assert "is_ours" in ours["sql"]
    assert "region IN ('Ontario', 'Quebec')" in both["sql"]
    assert "region IN" not in every["sql"] and "is_ours" in every["sql"]


def test_a_full_new_question_starts_over():
    _, fresh = _chain("share by brand in Quebec last 13 weeks", "top 5 products by sales for our brands")
    assert not fresh["follow_up"] and "Quebec" not in fresh["sql"] and fresh["row_count"] == 5


def test_fresh_questions_unchanged_by_follow_up_support():
    sql, how = nlq.build(nlq.parse("share by brand in Quebec last 13 weeks"))
    assert how == "Rule-based translation: dollar_share_pct by brand, last 13 weeks"
    assert sql == ("SELECT brand, 100 * sum(dollars) / sum(sum(dollars)) OVER () AS dollar_share_pct\nFROM v_sales\n"
                   "WHERE region IN ('Quebec') AND week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL 91 DAY\n"
                   "GROUP BY brand\nORDER BY dollar_share_pct DESC")


def test_context_from_the_browser_is_cleaned():
    vocab = {"brand": ["Sunfield"], "segment": [], "banner": [], "region": ["Quebec"]}
    bad = {"metric": "1; DROP TABLE v_sales", "dim": "brand; --", "filters": {"region": ["Quebec", "x' OR 1=1 --"], "evil": ["a"]},
           "ours": "yes", "time": {"kind": "weeks", "n": "13 DAY; --"}, "top": 10_000}
    assert nlq.clean(bad, vocab) == {"filters": {"region": ["Quebec"]}}
    assert nlq.clean("not a dict", vocab) == {}


def test_follow_up_without_a_previous_question_explains():
    with pytest.raises(ValueError):
        nlq.ask("now just Quebec")


def test_losing_and_growing_ask_for_the_change_and_match_home():
    r = nlq.ask("which retailer is losing the most of our sales?")
    assert r["understood"] == "change in sales by retailer · our brands · latest 52 weeks against a year earlier, biggest falls first"
    home = {b["name"]: b["yoy_pct"] for b in analytics.sales(dim="banner", scope="ours")["by"]}
    assert {x["banner"]: x["change_pct"] for x in r["rows"]} == {k: pytest.approx(100 * v, abs=0.06) for k, v in home.items()}
    assert [x["change"] for x in r["rows"]] == sorted(x["change"] for x in r["rows"])
    up = nlq.ask("which products are growing")["rows"]                 # sales, when no measure is named
    assert up[0]["change"] == max(x["change"] for x in up)


def test_who_is_taking_share_from_us_matches_home():
    r = nlq.ask("who is taking share from us?")
    home = {b["brand"]: b["share_chg_pts"] for b in analytics.share()["change"]}
    assert {x["brand"]: x["change"] for x in r["rows"]} == {k: pytest.approx(v, abs=0.01) for k, v in home.items()}


def test_our_share_is_of_everything_sold_not_of_our_own_brands():
    everyone = {x["brand"]: x["dollar_share_pct"] for x in nlq.ask("share by brand")["rows"]}
    ours = {x["brand"]: x["dollar_share_pct"] for x in nlq.ask("what is our share?")["rows"]}
    assert 0 < len(ours) < len(everyone) and ours == {k: pytest.approx(everyone[k]) for k in ours}
    for x in nlq.ask("our share by retailer")["rows"]:
        there = nlq.ask(f"share by brand at {x['banner']}")["rows"]
        assert x["dollar_share_pct"] == pytest.approx(sum(b["dollar_share_pct"] for b in there if b["brand"] in ours))


def test_change_follows_on_and_says_what_it_cannot_do():
    a, b = _chain("which retailer is losing our sales", "last 4 weeks")
    assert b["follow_up"] and "change in sales by retailer · our brands · last 4 weeks" in b["understood"]
    assert "change" not in nlq.parse("sales in the fall by brand") and "change" not in nlq.parse("share by brand")
    assert nlq.ask("weekly sales drop for our brands")["understood"].startswith("change in sales by brand")
    assert "change" not in nlq.clean({"change": "1; DROP TABLE v_sales"}, nlq._vocab())
    with pytest.raises(ValueError, match="52 weeks"):
        nlq.ask("which brand is losing units last 60 weeks")
