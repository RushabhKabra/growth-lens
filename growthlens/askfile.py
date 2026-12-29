"""Plain-English questions about one loaded file (growthlens/anydata.py), read by the same rules as the Assistant's.

Nothing here runs text from the question: names are matched against the file's own, and everything stays on this computer.
A word that isn't understood is given back in `ignored`, so an answer can't quietly leave out half the question.
"""
from __future__ import annotations

import functools
import re

import duckdb

from . import anydata, anyview, nlq
from .anydata import CantRead, lit

DIMS = [(("brand", "brands", "supplier", "suppliers", "vendor", "vendors", "manufacturer", "manufacturers"), "brand"),
        (("store", "stores", "shop", "shops", "retailer", "retailers", "outlet", "outlets", "location", "locations", "banner", "chain", "chains"), "store"),
        (("region", "regions", "province", "provinces", "state", "states", "county", "counties", "country", "countries", "city", "cities"), "region"),
        (("category", "categories", "segment", "segments", "department", "departments", "type", "types"), "category"),
        (("product", "products", "item", "items", "sku", "skus", "article", "articles"), "product"),
        (("week", "weekly", "trend"), "week"), (("month", "monthly"), "month"), (("year", "yearly"), "year")]
WORDS = {d: kws for kws, d in DIMS}
TIMES = ("week", "month", "year")
MEASURE = {"dollars": "sales", "units": "units", "avg_price": "price", "dollar_share_pct": "share"}
SAY = {"sales": "sales", "units": "units", "price": "average price"}
DAYS = {"day": 1, "days": 7, "week": 7, "month": 30.4, "quarter": 91.3, "year": 365}
AGAINST = r"\b(?:vs|versus|than|against|compared (?:to|with)|on) (?:last year|the year before|(?:a )?year ago|a year earlier)\b"
SPAN = re.compile(r"\b(?:last|latest|past|recent|this)\s+(\d{1,4})?\s*(day|week|month|quarter|year)s?\b")
STOP = set("""a an the of in at on for by per each to and or with from as is are was were be been do does did has have had what which who whose where how when
    much many me my our we us i it its this that these those show tell give list get can could you please there their them they
    total totals overall all every any most more less highest best biggest largest greatest main leading top bottom sell sells sold selling seller sellers buy bought
    sale value amount number money revenue compare compared comparison versus vs against last latest past recent previous ago earlier before year now just only about same
    instead also plus add then make split break out up over time file data dataset fastest fast going change changed changes difference doing perform performing performance
    go went come came trends worth made during since expensive cheap not
    day days weeks months quarter quarters years""".split()) | {w for kws, _d in DIMS for w in kws}


@functools.lru_cache(maxsize=16)
def _names(dataset_id: str, loaded_at: str) -> dict[str, dict[str, int]]:
    """The names in each column, with how many rows each has."""
    meta, facts = anydata.meta_of(dataset_id), anydata.folder_of(dataset_id) / "facts.parquet"
    with duckdb.connect() as con:
        return {d: dict(con.execute(f"SELECT {d}, sum(n) FROM read_parquet({lit(facts)}) WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1").fetchall())
                for d in ("brand", "category", "region", "store", "product") if d in meta["dims"]}


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _has(value: str, part: str) -> bool:
    """Every word of the part is a word of the value; 'buns' also finds 'bun', and the other way round."""
    have = {t.rstrip("s") or t for t in _tokens(value)}
    return all((w.rstrip("s") or w) in have for w in _tokens(part))


