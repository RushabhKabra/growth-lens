"""Growth Lens as an MCP server: lets Claude (Claude Code, Claude Desktop, any MCP client) read the
same numbers the app shows.

Read-only by design:
  * every tool calls an existing read function; none writes data, rules, tags or the alert register
    (alerts.check() evaluates rules without touching the register)
  * free-form SQL goes through the Assistant's guard (one SELECT, named tables only) and runs on an
    in-memory DuckDB with the model attached READ_ONLY and file access switched off
  * each call is written to the audit log as "mcp_<tool>" with actor "mcp"

Run:   .venv/bin/python -m growthlens.mcp_server         (stdio; .mcp.json starts it for Claude Code)
Why: Crisp's MCP server and NIQ's AI connector; replica/features.csv "Connector for Claude and other AI tools".
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime

import numpy as np
import pandas as pd
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import alerts, analytics, assortment, audit, availability, company, config, forecast, nlq, stores

SQL_ROWS = 200

def _about() -> str:
    """Who the data belongs to, for Claude. Names come from the model when there is one."""
    s = company.settings()
    head = (f"Growth Lens is {s['name']}' sales analytics for packaged bread in Canada (synthetic demo data). " if config.IS_DEMO
            else f"Growth Lens is sales analytics for {s['name']}. The figures are confidential to that company. ")
    try:
        f = analytics.filters()
    except Exception:                                  # no model yet, or another program is rebuilding it
        return head
    ours = f["company"]["our_brands"]
    others = [b for b in f["brands"] if b not in ours]
    return (head + f"Our brands are {_and(ours)}; competitors are {_and(others[:12])}. Retailers: {', '.join(f['banners'][:12])}. ")


def _and(xs: list[str]) -> str:
    return " and ".join([", ".join(xs[:-1]), xs[-1]]) if len(xs) > 1 else "".join(xs)


server = MCPServer(
    name="growth-lens",
    title="Growth Lens",
    instructions=(
        _about() + "Start with `filters` for valid names. "
        "Prefer the named tools; use `run_sql` (read `schema` first) only when none fits. "
        "Say which tool and period a number comes from. Dollar figures are retail sales unless a tool says otherwise."
    ),
)
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _plain(x):
    """JSON-safe: numpy scalars to Python, NaN/inf to None, dates to ISO strings, frames to records."""
    if isinstance(x, pd.DataFrame):
        return _plain(x.to_dict("records"))
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [_plain(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float):
        return round(x, 4) if math.isfinite(x) else None
    if isinstance(x, (pd.Timestamp, datetime, date)):
        return x.isoformat()[:10]
    if x is pd.NaT:
        return None
    return x


def _call(tool: str, fn, **args):
    audit.log(f"mcp_{tool}", "mcp", **args)
    try:
        return _plain(fn())
    except (ValueError, KeyError) as e:     # bad names and refused SQL: an error result Claude can act on
        raise ToolError(str(e.args[0]) if e.args else str(e)) from None


@server.tool(annotations=READ)
def filters() -> dict:
    """Valid names: brands, our brands, segments, retailers (banners), markets, regions, product tags and the latest data week."""
    return _call("filters", analytics.filters)


@server.tool(annotations=READ)
def overview() -> dict:
    """Headline KPIs for our brands: latest 52 weeks sales and change, share, and what moved."""
    return _call("overview", analytics.overview)


@server.tool(annotations=READ)
def sales(dim: str = "brand", scope: str = "ours", brand: str = "All", tag: str = "All") -> dict:
    """Sales for the latest 52 weeks vs the prior 52, broken down by dim (brand, segment, banner, region, market,
    product or attribute). scope is 'ours' or 'category'. brand and tag (a product tag from `filters`) narrow it."""
    return _call("sales", lambda: analytics.sales(dim, scope, brand, tag), dim=dim, scope=scope, brand=brand, tag=tag)


@server.tool(annotations=READ)
def market_share(segment: str = "All", region: str = "All", tag: str = "All") -> dict:
    """Dollar share by brand over time and its change, for a segment, region and product tag."""
    return _call("market_share", lambda: analytics.share(segment, region, tag), segment=segment, region=region, tag=tag)


@server.tool(annotations=READ)
def forecast_sales(scope: str = "ours", by: str = "total", tag: str = "All") -> dict:
    """13-week sales forecast with 80% ranges set from a backtest. by is total, banner, region or segment;
    tag (a product tag from `filters`) forecasts only its products."""
    return _call("forecast_sales", lambda: forecast.forecast(scope, by, attr=tag), scope=scope, by=by, tag=tag)


@server.tool(annotations=READ)
def alerts_firing() -> dict:
    """KPI alerts that fire on the latest data (sales drops, promotions losing money, out-of-stock losses)."""
    def run():
        latest, firing = alerts.check()
        return {"latest_week": latest, "firing": firing}
    return _call("alerts_firing", run)


@server.tool(annotations=READ)
def distribution_gaps(limit: int = 15) -> dict:
    """Where our items are under-distributed, ranked by the yearly sales a full listing would add."""
    def run():
        company.need("distribution", "The distribution gap list")
        return analytics.opportunities(max(1, min(limit, 50)))
    return _call("distribution_gaps", run, limit=limit)


@server.tool(annotations=READ)
def assortment_review(retailer: str, tag: str = "All") -> dict:
    """Which of our items a retailer may cut (bottom quarter by sales per point of distribution), what each cut
    would cost us after what our other items keep, the item to offer, and weak competitor items to argue against.
    tag shows only that product tag's items (ranks stay against the whole shelf)."""
    return _call("assortment_review", lambda: assortment.review(retailer, tag), retailer=retailer, tag=tag)


