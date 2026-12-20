"""Ask in plain English (feature J).

A question becomes ONE read-only SELECT over the DuckDB model. Two translators:

1. Rule-based (default, no API key, deterministic): matches the metric, the
   breakdown, filters and the time window from keywords. Covers the questions an
   analyst asks every week; says so when it can't.
2. LLM (optional): if ANTHROPIC_API_KEY is set, Claude writes the SQL from the
   schema below. Its output goes through the same guard.

Whatever writes the SQL, these guards apply:
- one statement, starting with SELECT or WITH, no write/admin keywords;
- only known tables and views; no quoted file paths or table functions after FROM/JOIN;
- it runs on a sandboxed connection: an in-memory DuckDB that attaches the model
  READ_ONLY, then turns off all file-system access and locks its settings, so even
  SQL that slips past the text checks cannot read files (Council 3 found a quoted
  path did: SELECT * FROM 'data/raw/x.csv');
- results are capped at 500 rows.
"""
from __future__ import annotations

import os
import re

import duckdb
import pandas as pd

from . import config
from .analytics import _records

ALLOWED_TABLES = {"v_sales", "dim_product", "dim_market", "dim_week", "dim_store", "fact_market_sales",
                  "fact_pos", "fact_shipments", "fact_panel", "fact_switching", "dq_issues", "recon_weekly"}
FORBIDDEN = r"\b(insert|update|delete|drop|alter|create|attach|detach|copy|export|import|pragma|install|load|call|set|reset|use|checkpoint|vacuum|replace|grant|truncate|read_\w+|parquet_scan|csv_scan|sniff_csv|glob|httpfs|sqlite_scan|postgres_scan)\b"

SCHEMA_DOC = """v_sales(week_ending DATE, year, week_of_year, period_4wk, l52_bucket ['L52','P52'], market, banner,
region, upc, description, brand, manufacturer, segment, category, is_ours BOOL, is_private_label BOOL,
dollars, units, avg_price, base_price, acv, on_promo BOOL)  -- syndicated weekly sales, one row per UPC x market x week
fact_pos(week_ending, banner, region, store, upc, units, dollars, outlier_replaced)
fact_shipments(week_ending, customer, banner, region, sku, upc, cases, units, net_dollars)
fact_panel(brand, region, period, period_end, penetration_pct, buy_rate, trips_per_buyer, spend_per_trip, buyers_000)
fact_switching(region, comparison, from_brand, to_brand, share_pct)
dq_issues(check_name, source, severity, entity, week_ending, detail, rows_affected, action)"""


class UnsafeSQL(ValueError):
    pass