def _filters(question: str, names: dict[str, dict[str, int]]) -> tuple[dict, str]:
    """The file's names used in the question, and the question without them. Whole names, longest first."""
    text, found = question, {}
    every = sorted(((v, d) for d, vals in names.items() for v in vals), key=lambda x: -len(x[0]))
    low = text.lower()
    for v, d in every:
        if v.lower() not in low:
            continue
        name = re.escape(v)
        if v.isdigit():                                      # store 12, not 'top 12'
            pat = re.compile(rf"\b(?:{'|'.join(WORDS[d])})\s+#?{name}(?!\w)", re.I)
        elif v.lower() in STOP or nlq._metric(v.lower()) == v.lower():        # the province ON, not the word 'on'
            pat = re.compile(rf"(?<!\w){name}(?!\w)") if v.isupper() and not question.isupper() else None
        else:
            pat = re.compile(rf"(?<!\w){name}(?!\w)", re.I)
        if pat and pat.search(text):
            wider = d == "product" and any(_has(x, v) for x in names[d] if x != v)         # 'rye bread' means every rye bread, not the one called just that
            found.setdefault(d, []).append("~" + v.lower() if wider else v)
            text = pat.sub(" | ", text)
            low = text.lower()
    return found, text


def _time(text: str, last_year: int | None) -> tuple[dict | None, str]:
    if m := SPAN.search(text):
        if m.group(1) or m.group(2) != "year":
            return {"kind": "last", "n": int(m.group(1) or 1), "unit": m.group(2)}, text.replace(m.group(0), " | ")
    if last_year:
        for pat, y in ((r"\bthis year\b", last_year), (r"\blast year\b", last_year - 1)):
            if re.search(pat, text):
                return {"kind": "year", "y": y, "named": False}, re.sub(pat, " | ", text)
        if m := re.search(r"\b((?:19|20)\d\d)\b", text):
            return {"kind": "year", "y": int(m.group(1)), "named": True}, text.replace(m.group(0), " | ")
    if m := re.search(r"\b(all time|all dates|all weeks|whole file|ever)\b", text):
        return {"kind": "all"}, text.replace(m.group(0), " | ")
    return None, text


def _leftover(text: str) -> list[str]:
    """Runs of words that are neither names nor part of how a question is asked."""
    text = nlq.UP.sub(" ", nlq.DOWN.sub(" ", nlq.LOW.sub(" ", text)))
    asked = [k for kws, _e, label in nlq.METRICS if label in MEASURE or label == "promo_weeks" for k in kws]
    if nlq._metric(text) == "avg_price":
        asked += ["average", "avg", "mean"]
    runs, run = [], []
    for t in re.findall(r"[^\W_][\w'’&-]*|[^\w\s]", text):
        known = not re.match(r"\w", t) or t in STOP or t.isdigit() or any(t in (k, k + "s", k + "d") for k in asked)
        if known and run:
            runs.append(" ".join(run))
            run = []
        elif not known:
            run.append(t)
    return runs + ([" ".join(run)] if run else [])


def parse(question: str, meta: dict, names: dict, follow_up: bool) -> tuple[dict, list[str]]:
    found, text = _filters(question, names)
    ignored = [t for t in re.findall(r"\b[A-Z]{2,}\b", text) if t.lower() in STOP and not question.isupper()]        # ON, US: a place this file doesn't have
    text = re.sub(AGAINST, "yoy", text.lower())
    when, text = _time(text, int(meta["last"][:4]) if meta["last"] else None)
    slots = nlq.parse(text, follow_up, {}, DIMS)
    for k in ("ours", "pl", "filters", "time", "clear"):                       # said about the demo's own brands and columns
        slots.pop(k, None)
    if re.search(r"\b(cheap\w*|expensive)\b", text):
        slots["metric"] = "avg_price"
    if when:
        slots["time"] = when
    for run in _leftover(text):
        parts = [run] if any(_has(v, run) for vals in names.values() for v in vals) else run.split()
        for part in parts:
            size = {d: sum(n for v, n in vals.items() if _has(v, part)) for d, vals in names.items()}
            d = max(size, key=size.get, default=None)                     # vodka: the categories, not the two suppliers with it in their name
            if d and size[d] and len(part) > 2:
                found.setdefault(d, []).append("~" + part)
            else:
                ignored.append(part)
    dim = slots.get("dim")
    if dim:                                                       # 'by store and brand' can only be shown by one of them
        ignored += [kw for kws, d in DIMS if d != dim and d not in found and (kw := next((k for k in kws if re.search(rf"\b{k}\b", text)), None))]
    if found:
        slots["filters"] = found
    if follow_up:
        slots["clear"] = [d for d in names if re.search(rf"\b(all|every|any) (?:the )?({'|'.join(WORDS[d])})\b", text)]
    return slots, ignored


