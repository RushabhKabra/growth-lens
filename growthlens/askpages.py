"""Assistant answers the app already works out for a page: promotions, forecast, alerts, distribution gaps and so on.
Each calls the function its page calls, so the figures match, and says which page that is. Also the questions the
Assistant offers when it can't answer one."""
from __future__ import annotations

import re

from . import alerts, analytics, availability, company, forecast, nlq, stores
from .analytics import money
from .nlq import NotUnderstood

PROMO = r"(?:promo\w*|deals?|discounts?)"
TOPICS = [(name, re.compile(pat)) for name, pat in (
    ("spend", rf"\btrade (?:spend\w*|money|budget|promotion spend)|\b(?:spend\w*|spent)\b.*\b(?:trade|{PROMO})\b|\b{PROMO} (?:spend\w*|costs?|budget)\b|\bcost of (?:our )?{PROMO}\b|\bspend\w* on trade\b"),
    ("promo", rf"\bprofit\w*|\bmargins?\b|\broi\b|\bpa(?:y|ys|ying|id) (?:back|off|for (?:them|it)sel\w+)|\b(?:mak\w+|made|los\w+|earn\w*) (?:us )?(?:the most |the least |any |more )?money\b"
              rf"|\b{PROMO} (?:work\w*|perform\w*|worth)|\b(?:best|worst|which) {PROMO}\b(?! weeks?)"),
    ("forecast", r"\bforecasts?\b|\bpredict\w*|\bproject(?:ed|ions?)\b|\bnext (?:\d+ )?(?:weeks?|months?|quarters?|years?)\b|\bwill (?:we|our|sales|be)\b.*\b(?:sales|sell|be)\b"),
    ("alerts", r"\balerts?\b|\bneeds? (?:a |the )?(?:most )?(?:call|attention|help)\b|\bwhat (?:should|do) (?:i|we) (?:do|focus|need|look)\b|\bworr\w+|\burgent\w*|\bpriorit\w+|\bwho should (?:i|we) call\b"),
    ("gaps", r"\b(?:distribution|listing) (?:gaps?|opportunit\w+)|\bopportunit\w+|\bmore widely\b|\b(?:not|under)[ -]?(?:stocked|listed|distributed)\b|\b(?:gain|expand|grow|increase) (?:our )?distribution\b|\bstock more\b"),
    ("oos", r"\bout[ -]of[ -]stocks?\b|\boos\b|\bstock[ -]?outs?\b|\bempty shel\w+|\bran out\b|\brunning out\b|\bavailability\b"),
    ("switching", r"\bswitch\w*|\b(?:shoppers?|households?|buyers?|customers?) (?:go|went|going|leave|left|leaving|move\w*)\b|\bwhere (?:do|did) .*\b(?:go|went)\b"),
    ("market", r"\b(?:than|against|vs\.?|versus|beat\w*|outperform\w*|behind|compared (?:to|with)) the (?:whole |total )?(?:market|category)\b|\bhow (?:are|is) (?:we|business|the business|our business) (?:doing|going|performing)\b"),
    ("prices", r"\bprice (?:gaps?|index)\b|\bpric\w+\b.*\b(?:competit\w+|rivals?)\b|\b(?:competit\w+|rivals?)\b.*\bpric\w+|\b(?:too expensive|overpriced)\b"),
    ("stores", r"\bstores?\b(?! brands?\b)"),
)]
WORDS = set("""trade spend spending spent budget cost costs profit profits profitable profitability margin margins roi pay pays paying paid back off themselves itself money worth work worked works working
    promo promos promotion promotions promotional deal deals discount discounts lost lose losing earn earned earning made make most effective successful
    forecast forecasts forecasted predict predicted prediction projected projection expected expect next week weeks month months quarter quarters going
    alert alerts need needs call attention help focus worry worried worrying urgent priority priorities first act action issue issues problem problems kpi
    gap gaps opportunity opportunities widely list listed listing stock stocked expand increase ask asked retailer distributed where
    out of-stock out-of-stock out-of-stocks oos stockout stockouts empty shelf shelves ran running availability available
    switch switched switching shopper shoppers household households buyer buyers customer customers go goes went leave leaves left leaving move moved moving
    market category beat beating outperform outperforming behind ahead competitor competitors competition rival rivals higher lower expensive overpriced cheaper cheap index gap
    store stores shop shops selling not under""".split())
