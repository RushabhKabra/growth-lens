import pytest

from growthlens import nlq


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