def clean(context: dict | None, names: dict) -> dict:
    """Keep only valid parts of a context sent back by the browser (it is untrusted input)."""
    if not isinstance(context, dict):
        return {}
    out: dict = {}
    if context.get("metric") in (*MEASURE, "promo_weeks"):
        out["metric"] = context["metric"]
    if context.get("dim") in (*names, *TIMES):
        out["dim"] = context["dim"]
    if context.get("change") in ("down", "up"):
        out["change"] = context["change"]
    if context.get("low") is True:
        out["low"] = True
    if isinstance(f := context.get("filters"), dict):
        ok = {d: [v for v in vals if isinstance(v, str) and (v in names[d] or (v[:1] == "~" and any(_has(x, v) for x in names[d])))][:50]
              for d, vals in f.items() if d in names and isinstance(vals, list)}
        if ok := {d: v for d, v in ok.items() if v}:
            out["filters"] = ok
    if isinstance(t := context.get("time"), dict):
        if t.get("kind") == "last" and type(t.get("n")) is int and 1 <= t["n"] <= 9999 and t.get("unit") in ("day", "week", "month", "quarter", "year"):
            out["time"] = {"kind": "last", "n": t["n"], "unit": t["unit"]}
        elif t.get("kind") == "year" and type(t.get("y")) is int and 1900 <= t["y"] <= 2100:
            out["time"] = {"kind": "year", "y": t["y"], "named": t.get("named") is True}
    if type(context.get("top")) is int and 1 <= context["top"] <= 500:
        out["top"] = context["top"]
    return out


def _measure(slots: dict, meta: dict) -> tuple[str, str]:
    """What is shown, and the column it is worked out from. 'Sales' of a file with only units means its units."""
    adds = [m for m in ("sales", "units") if m in meta["measures"]]
    asked = slots.get("metric") or ("dollars" if adds else "avg_price")
    if asked == "promo_weeks":
        raise CantRead("I can't answer questions about promotions in a loaded file yet. Your datasets shows them, when the file has them")
    if asked not in MEASURE:
        raise CantRead("I can answer questions about sales, units, share and price in this file")
    want = MEASURE[asked]
    if want == "price":
        if "price" not in meta["measures"]:
            raise CantRead("This file has no prices, and it takes both units and sales value to work one out")
        return "price", "price"
    if not adds:
        raise CantRead("This file has prices, but no units or sales value. Ask about the price")
    if want == "units" and "units" not in adds:
        raise CantRead("This file has sales value, but no units")
    base = "units" if want == "units" else adds[0]
    return ("share" if want == "share" else base), base


def _said(slots: dict, field: str) -> str:
    return " or ".join(f"{field} with “{v[1:]}”" if v[0] == "~" else v for v in slots["filters"][field])