PAGE = {"spend": ("/trade-spend", "Trade spend"), "promo": ("/trade-spend", "Trade spend"), "forecast": ("/forecast", "Forecast"), "alerts": ("/alerts", "Alerts"),
        "gaps": ("/opportunities", "Distribution gaps"), "oos": ("/availability", "Availability"), "switching": ("/panel", "Shoppers and switching"),
        "market": ("/", "Home"), "prices": ("/pricing", "Pricing"), "stores": ("/stores", "Stores")}
COLUMN = {"brand": "Brand", "segment": "Segment", "banner": "Retailer", "region": "Region"}


def topic(text: str) -> str | None:
    return next((name for name, pat in TOPICS if pat.search(text)), None)


def ahead(text: str) -> tuple[int, str]:
    """How many weeks ahead a forecast question means, and the text without that."""
    m = re.search(r"\b(?:next|coming|for the next) (?:(\d+) )?(week|month|quarter|year)s?\b", text)
    if not m:
        return forecast.HORIZON, text
    weeks = {"week": 1, "month": 4, "quarter": 13, "year": 52}[m[2]] * int(m[1] or 1)
    if m[2] == "month" and m[1]:
        weeks = round(int(m[1]) * 52 / 12)
    if not 1 <= weeks <= forecast.HORIZON:
        raise NotUnderstood(f"The forecast goes {forecast.HORIZON} weeks ahead.")
    return weeks, text[:m.start()] + " " + text[m.end():]


def _only(slots: dict, *fields: str, weeks: bool = False, one: bool = False) -> dict[str, list[str]]:
    """The filters this answer can use. Anything else asked for would be dropped, so it stops here."""
    f = slots.get("filters", {})
    cant = [", ".join(v) for k, v in f.items() if k not in fields or one and len(v) > 1]
    t = slots.get("time")
    if t and not (weeks and t["kind"] == "weeks" and t["n"] <= 52):
        cant.append("those dates")
    cant += ["what to leave out"] * bool(slots.get("exclude")) + ["over or under a figure"] * bool(slots.get("over"))
    if cant:
        raise NotUnderstood(f"I have an answer for that, but can't narrow it to {' or '.join(cant)}.")
    return f


def _keep(rows: list[dict], f: dict[str, list[str]]) -> list[dict]:
    return [r for r in rows if all(r[k] in v for k, v in f.items())]


def _where(f: dict[str, list[str]]) -> str:
    return f" ({', '.join(x for v in f.values() for x in v)})" if f else ""


def _pct(now: float, before: float | None) -> float | None:
    return round(100 * (now / before - 1), 1) if before else None