def guard(sql: str) -> str:
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        raise UnsafeSQL("Only one statement is allowed.")
    if not re.match(r"(?is)^\s*(select|with)\b", s):
        raise UnsafeSQL("Only SELECT queries are allowed.")
    if re.search(FORBIDDEN, s, re.I):
        raise UnsafeSQL("The query uses a keyword that could change data or read files.")
    if re.search(r"""(?i)\b(from|join)\s*['"`]""", s) or re.search(r"""(?i)\b(from|join)\s+\w+\s*\(""", s):
        raise UnsafeSQL("Only named tables can follow FROM or JOIN; file paths and table functions are blocked.")
    cte = {m.lower() for m in re.findall(r"(?i)\b(\w+)\s+as\s*\(", s)}
    tables = {t.lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([a-z_][\w]*)", s)}
    unknown = tables - ALLOWED_TABLES - cte
    if unknown:
        raise UnsafeSQL(f"Unknown table(s): {', '.join(sorted(unknown))}")
    return s


def sandboxed_connection() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the model attached read-only, no file access, settings locked."""
    con = duckdb.connect(":memory:")
    path = str(config.DB_PATH).replace("'", "''")
    con.execute(f"ATTACH '{path}' AS gl (READ_ONLY)")
    con.execute("USE gl")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def _lit(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def _vocab() -> dict:
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    try:
        get = lambda sql: [r[0] for r in con.execute(sql).fetchall()]
        return {"brand": get("SELECT DISTINCT brand FROM dim_product"),
                "segment": get("SELECT DISTINCT segment FROM dim_product"),
                "banner": get("SELECT DISTINCT banner FROM dim_market"),
                "region": get("SELECT DISTINCT region FROM dim_market")}
    finally:
        con.close()


METRICS = [  # (keywords, sql expression, label)
    (("share",), "100 * sum(dollars) / sum(sum(dollars)) OVER ()", "dollar_share_pct"),
    (("price", "priced", "cost"), "round(sum(dollars) / nullif(sum(units), 0), 2)", "avg_price"),
    (("acv", "distribution", "distributed", "stocked"), "round(avg(acv), 1)", "avg_pct_acv"),
    (("promo", "promotion", "deal"), "count(DISTINCT week_ending) FILTER (WHERE on_promo)", "promo_weeks"),
    (("unit", "volume"), "sum(units)", "units"),
    (("sales", "dollar", "revenue", "$", "sell", "sold"), "round(sum(dollars), 0)", "dollars"),
]
DIMS = [(("brand", "brands"), "brand"), (("retailer", "banner", "banners", "retailers", "customer"), "banner"),
        (("region", "regions", "province"), "region"), (("segment", "segments", "type"), "segment"),
        (("product", "products", "upc", "item", "items", "sku"), "description"),
        (("week", "weekly", "trend"), "week_ending"), (("month", "period"), "period_4wk")]


def rule_based(question: str) -> tuple[str, str]:
    text = question.lower()
    vocab = _vocab()
    metric = next(((e, lbl) for kws, e, lbl in METRICS if any(k in text for k in kws)), None)
    if metric is None:
        raise ValueError("I can answer questions about sales, units, share, price, %ACV or promo weeks. "
                         "Try: 'share by brand in Quebec last 13 weeks'.")
    expr, label = metric
    by = re.search(r"\b(?:by|per|each|which|what|top(?:\s+\d+)?)\s+(\w+)", text)
    dim = None
    for kws, col in DIMS:
        if by and by.group(1) in kws:
            dim = col
    if dim is None:
        dim = next((col for kws, col in DIMS if any(re.search(rf"\b{k}\b", text) for k in kws)), "brand")

    where, notes = [], []
    for field, values in vocab.items():
        hits = [v for v in values if v.lower() in text]
        if hits and field != dim:
            where.append(f"{field} IN ({', '.join(_lit(h) for h in hits)})")
    if re.search(r"\b(our|we|us|maple hearth bakeries)\b", text):
        where.append("is_ours")
    if "private label" in text or "store brand" in text:
        where.append("is_private_label")

    m = re.search(r"(?:last|latest|past)\s+(\d+)\s+weeks?", text)
    if m:
        n = int(m.group(1))
        where.append(f"week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL {7 * n} DAY")
        notes.append(f"last {n} weeks")
    elif re.search(r"\b(latest|last|this) week\b", text):
        where.append("week_ending = (SELECT max(week_ending) FROM v_sales)")
        notes.append("latest week")
    elif y := re.search(r"\b(2025|2026)\b", text):
        where.append(f"year = {y.group(1)}")
        notes.append(y.group(1))
    elif dim != "week_ending":
        where.append("l52_bucket = 'L52'")
        notes.append("latest 52 weeks (default)")

    top = re.search(r"\btop\s+(\d+)", text)
    order = f"{dim}" if dim in ("week_ending", "period_4wk") else f"{label} DESC"
    sql = (f"SELECT {dim}, {expr} AS {label}\nFROM v_sales\n"
           + (f"WHERE {' AND '.join(where)}\n" if where else "")
           + f"GROUP BY {dim}\nORDER BY {order}"
           + (f"\nLIMIT {int(top.group(1))}" if top else ""))
    return sql, f"Rule-based translation: {label} by {dim}" + (f", {', '.join(notes)}" if notes else "")


def llm(question: str) -> tuple[str, str]:
    import httpx
    key = os.environ["ANTHROPIC_API_KEY"]
    prompt = (f"Write ONE DuckDB SELECT query answering the question. Use only these tables:\n{SCHEMA_DOC}\n"
              "Return only SQL, no explanation, no code fences.\nQuestion: " + question)
    r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30,
                   headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                   json={"model": os.getenv("GL_LLM_MODEL", "claude-sonnet-5-5"), "max_tokens": 600,
                         "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    sql = r.json()["content"][0]["text"].strip().strip("`").removeprefix("sql").strip()
    return sql, "LLM translation (checked by the read-only guard)"


def ask(question: str, sql_override: str | None = None) -> dict:
    if sql_override:
        sql, how = sql_override, "SQL edited by the user"
    elif os.getenv("ANTHROPIC_API_KEY") and os.getenv("GL_NLQ_MODE", "rules") == "llm":
        sql, how = llm(question)
    else:
        sql, how = rule_based(question)
    safe = guard(sql)
    con = sandboxed_connection()
    try:
        df: pd.DataFrame = con.execute(f"SELECT * FROM ({safe}) LIMIT 500").df()
    finally:
        con.close()
    return {"question": question, "sql": safe, "how": how, "columns": list(df.columns),
            "rows": _records(df), "row_count": len(df)}