def answer(dataset_id: str, slots: dict, names: dict) -> tuple[list[dict], str]:
    meta = anydata.meta_of(dataset_id)
    show, base = _measure(slots, meta)
    dim, t = slots.get("dim", ""), slots.get("time") or {}
    grain, filters = meta["grain"], slots.get("filters", {})
    if dim and dim not in TIMES and dim not in meta["dims"]:
        raise CantRead(f"This file has no {dim} column")
    if (dim in TIMES or t) and grain == "none":
        raise CantRead("This file has no dates")
    if dim == "week" and grain not in ("day", "days", "week"):
        raise CantRead(f"This file is by {grain}, so it can't be shown by week")
    if dim == "month" and grain in ("quarter", "year"):
        raise CantRead(f"This file is by {grain}, so it can't be shown by month")
    if show == "share" and not dim and not {"brand", "product", "category"} & set(filters):
        dim = next((d for d in ("brand", "category", "store", "product", "region") if d in meta["dims"]), "")
    change = bool(slots.get("change")) and dim not in TIMES                    # a trend shows its own change

    pick = {}
    for d, vals in filters.items():
        exact = [v for v in names[d] if v in vals or any(w[0] == "~" and _has(v, w) for w in vals)]
        pick[d] = f"{d} IN ({', '.join(map(lit, exact))})"
    # Whose share it is stays out of the total the share is taken of.
    who = [pick.pop(d) for d in ("brand", "product", "category") if show == "share" and d in pick and (d != "category" or dim not in ("brand", "product"))]
    per = None
    if t.get("kind") == "last":
        per = max(1, round(t["n"] * DAYS[t["unit"]] / DAYS[grain]))
    v = anyview.View(dataset_id, base, dim if dim in meta["dims"] else "", latest=per or 0 if change else 0, where=" AND ".join(pick.values()))
    try:
        one = anyview.ONE.get(grain, "")
        group = {"": "'Total'", "week": "(period + CAST(6 - dayofweek(period) AS INTEGER))" if grain == "day" else "period",
                 "month": "strftime(period, '%Y-%m')", "year": "CAST(year(period) AS VARCHAR)"}.get(dim, f"coalesce({dim}, 'Not given')")
        mine = f" FILTER (WHERE {' AND '.join(who)})" if who else ""

        def value(cond: str) -> dict:
            """name -> value over the rows that meet the condition."""
            if show != "share":
                sql = f"SELECT {group} AS g, {v.value_sql} AS v FROM f WHERE {cond} GROUP BY 1"
            else:
                whole = f"sum(sum({base})) OVER ()" if dim in ("brand", "product", "category", "") or not who else f"sum({base})"
                sql = f"SELECT {group} AS g, 100 * sum({base}){mine} / nullif({whole}, 0) AS v FROM f WHERE {cond} GROUP BY 1"
            return {str(r["g"]): r["v"] for r in v.rows(sql) if r["v"] is not None}

        name = dim or "total"
        said = f"{'change in ' if change else ''}" + (f"share of {base}" if show == "share" else SAY[show])
        low = bool(slots.get("low"))
        if change:
            rows, when = _change(v, slots, meta, show, dim, value, per, name)
        else:
            cond, when = "true", "all dates" if grain != "none" else ""
            if per:
                full = [p for p in v.periods][-1:]
                if not full:
                    raise CantRead(f"This file has no full {one} yet")
                start = anyview._shift(full[0], 1 - per, grain)
                cond = f"period BETWEEN DATE '{start}' AND DATE '{full[0]}'"
                when = f"latest {per} full {one}s" if per > 1 else f"latest full {one}"
            elif t.get("kind") == "year":
                cond, when = f"year(period) = {int(t['y'])}", str(int(t["y"])) + (" (weeks that end in it)" if one == "week" else "")
            got = value(cond)
            rows = [{name: k, show: _round(x, show)} for k, x in got.items()]
            rows.sort(key=(lambda r: r[name]) if dim in TIMES else (lambda r: ((r[show] if low else -r[show]), r[name])))
            when += f" (each week counts in the {dim} it ends)" if dim in ("month", "year") and one in ("week", "day") and grain != "day" and t.get("kind") != "year" else ""
            when += ", lowest first" if low and dim not in TIMES and dim else ""
    finally:
        v.con.close()
    if not rows:
        raise CantRead("Nothing in this file matches that" + (f": {', '.join(_said(slots, d) for d in filters)}" if filters else "")
                       + (f", {when}" if t else ""))
    if slots.get("top") and dim not in TIMES:
        rows = rows[:slots["top"]]
        said = f"{'lowest' if low else 'top'} {slots['top']}: {said}"
    parts = [said + (f" by {dim}" if dim else ""), *(_said(slots, d) for d in filters), when]
    if dim in TIMES and v.partial and not per:
        parts.append(f"the {one} ending {' and '.join(map(str, v.partial[-2:]))} has days missing" if len(v.partial) < 3 else f"{len(v.partial)} {one}s have days missing")
    if len(rows) > 500:
        parts.append(f"first 500 of {len(rows):,}")
    unit = {"sales": meta["currency"], "price": meta["currency"], "share": "%"}.get(show)
    heads = {show: unit, "before": unit, "change": "points" if show == "share" else unit}
    return [{f"{k} ({heads[k]})" if heads.get(k) else k: x for k, x in r.items()} for r in rows[:500]], " · ".join(p for p in parts if p)