def _promo(text: str, slots: dict, spend: bool = False) -> dict:
    company.need("promotions", "What promotions earned")
    f = _only(slots, "brand", "segment", "banner", "region", weeks=True)
    weeks = (slots.get("time") or {}).get("n", 52)
    with nlq.db.connect(read_only=True) as con:
        market = {m: (b, r) for m, b, r in con.execute("SELECT market, banner, region FROM dim_market").fetchall()}
    ev = _keep([{**e, "banner": market[e["market"]][0], "region": market[e["market"]][1]} for e in analytics.promo_portfolio(weeks)["events"]], f)
    if not ev:
        raise NotUnderstood(f"We ran no promotions there in the latest {weeks} weeks.")
    net = lambda es: sum(e["incremental_margin"] - e["spend"] for e in es)                  # noqa: E731
    best = bool(re.search(r"\b(best|highest|most profitable|most effective|made|earned|top)\b", text)) and not re.search(r"\blos\w+", text)
    dim = slots.get("dim") if slots.get("dim") in COLUMN else None
    if not dim and re.search(rf"\b(which|best|worst|top|bottom)\b.*\b{PROMO}\b", text):
        ev_rows = sorted(ev, key=lambda e: net([e]), reverse=best)[:slots.get("top") or 10]
        rows = [{"Product line": f"{e['brand']} {e['segment']}", "Where": e["market"], "Week ending": e["start"], "Trade spend ($)": round(e["spend"]),
                 "Extra margin ($)": round(e["incremental_margin"]), "Left after spend ($)": round(net([e]))} for e in ev_rows]
        e = ev_rows[0]
        lead = (f"The {'best' if best else 'worst'} was {e['brand']} {e['segment']} at {e['market']}, week ending {e['start']}: "
                f"{money(e['incremental_margin'])} of extra margin on {money(e['spend'])} of trade spend. ")
        by = "promotion"
    else:
        by_dim: dict[str, list[dict]] = {}
        for e in ev:
            by_dim.setdefault(e[dim or "segment"], []).append(e)
        rows = [{COLUMN[dim or "segment"]: k, "Promotions": len(es), "Paid back": sum(e["roi"] > 0 for e in es), "Trade spend ($)": round(sum(e["spend"] for e in es)),
                 "Extra margin ($)": round(sum(e["incremental_margin"] for e in es)), "Left after spend ($)": round(net(es))} for k, es in by_dim.items()]
        rows.sort(key=lambda r: -r["Trade spend ($)"] if spend else (-1 if best else 1) * r["Left after spend ($)"])
        rows = rows[:slots.get("top")]
        lead, by = "", nlq.DIM_WORDS[dim or "segment"]
    total, cost = net(ev), sum(e["spend"] for e in ev)
    paid = sum(e["roi"] > 0 for e in ev)
    said = (f"We spent {money(cost)} on {len(ev)} promotions. " if spend else "") + lead + (
        f"{'They' if spend else f'Our {len(ev)} promotions'} brought in {money(cost + total)} of extra margin{'' if spend else f' on {money(cost)} of trade spend'}, "
        f"so they {'lost' if total < 0 else 'made'} {money(abs(total))}; {paid or 'none'} paid back.")
    if re.search(r"\b(profit\w*|margins?|money)\b", text) and not re.search(rf"\b(trade|{PROMO})\b", text):
        said += " The data has no full company profit, so this is what promotions left after trade spend."
    return {"rows": rows, "answer": said, "understood": f"what our promotions earned by {by}{_where(f)}, latest {weeks} weeks"}


def _spend(text: str, slots: dict) -> dict:
    return _promo(text, slots, spend=True)


def _forecast(text: str, slots: dict) -> dict:
    f = _only(slots, "banner", "region", "segment")
    if len(f) > 1:
        raise NotUnderstood("I can forecast one retailer, region or segment at a time, not a mix.")
    if slots.get("metric") not in (None, "dollars"):
        raise NotUnderstood("I can only forecast sales in dollars.")
    weeks = slots.get("ahead", forecast.HORIZON)
    scope = "all" if re.search(r"\b(all brands|every brand|market|category)\b", text) else "ours"
    by = next(iter(f), slots.get("dim") if slots.get("dim") in forecast.BYS else "total")
    series = [s for s in forecast.forecast(scope, by)["series"] if not f or s["key"] in f[by]]
    if not series:
        raise NotUnderstood("There are no sales of ours there to forecast.")
    total = lambda s: sum(w["forecast"] for w in s["forecast"][:weeks])                     # noqa: E731
    def before(s):
        ys = [w["year_ago"] for w in s["forecast"][:weeks]]
        return None if None in ys else sum(ys)
    if len(series) == 1:
        rows = [{"Week ending": w["week_ending"], "Forecast ($)": round(w["forecast"]), "Low ($)": round(w["low"]), "High ($)": round(w["high"]),
                 "A year earlier ($)": None if w["year_ago"] is None else round(w["year_ago"])} for w in series[0]["forecast"][:weeks]]
    else:
        rows = [{COLUMN[by]: s["key"], "Forecast ($)": round(total(s)), "A year earlier ($)": None if before(s) is None else round(before(s)),
                 "Change (%)": _pct(total(s), before(s))} for s in series]
    now, was = sum(map(total, series)), [before(s) for s in series]
    said = f"{'Our' if scope == 'ours' else 'All brands’'} sales{_where(f)} should be about {money(now)} over the next {f'{weeks} weeks' if weeks > 1 else 'week'}"
    if None not in was and sum(was):
        said += f", against {money(sum(was))} a year earlier ({_pct(now, sum(was)):+.1f}%)"
    return {"rows": rows, "answer": said + ".", "understood": f"forecast of {'our' if scope == 'ours' else 'all'} sales{_where(f)}, next {weeks} week{'s' * (weeks > 1)}"}


