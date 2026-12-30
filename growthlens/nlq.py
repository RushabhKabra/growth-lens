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
import threading
from datetime import date, timedelta

import duckdb
import pandas as pd

from . import attributes, company, db
from .analytics import _records

ALLOWED_TABLES = {"v_sales", "v_sales_lfl", "dim_product", "dim_market", "dim_week", "dim_store", "fact_market_sales",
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


class NotUnderstood(ValueError):
    """The question can't be answered as asked. `suggestions` are questions that can."""
    def __init__(self, message: str, suggestions: list[str] | None = None):
        self.message, self.suggestions = message, suggestions or []
        super().__init__(message + (" Try: " + ", ".join(f"'{q}'" for q in self.suggestions) if self.suggestions else ""))


class TooSlow(ValueError):
    pass


class Busy(ValueError):
    pass


# The guard decides what a query may read. These decide how much of the server it may use: a join of a big table to
# itself is allowed, and would otherwise run for hours.
MAX_SECONDS = float(os.getenv("GL_ASK_SECONDS") or 10)
MAX_AT_ONCE = 2
MEMORY_MB = 512                              # GL_DB_MEMORY_MB, if set, is used instead
_SLOTS = threading.BoundedSemaphore(MAX_AT_ONCE)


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
    con = db.limit(duckdb.connect(":memory:"))
    path = str(db.model()).replace("'", "''")
    con.execute(f"ATTACH '{path}' AS gl (READ_ONLY)")
    con.execute("USE gl")
    if not os.getenv("GL_DB_MEMORY_MB"):
        con.execute(f"SET memory_limit = '{MEMORY_MB}MB'")
    con.execute("SET temp_directory = ''")             # out of memory is an error, not a full disk
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def run_limited(safe_sql: str, rows: int) -> pd.DataFrame:
    """Run a query that passed guard(), within the limits above."""
    if not _SLOTS.acquire(timeout=2):
        raise Busy("Other questions are still running. Try again in a moment")
    try:
        con = sandboxed_connection()
        stop = threading.Timer(MAX_SECONDS, con.interrupt)
        stop.start()
        try:
            return con.execute(f"SELECT * FROM ({safe_sql}) LIMIT {int(rows)}").df()
        except duckdb.InterruptException:
            raise TooSlow(f"Stopped after {MAX_SECONDS:g} seconds. Ask for fewer weeks or products, or check that "
                          "each joined table has a matching condition") from None
        except duckdb.OutOfMemoryException:
            raise TooSlow("Stopped because it needed too much memory. Ask for fewer weeks or products") from None
        finally:
            stop.cancel()
            stop.join()                      # so it can't fire on a closed connection
            con.close()
    finally:
        _SLOTS.release()


# Words that are part of how a question is asked, not of what it asks for.
PLAIN_WORDS = set("""a an the of in at on for by per each to and or with from as is are was were be been do does did has have had what which who whose where how when
    much many me my our we us i it its this that these those show tell give list get can could you please there their them they
    total totals overall all every any most more less highest best biggest largest greatest main leading top bottom sell sells sold selling seller sellers buy bought
    sale value amount number money revenue compare compared comparison versus vs against last latest past recent previous ago earlier before year now just only about same
    instead also plus add then make split break out up over time file data dataset fastest fast going change changed changes difference doing perform performing performance
    go went come came trends worth made during since expensive cheap not
    day days weeks months quarter quarters years""".split())


def _lit(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def _vocab() -> dict:
    with db.connect(read_only=True) as con:
        get = lambda sql: [r[0] for r in con.execute(sql).fetchall()]
        return {"brand": get("SELECT DISTINCT brand FROM dim_product"),
                "segment": get("SELECT DISTINCT segment FROM dim_product"),
                "banner": get("SELECT DISTINCT banner FROM dim_market"),
                "region": get("SELECT DISTINCT region FROM dim_market"),
                "tag": attributes.names(),
                "year": [int(y) for y in get("SELECT DISTINCT year FROM dim_week ORDER BY 1")],
                "weeks": con.execute("SELECT min(week_ending), max(week_ending) FROM v_sales").fetchone()}


METRICS = [  # (keywords, sql expression, label)
    (("share",), "100 * sum(dollars) / sum(sum(dollars)) OVER ()", "dollar_share_pct"),
    (("price", "priced", "cost"), "round(sum(dollars) / nullif(sum(units), 0), 2)", "avg_price"),
    (("acv", "distribution", "distributed", "stocked"), "round(avg(acv), 1)", "avg_pct_acv"),
    (("promo", "promotion", "deal"), "count(DISTINCT week_ending) FILTER (WHERE on_promo)", "promo_weeks"),
    ((), "100 * sum(dollars) FILTER (WHERE on_promo) / sum(dollars)", "promo_share_pct"),      # read by askread
    (("unit", "volume"), "sum(units)", "units"),
    (("sales", "dollar", "revenue", "$", "sell", "sold"), "round(sum(dollars), 0)", "dollars"),
]
DIMS = [(("brand", "brands"), "brand"), (("retailer", "banner", "banners", "retailers", "customer"), "banner"),
        (("region", "regions", "province"), "region"), (("segment", "segments", "type"), "segment"),
        (("product", "products", "upc", "item", "items", "sku"), "description"),
        (("week", "weekly", "trend"), "week_ending"), (("month", "period"), "period_4wk")]


LABEL_WORDS = {"dollar_share_pct": "dollar share", "avg_price": "average price", "avg_pct_acv": "%ACV",
               "promo_weeks": "promo weeks", "units": "units", "dollars": "sales", "promo_share_pct": "share of sales on promotion"}
DIM_WORDS = {"brand": "brand", "banner": "retailer", "region": "region", "segment": "segment",
             "description": "product", "week_ending": "week", "period_4wk": "4-week period", "month": "month"}
TIME_DIMS = ("week_ending", "period_4wk", "month")
FIELDS = ("brand", "segment", "banner", "region", "tag")     # tag = a product tag (Products and tags page)
# Words that mark a reply as a follow-up to the last answer rather than a new question.
FOLLOW_UP_CUE = re.compile(r"^\s*(now|and|what about|how about|just|only|instead|same|also|but|split|break|make it|then|plus|add)\b")
CLEAR = {"brand": r"all brands|every brand|any brand", "segment": r"all segments|every segment|all products|any segment",
         "banner": r"all retailers|all banners|every retailer|any retailer", "region": r"all regions|every region|all of canada|any region|nationally|national",
         "tag": r"all tags|any tag|every tag|no tag|untagged"}


LOW = re.compile(r"\b(lowest|(?<!at )least|smallest|cheapest|fewest|bottom)\b")
# Words that ask for the change on a year ago, not the level. "In the fall" is a season.
DOWN = re.compile(r"\b(los(?:e|es|ing|t|s|ses)|declin\w*|(?<!the )(?<!last )(?<!this )fall(?:s|ing|en)?|fell|dropp?\w*|shr[iau]nk\w*|decreas\w*|down|worst)\b")
UP = re.compile(r"\b(gain\w*|gr(?:ow\w*|ew)|ris(?:e|es|ing|en)|rose|rais(?:e|es|ed|ing)|chang(?:e|es|ed|ing)|increas\w*|tak(?:e|es|ing|en) (?:our )?share|up(?! to)|yoy|year.(?:over|on).year|"
                r"(?:vs|versus|than|against|compared (?:to|with)|on) (?:last year|the year before|(?:a )?year ago|a year earlier))\b")


def _named(text: str, values: list[str]) -> list[str]:
    """Which of these names the text uses. The longest name wins, so 'Acme Gold' isn't also 'Acme'."""
    found = set()
    for v in sorted(values, key=len, reverse=True):
        if v.lower() in text:
            found.add(v)
            text = text.replace(v.lower(), "\0")
    return [v for v in values if v in found]


def _metric(text: str):
    return next((lbl for kws, _e, lbl in METRICS if any(k in text for k in kws)), None)


def parse(question: str, follow_up: bool = False, vocab: dict | None = None, dims: list = DIMS) -> dict:
    """The parts of a question: measure, breakdown, filters, brand scope, time window, top N.
    Only parts the text mentions are returned, so a follow-up can change just those.
    In a follow-up the breakdown is only taken from 'by ...' (so 'only our brands' is a filter, not a breakdown)."""
    text = question.lower()
    vocab = _vocab() if vocab is None else vocab
    slots: dict = {}
    if (m := _metric(text)) is not None:
        slots["metric"] = m
    words = text
    for v in (v for f in FIELDS for v in vocab.get(f, [])):          # a brand called 'Growing Good' isn't a question about growth
        words = words.replace(v.lower(), " ")
    if DOWN.search(words) or UP.search(words):
        slots["change"] = "down" if DOWN.search(words) else "up"
        if m is None and not follow_up:
            slots["metric"] = "dollars"
    by = re.search(r"\b(?:by|per|each|which|what|top(?:\s+\d+)?|bottom(?:\s+\d+)?)\s+(\w+)", text)
    dim = None
    for kws, col in dims:
        if by and by.group(1) in kws:
            dim = col
    if dim is None and follow_up:
        if re.search(r"\b(weekly|trend|over time|each week|by week)\b", text):
            dim = "week_ending"
        elif re.search(r"\b(monthly|by month|by period)\b", text):
            dim = "period_4wk"
    if dim is None and not follow_up:
        dim = next((col for kws, col in dims if any(re.search(rf"\b{k}\b", text) for k in kws)), None)
    if dim:
        slots["dim"] = dim

    filters = {}
    for field in FIELDS:
        hits = _named(text, vocab.get(field, []))
        if hits:
            filters[field] = hits
    if filters:
        slots["filters"] = filters
    if follow_up:
        cleared = [f for f, pat in CLEAR.items() if re.search(rf"\b({pat})\b", text)]
        if cleared:
            slots["clear"] = cleared
        if re.search(r"\b(also|plus|add|as well)\b", text):
            slots["add"] = True
    if re.search(rf"\b(our|we|us|{re.escape(company.settings()['name'].lower())})\b", re.sub(r"\bfrom (us|our brands?)\b", "", text)):
        slots["ours"] = True
    if "private label" in text or "store brand" in text:
        slots["pl"] = True
    if follow_up and re.search(r"\b(all brands|everyone|every brand|competitors|whole category|total category)\b", text):
        slots["ours"], slots["pl"] = False, False

    m = re.search(r"(?:last|latest|past)\s+(\d+)\s+weeks?", text)
    if m:
        slots["time"] = {"kind": "weeks", "n": int(m.group(1))}
    elif re.search(r"\b(latest|last|this) week\b", text):
        slots["time"] = {"kind": "latest"}
    elif (y := re.search(r"\b(20\d\d)\b", text)) and int(y.group(1)) in vocab.get("year", ()):
        slots["time"] = {"kind": "year", "y": int(y.group(1))}
    elif follow_up and re.search(r"\b(all weeks|all time|2 years|two years|whole history)\b", text):
        slots["time"] = {"kind": "all"}
    if LOW.search(text):
        slots["low"] = True
    elif follow_up and re.search(r"\b(highest|most|best|biggest|largest|top)\b", text):
        slots["low"] = False
    if top := re.search(r"\b(?:top|bottom|lowest)\s+(\d+)", text):
        slots["top"] = int(top.group(1))
    elif follow_up and re.search(r"\b(all rows|no limit|show all|everything)\b", text):
        slots["top"] = None
    return slots


def merge(previous: dict, change: dict) -> dict:
    """Apply a follow-up's parts to the previous question's parts."""
    out = {**previous, "filters": {k: list(v) for k, v in previous.get("filters", {}).items()}}
    for k in ("metric", "dim", "time", "change", "low"):
        if k in change:
            out[k] = change[k]
    if "metric" in change and change["metric"] != previous.get("metric"):
        out.pop("over", None)                                   # "over 500" was about the other measure
    if "dim" in change and change.get("add") and previous.get("metric") and change["dim"] != (previous.get("dim") or "brand"):
        out["dim"], out["dim2"] = previous.get("dim") or "brand", change["dim"]
    elif "dim" in change:
        out["dim2"], out["rank"] = change.get("dim2"), change.get("rank")
    if "over" in change:
        out["over"] = change["over"]
    if "top" in change:
        if change["top"] is None:
            out.pop("top", None)
        else:
            out["top"] = change["top"]
    out["exclude"] = dict(previous.get("exclude", {}))
    for f in change.get("clear", []):
        out["filters"].pop(f, None)
        out["exclude"].pop(f, None)
        if f == "brand":
            out["ours"], out["pl"] = False, False
    for f, vals in change.get("filters", {}).items():
        out["filters"][f] = sorted(set(out["filters"].get(f, [])) | set(vals)) if change.get("add") else vals
        out["exclude"].pop(f, None)
    for f, vals in change.get("exclude", {}).items():
        out["exclude"][f] = vals
        out["filters"][f] = [v for v in out["filters"].get(f, []) if v not in vals]
        if not out["filters"][f]:
            del out["filters"][f]
    if change.get("ours") is True:
        out["ours"], out["pl"] = True, False
    elif change.get("pl") is True:
        out["pl"], out["ours"] = True, False
    elif change.get("ours") is False:
        out["ours"], out["pl"] = False, False
    for f in ("filters", "exclude"):
        if not out[f]:
            out.pop(f)
    return {k: v for k, v in out.items() if v not in (False, None)}


def clean(context: dict | None, vocab: dict) -> dict:
    """Keep only valid parts of a context sent back by the browser (it is untrusted input)."""
    if not isinstance(context, dict):
        return {}
    out: dict = {}
    if context.get("metric") in LABEL_WORDS:
        out["metric"] = context["metric"]
    if context.get("dim") in DIM_WORDS:
        out["dim"] = context["dim"]
    if context.get("change") in ("down", "up"):
        out["change"] = context["change"]
    if context.get("dim2") in DIM_WORDS and context["dim2"] != (out.get("dim") or "brand"):
        out["dim2"] = context["dim2"]
    o = context.get("over")
    if isinstance(o, dict) and o.get("op") in (">", ">=", "<", "<=") and type(o.get("n")) in (int, float) and abs(o["n"]) < 1e15:
        out["over"] = {"op": o["op"], "n": o["n"]}
    for part in ("filters", "exclude"):
        f = context.get(part)
        if not isinstance(f, dict):
            continue
        ok = {k: [v for v in vals if v in vocab.get(k, [])] for k, vals in f.items() if k in FIELDS and isinstance(vals, list)}
        ok = {k: v for k, v in ok.items() if v}
        if ok:
            out[part] = ok
    for b in ("ours", "pl", "low", "rank"):
        if context.get(b) is True:
            out[b] = True
    t = context.get("time")
    if isinstance(t, dict):
        if t.get("kind") in ("latest", "all"):
            out["time"] = {"kind": t["kind"]}
        elif t.get("kind") == "weeks" and isinstance(t.get("n"), int) and 1 <= t["n"] <= 104:
            out["time"] = {"kind": "weeks", "n": t["n"]}
        elif t.get("kind") == "year" and t.get("y") in vocab.get("year", ()):
            out["time"] = {"kind": "year", "y": t["y"]}
        elif t.get("kind") == "range":
            try:
                start, end = date.fromisoformat(t.get("start")), date.fromisoformat(t.get("end"))
                if 2000 <= start.year <= end.year <= 2100:
                    out["time"] = {"kind": "range", "start": start.isoformat(), "end": end.isoformat()}
            except (TypeError, ValueError):
                pass
    if isinstance(context.get("top"), int) and 1 <= context["top"] <= 500:
        out["top"] = context["top"]
    return out


def build(slots: dict) -> tuple[str, str]:
    """SQL for a complete set of parts (defaults: breakdown by brand, latest 52 weeks)."""
    label = slots.get("metric")
    if label is None:
        raise NotUnderstood("I can answer questions about sales, units, share, price, %ACV or promo weeks.",
                            ["share by brand last 13 weeks"])
    expr = next(e for _k, e, lbl in METRICS if lbl == label)
    dim = slots.get("dim") or "brand"
    dims = [dim, *([slots["dim2"]] if slots.get("dim2") else [])]
    cols = ", ".join(dims)
    pick = ", ".join("strftime(week_ending, '%Y-%m') AS month" if d == "month" else d for d in dims)
    where, who, notes = [], [], []             # who: whose sales, kept out of the total a share is taken of
    for field in FIELDS:
        hits = slots.get("filters", {}).get(field)
        if hits and field == "tag":                  # products carrying any of these tags
            where.append(f"upc IN ({_tagged(hits)})")
            notes.append(f"tagged {' or '.join(hits)}")
        elif hits:
            (who if field == "brand" else where).append(f"{field} IN ({', '.join(_lit(h) for h in hits)})")
        if out := slots.get("exclude", {}).get(field):
            where.append(f"upc NOT IN ({_tagged(out)})" if field == "tag" else f"{field} NOT IN ({', '.join(_lit(h) for h in out)})")
            notes.append(f"without {', '.join(out)}")
    if slots.get("ours"):
        who.append("is_ours")
    if slots.get("pl"):
        who.append("is_private_label")
    having = ""
    if label == "dollar_share_pct" and not who and set(dims) <= set(TIME_DIMS):
        raise NotUnderstood("Share over time needs a brand, or it is always 100%.")
    whole = any(d in ("brand", "description") for d in dims)       # these share one total; a retailer, region or week has its own
    if len(dims) == 2:                                             # brand by region: each region is its own 100%
        within = ", ".join(d for d in dims if d not in ("brand", "description")) if whole else dims[1]
        expr = expr.replace("OVER ()", f"OVER (PARTITION BY {within})" if within else "OVER ()")
    if label != "dollar_share_pct":
        where += who
    elif who:
        mine = f"sum(dollars) FILTER (WHERE {' AND '.join(who)})"
        expr = f"100 * {mine} / " + (expr.split(" / ", 1)[1] if whole else "sum(dollars)")
        having = f"\n{'QUALIFY' if whole else 'HAVING'} {mine} > 0"      # HAVING would drop the others before the total is taken
    if _compares(slots):
        if slots.get("over"):
            raise NotUnderstood("I can't yet keep only changes above or below a size.")
        return _change_sql(slots, cols, label, expr, where, having, notes)
    t = slots.get("time") or {}
    if t.get("kind") == "weeks":
        n = int(t["n"])
        where.append(f"week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL {7 * n} DAY")
        notes.append(f"last {n} weeks")
    elif t.get("kind") == "latest":
        where.append("week_ending = (SELECT max(week_ending) FROM v_sales)")
        notes.append("latest week")
    elif t.get("kind") == "year":
        where.append(f"year = {int(t['y'])}")
        notes.append(str(int(t["y"])))
    elif t.get("kind") == "range":
        where.append(f"week_ending BETWEEN {_lit(t['start'])} AND {_lit(t['end'])}")
        notes.append(f"weeks ending {span(t)}")
    elif t.get("kind") == "all":
        notes.append("all weeks")
    elif "week_ending" not in dims:
        where.append("l52_bucket = 'L52'")
        notes.append("latest 52 weeks (default)")
    order = f"{label} {'ASC' if slots.get('low') else 'DESC'}"
    if dim in TIME_DIMS and not slots.get("rank"):
        order = cols
    elif dims[-1] in TIME_DIMS and len(dims) == 2:
        order = f"{dims[-1]}, {order}"
    top = slots.get("top")
    sql = (f"SELECT {pick}, {expr} AS {label}\nFROM v_sales\n"
           + (f"WHERE {' AND '.join(where)}\n" if where else "")
           + f"GROUP BY {cols}{having}")
    if over := slots.get("over"):
        sql = f"SELECT * FROM (\n{sql}\n)\nWHERE {label} {over['op']} {over['n']!r}"
        notes.append(f"{label} {over['op']} {over['n']:g}")
    sql += f"\nORDER BY {order}" + (f"\nLIMIT {int(top)}" if top else "")
    return sql, f"Rule-based translation: {label} by {' and '.join(dims)}" + (f", {', '.join(notes)}" if notes else "")


def _tagged(tags: list[str]) -> str:
    return ", ".join(_lit(u) for u in sorted({u for t in tags for u in attributes.members(t)}) or ["(no products)"])


def span(t: dict) -> str:
    """A range of dates in words: 'March 2026', 'January to March 2026' or '1 October 2026 to 12 December 2026'."""
    a, b = date.fromisoformat(t["start"]), date.fromisoformat(t["end"])
    if a.day == 1 and (b + timedelta(days=1)).day == 1:
        if (a.year, a.month) == (b.year, b.month):
            return f"{a:%B %Y}"
        return f"{a:%B}{'' if a.year == b.year else f' {a.year}'} to {b:%B %Y}"
    return f"{a.day} {a:%B %Y} to {b.day} {b:%B %Y}"


def _compares(slots: dict) -> bool:
    return bool(slots.get("change")) and not {slots.get("dim"), slots.get("dim2")} & set(TIME_DIMS)     # a trend shows its own change


def _change_sql(slots: dict, dim: str, label: str, expr: str, where: list[str], having: str, notes: list[str]) -> tuple[str, str]:
    """The measure now and in the same weeks a year earlier, like-for-like as on Home, biggest change first."""
    t = slots.get("time") or {}
    weeks = {"latest": 1, "weeks": t.get("n")}.get(t.get("kind"), 52)
    span_of = t.get("kind") == "range"
    if span_of:
        start, stop = date.fromisoformat(t["start"]), date.fromisoformat(t["end"])
        with db.connect(read_only=True) as con:                       # the weeks before these are not in the latest-year half of the data
            if start < con.execute("SELECT max(week_ending) FROM v_sales").fetchone()[0] - timedelta(days=363):
                weeks = 53
    if t.get("kind") in ("all", "year") or weeks > 52:
        raise NotUnderstood("I can compare up to the last 52 weeks with the year before.")
    end = "(SELECT max(week_ending) FROM v_sales)"
    def when(back: int) -> list[str]:
        if span_of:
            return [f"week_ending BETWEEN '{start - timedelta(days=back)}' AND '{stop - timedelta(days=back)}'"]
        return [f"week_ending > {end} - INTERVAL {7 * weeks + back} DAY"] if weeks < 52 else []
    part = lambda bucket, back: (f"SELECT {dim}, {expr} AS v FROM v_sales_lfl\n  WHERE " + " AND ".join(
        [*where, f"l52_bucket = '{bucket}'", *when(back)])
        + f"\n  GROUP BY {dim}{having}")
    none = "0" if label in ("dollars", "units", "dollar_share_pct", "promo_weeks") else "NULL"      # nothing sold is 0, but has no price
    was, now = f"coalesce(p.v, {none})", f"coalesce(n.v, {none})"
    pct = f", round(100 * ({now} - {was}) / nullif({was}, 0), 1) AS change_pct" if label in ("dollars", "units", "avg_price") else ""
    sql = (f"WITH n AS ({part('L52', 0)}),\np AS ({part('P52', 364)})\n"
           f"SELECT {dim}, {now} AS {label}, {was} AS year_ago, round({now} - {was}, 2) AS change{pct}\nFROM n FULL JOIN p USING ({dim})\n"
           f"ORDER BY change {'ASC' if slots['change'] == 'down' else 'DESC'} NULLS LAST, {dim}" + (f"\nLIMIT {int(slots['top'])}" if slots.get("top") else ""))
    notes = [*notes, f"{'weeks ending ' + span(t) if span_of else f'last {weeks} weeks'} against the same weeks a year earlier, like-for-like"]
    return sql, f"Rule-based translation: change in {label} by {dim}, {', '.join(notes)}"


OVER_WORDS = {">": "over", ">=": "at least", "<": "under", "<=": "at most"}


def say(label: str, v: float) -> str:
    """A figure as people write it: $1,204,300, 40.1%, $4.24."""
    if label == "dollars":
        return f"{'-' if v < 0 else ''}${abs(v):,.0f}"
    if label == "avg_price":
        return f"${v:,.2f}"
    return f"{v:,.1f}%" if label.endswith(("_pct", "_acv")) else f"{v:,.0f}"


def describe(slots: dict) -> str:
    """The question as understood, in words: 'dollar share by brand · Quebec · our brands · last 13 weeks'."""
    if not slots.get("metric"):
        return ""
    dim = slots.get("dim") or "brand"
    parts = [f"{'change in ' if _compares(slots) else ''}{LABEL_WORDS[slots['metric']]} by {DIM_WORDS[dim]}"
             + (f" and {DIM_WORDS[slots['dim2']]}" if slots.get("dim2") else "")]
    if slots.get("top"):
        parts[0] = f"{'lowest' if slots.get('low') else 'top'} {slots['top']}: " + parts[0]
    for field in FIELDS:
        vals = slots.get("filters", {}).get(field)
        if vals and field == "tag":
            parts.append("tagged " + " or ".join(vals))
        elif vals:
            parts.append(", ".join(vals))
        if out := slots.get("exclude", {}).get(field):
            parts.append("without " + ", ".join(out))
    if over := slots.get("over"):
        parts.append(f"{OVER_WORDS[over['op']]} {say(slots['metric'], over['n'])}")
    if slots.get("ours"):
        parts.append("our brands")
    if slots.get("pl"):
        parts.append("private label")
    t = slots.get("time") or {}
    parts.append({"weeks": f"last {t.get('n')} weeks", "latest": "latest week", "year": str(t.get("y")),
                  "all": "all weeks", "range": span(t) if t.get("kind") == "range" else ""}.get(
        t.get("kind"), "all weeks" if "week_ending" in (dim, slots.get("dim2")) else "latest 52 weeks"))
    if slots.get("rank") and not slots.get("low"):
        parts[-1] += ", highest first"
    if slots.get("low") and not _compares(slots) and (dim not in TIME_DIMS or slots.get("rank")):
        parts[-1] += ", lowest first"
    if _compares(slots):
        if dim not in ("brand", "description") and not (slots.get("ours") or slots.get("pl") or slots.get("filters", {}).get("brand")):
            parts.insert(1, "all brands")
        parts[-1] += f" against a year earlier, biggest {'falls' if slots['change'] == 'down' else 'gains'} first"
    return " · ".join(parts)


def is_follow_up(question: str, context: dict) -> bool:
    text = question.lower()
    return bool(context) and (_metric(text) is None or bool(FOLLOW_UP_CUE.search(text)))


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


def ask(question: str, sql_override: str | None = None, context: dict | None = None) -> dict:
    """Answer a question. `context` is the parts of the previous answer (from its "context" field);
    a follow-up such as 'now just Quebec' changes only the parts it mentions."""
    vocab = _vocab()
    prior = clean(context, vocab)
    if not sql_override and not (os.getenv("ANTHROPIC_API_KEY") and os.getenv("GL_NLQ_MODE", "rules") == "llm"):
        from . import askread                       # it reads with the parts above
        return askread.answer(question, prior, vocab)
    follow_up = False
    if sql_override:
        sql, how, slots = sql_override, "SQL edited by the user", prior
    else:
        follow_up = is_follow_up(question, prior)
        slots = merge(prior, parse(question, True, vocab)) if follow_up else parse(question, False, vocab)
        sql, how = llm(f"{describe(prior)}. Follow-up: {question}" if follow_up else question)
    safe = guard(sql)
    df = run_limited(safe, 500)
    return {"question": question, "sql": safe, "how": how, "columns": list(df.columns),
            "rows": _records(df), "row_count": len(df),
            "context": slots, "understood": "" if sql_override else describe(slots), "follow_up": follow_up}
