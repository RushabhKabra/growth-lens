import pytest

from growthlens import nlq


@pytest.mark.parametrize("sql", [
    "DROP TABLE v_sales", "SELECT 1; DELETE FROM v_sales", "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM secrets", "COPY v_sales TO 'x.csv'", "INSTALL httpfs",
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