def _alerts(text: str, slots: dict) -> dict:
    if (slots.get("time") or {}).get("kind") == "latest":        # "this week" is what alerts are about
        slots = {**slots, "time": None}
    f = _only(slots, "banner", "segment", "region")
    firing = alerts.check()[1]
    if f:
        firing = [a for a in firing if any(a["scope"] in v for v in f.values())]
    retailers = slots.get("dim") == "banner" or bool(re.search(r"\bwho should (?:i|we) call\b", text))
    if retailers:
        firing = [a for a in firing if a["by"] == "banner"]
    of = lambda k: [a for a in firing if a["scope"] == k]                                   # noqa: E731
    high = lambda es: sum(a["severity"] == "high" for a in es)                              # noqa: E731
    firing.sort(key=lambda a: (-high(of(a["scope"])), -len(of(a["scope"])), a["scope"], alerts.SEVERITY_ORDER[a["severity"]]) if retailers
                else (alerts.SEVERITY_ORDER[a["severity"]], a["rule_id"], a["scope"]))
    what = f"alerts firing{' by retailer' if retailers else ''}{_where(f)}"
    if not firing:
        return {"rows": [], "answer": "No alerts are firing there on the latest data.", "understood": what}
    a = firing[0]
    said = (f"Start with {a['scope']}: {len(of(a['scope']))} alert{'s' * (len(of(a['scope'])) > 1)}, {high(of(a['scope']))} of them high. " if retailers
            else f"{len(firing)} alert{'s are' if len(firing) > 1 else ' is'} firing, {high(firing)} of them high. ")
    return {"rows": [{"About": x["scope"], "Importance": x["severity"].capitalize(), "What happened": x["message"]} for x in firing],
            "answer": said + a["message"], "understood": what}


def _gaps(text: str, slots: dict) -> dict:
    company.need("distribution", "The distribution gap list")
    f = _only(slots, "brand", "segment", "banner", "region")
    found = _keep(analytics.opportunities(100_000)["rows"], f)[:slots.get("top") or 10]
    if not found:
        raise NotUnderstood("There are no distribution gaps worth asking about there.")
    r = found[0]
    return {"rows": [{"Product": x["description"], "Where": x["market"], "Stocked now (%ACV)": round(x["acv"], 1), "Best markets (%ACV)": round(x["target_acv"], 1),
                      "Extra retail sales a year ($)": round(x["upside_annual"]), "First-year margin after fees ($)": round(x["year1_net_margin"])} for x in found],
            "answer": f"Ask {r['market']} to stock {r['description']} more widely: it is in {r['acv']:.0f}% of the market there against {r['target_acv']:.0f}% in its best markets, "
                      f"worth about {money(r['upside_annual'])} a year in retail sales.",
            "understood": f"distribution gaps{_where(f)}, biggest first-year margin first"}


def _oos(text: str, slots: dict) -> dict:
    f = _only(slots, "banner", one=True)
    v = availability.view(f["banner"][0] if f else "All")
    s, now = v["summary"], v["out_now"]
    history = not now or bool(re.search(r"\b(most|often|lost|cost\w*|were|was|year|worst)\b", text))
    rows = [{"Retailer": r["banner"], "Region": r["region"], "Product": r["description"], "Times out": r["outages"], "Stores": r["stores"], "Lost sales ($)": round(r["lost_dollars"])}
            for r in v["by_item"]] if history else [
           {"Retailer": r["banner"], "Store": r["store"], "Product": r["description"], "Weeks out": r["weeks"], "Lost sales ($)": round(r["lost_dollars"])} for r in now]
    return {"rows": rows, "answer": f"{s['out_now'] or 'No'} product{'s are' if s['out_now'] != 1 else ' is'} out of stock in a store now. Over the latest 52 weeks it happened {s['outages_52']} time{'s' * (s['outages_52'] != 1)} "
                                    f"and cost about {money(s['lost_52'])} of sales. Store data comes from {' and '.join(v['coverage']['retailers'])} only.",
            "understood": f"{'out-of-stocks, latest 52 weeks' if history else 'out of stock now'}{_where(f)}"}