def _round(x: float, show: str) -> float:
    return round(x, 2) + 0.0


def _change(v: anyview.View, slots: dict, meta: dict, show: str, dim: str, value, per: int | None, name: str) -> tuple[list[dict], str]:
    """Now against before, over the stretches Your datasets compares, so the two agree."""
    w, t = v.windows, slots.get("time") or {}
    one = anyview.ONE.get(meta["grain"], "")
    if t.get("kind") == "year" and t.get("named") or t.get("kind") == "year" and t["y"] != int(meta["last"][:4]):
        raise CantRead(f"I can compare the latest {one or 'week'}s with the ones before, but not a calendar year. Leave out the year")
    if not w:
        raise CantRead("There aren't enough dates in this file to see a change")
    if per and per > w["n"]:
        raise CantRead(f"This file goes back far enough to compare the latest {w['n']} {one}s. Ask about {w['n']} or fewer")
    now, was = value(v.now), value(v.was)
    zero = 0 if show != "price" else None
    fair = {k: c for k, c in (v.price_change(dim) if dim else {"Total": v.price_change()}).items()} if show == "price" else {}
    rows = []
    for k in now.keys() | was.keys():
        a, b = now.get(k, zero), was.get(k, zero)
        r = {name: k, show: None if a is None else _round(a, show), "before": None if b is None else _round(b, show)}
        if show == "price":                                   # same products in the same places, as on Your datasets
            r["change %"] = None if fair.get(k) is None else round(100 * fair[k], 1) + 0.0
        else:
            r["change"] = round(a - b, 2)
            if show != "share":
                r["change %"] = round(100 * (a / b - 1), 1) + 0.0 if b > 0 else None
        rows.append(r)
    key, sign = "change %" if show == "price" else "change", 1 if slots["change"] == "down" else -1
    rows.sort(key=lambda r: (r[key] is None, sign * (r[key] or 0), r[name]))
    back = w["against"]
    if per and not w["seasonal"]:
        back = f"the same number of {one}s, {anyview._steps(w['was_start'], w['start'], meta['grain'])} {one}s earlier"
    return rows, f"{w['label']} against {back}" + (f", biggest {'falls' if slots['change'] == 'down' else 'gains'} first" if dim else "")


def ask(dataset_id: str, question: str, context: dict | None = None) -> dict:
    meta = anydata.meta_of(dataset_id)
    names = _names(dataset_id, meta["loaded_at"])
    prior = clean(context, names)
    text = question.lower()
    if re.search(r"\b(forecasts?|predict\w*|next (week|month|quarter|year|\d+))\b", text):
        raise CantRead("I can't forecast here. Your datasets shows the forecast for this file")
    if re.search(rf"\bhow many (?:different )?({'|'.join(k for kws, _d in DIMS for k in kws)})\b", text):
        raise CantRead("I can't count things yet. Ask for a list instead, such as 'units by product'")
    follow_up = nlq.is_follow_up(question, prior)
    slots, ignored = parse(question, meta, names, follow_up)
    if not slots:
        raise CantRead("I didn't understand that. Try: 'top 5 products', 'which store is losing sales' or 'units by month'")
    slots = nlq.merge(prior, slots) if follow_up else slots
    rows, understood = answer(dataset_id, slots, names)
    return {"question": question, "columns": list(rows[0]), "rows": rows,
            "row_count": len(rows), "context": slots, "understood": understood, "follow_up": follow_up, "ignored": ignored}
