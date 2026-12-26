"""The MCP server: read-only tools that return the app's numbers, guarded SQL, errors, audit, stdio start."""
import json
import os
import sys

import anyio
import numpy as np
import pandas as pd
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from growthlens import alerts, assortment, audit, config, state
from growthlens.mcp_server import _plain, server

EXPECTED = {"filters", "overview", "sales", "market_share", "forecast_sales", "alerts_firing", "distribution_gaps",
            "assortment_review", "availability_view", "store_scorecard", "store_detail", "ask", "schema", "run_sql"}


def call(name, **args):
    res = anyio.run(server.call_tool, name, args)
    text = res.content[0].text
    return text if name == "schema" else json.loads(text)


def test_every_tool_is_listed_and_read_only():
    tools = anyio.run(server.list_tools)
    assert {t.name for t in tools} == EXPECTED
    for t in tools:
        a = t.annotations
        assert a.read_only_hint and not a.destructive_hint and not a.open_world_hint, t.name
        assert t.description, t.name


def test_tools_return_the_apps_numbers():
    assert call("filters")["our_brands"] == ["Hearthstone", "Maple Hearth"]
    r = call("assortment_review", retailer="ValuMax")
    direct = assortment.review("ValuMax")
    assert r["summary"]["at_risk"] == direct["summary"]["at_risk"]
    assert r["summary"]["cost_if_all_cut"] == pytest.approx(direct["summary"]["cost_if_all_cut"], abs=0.01)
    assert len(call("store_scorecard", retailer="Northway Grocers", region="West")["stores"]) == 24
    assert call("alerts_firing")["latest_week"] == alerts.check()[0]


def test_run_sql_reads_and_caps_rows():
    r = call("run_sql", sql="select upc, week_ending, dollars from v_sales")
    assert len(r["rows"]) == 200 and r["truncated"] is True
    r = call("run_sql", sql="select banner, sum(dollars) d from v_sales where l52_bucket = 'L52' group by 1")
    assert len(r["rows"]) == 4 and r["truncated"] is False
    assert "fact_pos" in call("schema")


@pytest.mark.parametrize("sql", [
    "drop table fact_pos",
    "select 1; delete from fact_pos",
    "select * from read_csv('/etc/passwd')",
    "select * from '/etc/passwd'",
    "attach 'x.db' as x",
    "select * from secrets_table",
])
def test_run_sql_refuses_anything_but_a_select_on_named_tables(sql):
    with pytest.raises(ToolError):
        anyio.run(server.call_tool, "run_sql", {"sql": sql})


def test_bad_names_come_back_as_errors():
    with pytest.raises(ToolError, match="Unknown store 'NOPE'"):
        anyio.run(server.call_tool, "store_detail", {"store": "NOPE"})
    with pytest.raises(ToolError, match="No sales for"):
        anyio.run(server.call_tool, "assortment_review", {"retailer": "Nope Mart"})


def test_results_are_json_safe():
    out = _plain({"a": np.int64(3), "b": np.float64(1 / 3), "c": float("nan"), "d": pd.Timestamp("2026-12-12"),
                  "e": pd.DataFrame({"x": [1.234567]}), "f": (np.bool_(True),)})
    assert out == {"a": 3, "b": 0.3333, "c": None, "d": "2026-12-12", "e": [{"x": 1.2346}], "f": [True]}
    json.dumps(out)


def test_calls_are_audited_and_nothing_is_written():
    watched = [p for p in (config.DB_PATH,) if p.exists()]
    register = state.get("alerts")
    before = {p: p.stat().st_mtime for p in watched}
    call("filters")
    call("alerts_firing")
    call("run_sql", sql="select count(*) n from dim_store")
    assert {p: p.stat().st_mtime for p in watched} == before and state.get("alerts") == register
    recent = [e["action"] for e in audit.recent(5) if e["actor"] == "mcp"]
    assert {"mcp_run_sql", "mcp_alerts_firing", "mcp_filters"} <= set(recent)


def test_starts_over_stdio_for_a_real_client():
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def go():
        # The client passes on only a few variables, so hand over the test data settings (conftest.py);
        # without them the server opens the real database, which a clean checkout doesn't have.
        env = {k: v for k, v in os.environ.items() if k.startswith("GL_")}
        p = StdioServerParameters(command=sys.executable, args=["-m", "growthlens.mcp_server"], cwd=str(config.ROOT), env=env)
        async with stdio_client(p) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                res = await s.call_tool("run_sql", {"sql": "select count(*) n from dim_store"})
                return names, json.loads(res.content[0].text)
    names, r = anyio.run(go)
    assert names == EXPECTED and r["rows"] == [{"n": 114}]