def _switching(text: str, slots: dict) -> dict:
    company.need("switching", "Where shoppers go")
    f = _only(slots, "brand")
    brands = f.get("brand") or company.profile()["our_brands"]
    found = sorted((r for r in analytics.panel()["switching"] if r["from_brand"] in brands), key=lambda r: (brands.index(r["from_brand"]), -r["share_pct"]))
    if not found:
        raise NotUnderstood(f"The household panel has nothing on shoppers leaving {', '.join(brands)}.")
    first = {r["from_brand"]: r for r in reversed(found)}
    return {"rows": [{"Left": r["from_brand"], "Went to": r["to_brand"], "Share of what was lost (%)": r["share_pct"], "Where": r["region"], "Period": r["comparison"]} for r in found],
            "answer": " ".join(f"What {b} lost went mostly to {first[b]['to_brand']} ({first[b]['share_pct']:.0f}%)." for b in brands if b in first),
            "understood": f"where shoppers leaving {' and '.join(brands)} went"}


def _market(text: str, slots: dict) -> dict:
    _only(slots)
    o = analytics.overview()
    us, them, pts = 100 * o["our_yoy"], 100 * o["cat_yoy"], o["our_share_chg_pts"]
    way = lambda x: f"{'up' if x >= 0 else 'down'} {abs(x):.1f}%"                            # noqa: E731
    return {"rows": [{"Measure": "Sales against a year earlier (%)", "Us": round(us, 1), "Whole market": round(them, 1)},
                     {"Measure": "Dollar share (%)", "Us": round(100 * o["our_share_l52"], 1), "Whole market": 100},
                     {"Measure": "Change in share (points)", "Us": round(pts, 1), "Whole market": None}],
            "answer": f"We are doing {'better' if us > them else 'worse'} than the market: our sales are {way(us)} and the whole market is {way(them)}, "
                      f"so our share {'rose' if pts >= 0 else 'fell'} {abs(pts):.1f} points to {100 * o['our_share_l52']:.1f}%.",
            "understood": "our sales against the whole market, latest 52 weeks against a year earlier"}


def _prices(text: str, slots: dict) -> dict:
    f = _only(slots, "brand", "segment")
    brands = set(f.get("brand", []))
    mine = brands & set(company.profile()["our_brands"])
    gaps = [g for g in analytics.pricing()["gaps"] if g["segment"] in f.get("segment", [g["segment"]])
            and g["our_brand"] in (mine or [g["our_brand"]]) and g["competitor"] in (brands - mine or [g["competitor"]]) and g["price_index"]]
    if not gaps:
        raise NotUnderstood("There are no competitor prices to compare with there.")
    gaps.sort(key=lambda g: g["price_index"], reverse=not slots.get("low"))
    dear, g = sum(x["price_index"] > 100.5 for x in gaps), gaps[0]
    return {"rows": [{"Segment": x["segment"], "Our brand": x["our_brand"], "Our price ($)": round(x["our_price"], 2), "Competitor": x["competitor"],
                      "Their price ($)": round(x["competitor_price"], 2), "Price index": round(x["price_index"])} for x in gaps[:slots.get("top")]],
            "answer": f"Our price is higher in {dear} of {len(gaps)} comparisons. {'The lowest' if slots.get('low') else 'The widest gap'} is {g['our_brand']} {g['segment']} at ${g['our_price']:.2f} "
                      f"against ${g['competitor_price']:.2f} for {g['competitor']}.",
            "understood": f"our regular price against competitors{_where(f)} (index 100 = the same price)"}


def _stores(text: str, slots: dict) -> dict:
    f = _only(slots, "banner", "region", one=True)
    if slots.get("metric") not in (None, "dollars"):
        raise NotUnderstood("For single stores I have our sales, not that measure.")
    v = stores.scorecard(f.get("banner", ["All"])[0], f.get("region", ["All"])[0])
    change = slots.get("change")
    key = "yoy_pct" if change else "dollars_l52"
    found = [r for r in v["stores"] if r["status"] != "no_data" and r[key] is not None]
    if not found:
        raise NotUnderstood("There is no store data there.")
    found.sort(key=lambda r: r[key], reverse=not (change == "down" or slots.get("low")))
    r, s = found[0], v["summary"]
    lead = (f"{r['store']} ({r['banner']}, {r['region']}) {'fell' if r['yoy_pct'] < 0 else 'grew'} {abs(100 * r['yoy_pct']):.1f}% on a year earlier." if change
            else f"{r['store']} ({r['banner']}, {r['region']}) sells the {'least' if slots.get('low') else 'most'} of our products: {money(r['dollars_l52'])} in the latest 52 weeks.")
    return {"rows": [{"Store": x["store"], "Retailer": x["banner"], "Region": x["region"], "Our sales ($)": round(x["dollars_l52"]),
                      "Change on a year earlier (%)": None if x["yoy_pct"] is None else round(100 * x["yoy_pct"], 1)} for x in found[:slots.get("top") or 10]],
            "answer": f"{lead} {s['with_data']} of {s['stores']} stores sent data.",
            "understood": f"our sales by store{_where(f)}, latest 52 weeks"}