@server.tool(annotations=READ)
def availability_view(retailer: str = "All", tag: str = "All") -> dict:
    """Possible out-of-stocks from store POS: what is out now, sales lost, repeat problems. Only retailers that send
    store POS. tag limits it to one product tag's items."""
    return _call("availability_view", lambda: availability.view(retailer, tag), retailer=retailer, tag=tag)


@server.tool(annotations=READ)
def store_scorecard(retailer: str = "All", region: str = "All") -> dict:
    """Every store of the retailers that send store POS: our sales, like-for-like change, size index (100 = sells
    what its size predicts), rank in region, items carried, out-of-stocks."""
    return _call("store_scorecard", lambda: stores.scorecard(retailer, region), retailer=retailer, region=region)


@server.tool(annotations=READ)
def store_detail(store: str) -> dict:
    """One store: reasons it does as it does, weekly trend, items carried and listing gaps, out-of-stocks."""
    return _call("store_detail", lambda: stores.detail(store), store=store)


@server.tool(annotations=READ)
def ask(question: str) -> dict:
    """Ask a question in plain English, like the app's Assistant ('top 5 brands in Quebec last 13 weeks').
    Returns the SQL it ran and the rows."""
    return _call("ask", lambda: nlq.ask(question), question=question)


@server.tool(annotations=READ)
def schema() -> str:
    """Tables and columns `run_sql` may read."""
    audit.log("mcp_schema", "mcp")
    return nlq.SCHEMA_DOC


@server.tool(annotations=READ)
def run_sql(sql: str) -> dict:
    """Run one read-only SELECT (DuckDB SQL) on the tables in `schema`. At most 200 rows come back.
    Writes, file access, settings and unknown tables are refused."""
    def run():
        safe = nlq.guard(sql)
        con = nlq.sandboxed_connection()
        try:
            df = con.execute(f"SELECT * FROM ({safe}) LIMIT {SQL_ROWS + 1}").df()
        finally:
            con.close()
        return {"sql": safe, "columns": list(df.columns), "rows": df.head(SQL_ROWS),
                "truncated": len(df) > SQL_ROWS}
    return _call("run_sql", run, sql=sql)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