ANSWERS = {"spend": _spend, "promo": _promo, "forecast": _forecast, "alerts": _alerts, "gaps": _gaps, "oos": _oos, "switching": _switching,
           "market": _market, "prices": _prices, "stores": _stores}


def answer(name: str, text: str, slots: dict) -> dict:
    try:
        out = ANSWERS[name](text, slots)
    except NotUnderstood:
        raise
    except ValueError as e:                                # a file this page needs isn't loaded, or has nothing on that name
        raise NotUnderstood(str(e).rstrip(".") + ".") from None
    href, label = PAGE[name]
    return {**out, "columns": list(out["rows"][0]) if out["rows"] else [], "row_count": len(out["rows"]), "page": {"href": href, "label": label},
            "how": f"The same calculation as the {label} page"}


def catalogue(vocab: dict) -> list[tuple[str, str]]:
    """Questions that work on this data, each with the words that call for it."""
    p = company.profile()
    st, ours = p["start"], p["our_brands"]
    segment, region = st["segment"], st["region"]
    rival = next((b for b in p["competitors"] + p["private_label_brands"]), None)
    has = lambda *feeds: not any(company.lacks(x) for x in feeds)                           # noqa: E731
    out = []
    out += [("market category better worse doing competitors business performance", "are we doing better or worse than the market"),
            ("retailer call week today action problem urgent help customer", "which retailer needs a call this week"),
            ("sales total sell product products item best how many list", "top 5 products by sales for our brands"),
            ("forecast future next tomorrow predict expect plan year", "what will our sales be next month"),
            ("share brand market competitor winning", "share by brand last 13 weeks"),
            ("why drop down fall losing loss decline worse retailer", "which retailer is losing the most of our sales"),
            ("month monthly time trend season date year quarter average daily day", "our sales by month"),
            ("price prices cost expensive cheap competitor competitors average", f"average price of {segment} by brand")]
    if has("promotions"):
        out += [("profit margin money pay roi promotion promotions deal earn gain loss lose", "did our promotions make money"),
                ("profit loss lose lost money promotion promotions worst bad", "which promotions lost the most money"),
                ("trade spend spending cost budget promotion profit expense", "how much are we spending on trade"),
                ("percent promotion promotions deal discount average", "what percent of our sales are on promotion")]
    if has("distribution"):
        out.append(("distribution stock stocked list opportunity grow gap expand new", "where are our biggest distribution gaps"))
    if has("pos"):
        out += [("store stores shop location top", "top 5 stores by sales"), ("stock out empty shelf available inventory supply", "which products are out of stock")]
    if has("switching") and ours:
        out.append(("shopper shoppers customer customers leave switch loyal household people", "where do shoppers go when they leave our brands"))
    if rival and ours:
        out.append(("compare versus vs against competitor competitors rival", f"compare {ours[0]} and {rival} in {region}"))
    out.append(("share month time brand always trend", "our share by month"))
    out.append(("exclude excluding without except not other", f"share by brand excluding {region}"))
    out.append(("over above under below more less than", "products with sales over $100K"))
    return out


def suggest(question: str, slots: dict, vocab: dict) -> list[str]:
    """Three to five questions that can be answered, closest to the words typed first."""
    words = {w for w in re.findall(r"[^\W\d_]+", question.lower())}
    f = slots.get("filters", {})
    named = []
    for field, ask in (("segment", "sales of {} by brand"), ("banner", "our sales at {} by product"), ("region", "share by brand in {}"), ("brand", "sales of {} by retailer")):
        named += [ask.format(v) for v in f.get(field, [])[:1]]
    ranked = sorted(((len(words & set(keys.split())), -i, q) for i, (keys, q) in enumerate(catalogue(vocab))), reverse=True)
    near = [q for n, _i, q in ranked if n]
    rest = [q for n, _i, q in ranked if not n]
    picks = [q for q in dict.fromkeys([*named[:2], *near]) if q != question.strip().lower().rstrip("?")][:5]
    return picks + [q for q in rest if q not in picks][:max(0, 4 - len(picks))]
