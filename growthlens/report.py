"""Automated weekly report (feature I): PDF + Excel.

Every number is computed here from the model. The written commentary is built
from templates filled with those numbers. If an LLM is switched on, it may only
rephrase: any number in its text that is not in the facts we gave it makes us
throw the rephrasing away and keep the template text.

Run:  python -m growthlens.report        (or `make report`, or POST /api/report)
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from . import alerts, analytics, company, config

INK, MUTED, OURS, PL, OTHER = "#1f2a30", "#66737a", "#b4532a", "#2f6f8f", "#a9b4b9"


def pct(x, d=1):
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:+.{d}f}%"


money = analytics.money


# ------------------------------------------------------------------ facts
def build_facts() -> dict:
    o = analytics.overview()
    sh = analytics.share()
    pr = analytics.pricing()
    sales_b = pd.DataFrame(analytics.sales("brand", "all")["by"])
    banner = pd.DataFrame(analytics.sales("banner", "ours")["by"])
    trend = pd.DataFrame(analytics.sales("brand", "ours")["trend"])
    portfolio = analytics.promo_portfolio(52)
    promos = pd.DataFrame(portfolio["events"])
    opp = pd.DataFrame(analytics.opportunities(5)["rows"])
    qual = analytics.quality()
    l4 = trend.tail(4)
    return {
        "overview": o,
        "l4_dollars": float(l4.dollars.sum()), "l4_yoy": float(l4.dollars.sum() / l4.dollars_ya.sum() - 1),
        "share_change": sh["change"], "switching": sh["switching"],
        "elasticity": pr["elasticity"], "price_gaps": pr["gaps"], "price_margin": pr.get("margin"),
        "price_line": (pr["brand"], pr["segment"]), "company": company.profile(),
        "sales_by_brand": sales_b, "sales_by_banner": banner, "trend": trend,
        "promos": promos, "promo_portfolio": portfolio, "opportunities": opp, "quality": qual,
        "coming_up": coming_up(o["latest_week"]),
        "alerts": alerts.evaluate()["alerts"],
    }


def not_measured() -> list[str]:
    """What the market data can't say, so a missing section doesn't read as "nothing happened"."""
    return [line for k, line in (
        ("promotions", "The market data doesn't mark promotions, so lift, trade spend and price sensitivity aren't measured, "
                       "and price or sales changes can be deals."),
        ("distribution", "The market data has no distribution (%ACV), so listing gaps and the assortment review aren't measured."),
    ) if company.lacks(k)]


def private_label_line(f: dict) -> str:
    o, ch = f["overview"], f["share_change"]
    if o["pl_share_l52"] is None:
        return "There is no private label in the data."
    top = max(ch, key=lambda r: r["share_chg_pts"] if r["share_chg_pts"] is not None else -99)
    gaining = top["brand"] in f["company"]["private_label_brands"] and top["share_chg_pts"] > 0
    return (f"Private label share is {o['pl_share_l52'] * 100:.1f}% ({(o['pl_share_chg_pts'] or 0):+.1f} pts)"
            + (", the biggest gainer in the category." if gaining else "."))


def coming_up(latest_week: str, weeks: int = 6, region: str | None = None) -> list[dict]:
    """Holiday weeks in the next `weeks` weeks for one region, with the segment that moves most."""
    region = region or company.profile()["start"]["region"]
    start = pd.Timestamp(latest_week)
    end = start + pd.Timedelta(weeks=weeks)
    out = []
    for y in sorted({start.year, end.year}):
        for w in analytics.planning_calendar(region, y)["weeks"]:
            if start < pd.Timestamp(w["week_ending"]) <= end:
                seg = max(w["effects"], key=lambda k: abs(w["effects"][k]))
                out.append({"week_ending": w["week_ending"], "label": w["label"], "segment": seg,
                            "effect": w["effects"][seg], "region": region})
    return out


def insights(f: dict) -> list[str]:
    o = f["overview"]
    out = [
        f"Week ending {o['latest_week']}: our sales were {money(o['latest_week_dollars'])}, "
        f"{pct(o['latest_week_yoy'])} vs the same week last year. Latest 4 weeks: {money(f['l4_dollars'])}, "
        f"{pct(f['l4_yoy'])} vs a year ago.",
        f"Latest 52 weeks, like-for-like: our sales {pct(o['our_yoy'])} while the category moved {pct(o['cat_yoy'])}. "
        f"Our dollar share ({o['our_brands']}) is {o['our_share_l52'] * 100:.1f}% ({o['our_share_chg_pts']:+.1f} pts).",
        private_label_line(f) + (
            f" {o['lfl_excluded_market_weeks']} market-weeks without a prior-year match were left out "
            f"({o['lfl_excluded_markets']})." if o["lfl_excluded_market_weeks"] else ""),
    ]
    e = f["elasticity"]
    if e and e["elasticity"] < 0:              # a positive one isn't a price effect worth repeating
        m = f.get("price_margin") or {}
        paid = "it still paid in margin" if m and m["margin_change_pct"] > 0 else "it didn't pay in margin"
        tail = (f" In regular weeks {paid}: units {m['units_change_pct'] * 100:+.0f}%, margin "
                f"{m['margin_change_pct'] * 100:+.0f}% (about {money(m['margin_change_per_week'])} a week, before vs after, "
                "under our cost assumptions)." if m else "")
        brand, segment = f["price_line"]
        lead_in = (f"The {pd.Timestamp(m['change_week']):%B} price increase cost volume: on " if m
                   else "Price: on ")
        out.append(f"{lead_in}{brand} {segment.lower()}, each 1% on the shelf price loses about "
                   f"{-e['elasticity']:.1f}% of units (elasticity {e['elasticity']:.2f}, 95% range {e['ci_low']:.2f} to "
                   f"{e['ci_high']:.2f})." + tail)
    pp = f["promo_portfolio"]["summary"]
    if pp:
        out.append(f"Promotions, all our items in all markets, latest 52 weeks ({pp['events']} events): median lift "
                   f"{pp['median_lift_pct'] * 100:.0f}% against a median break-even lift of "
                   f"{pp['median_breakeven_lift'] * 100:.0f}%, so {pp['events_paying_back']} paid back. Trade spend "
                   f"{money(pp['total_spend'])} bought {money(pp['total_incremental_margin'])} of extra margin. "
                   f"Net of sales taken from our own other items, the median lift is {pp['median_net_lift_pct'] * 100:.0f}%. "
                   f"The retailer came out {money(pp['retailer_gain'])} on the same events, and {pp['win_win_events']} had a "
                   "funding share that would have left both sides ahead; the planner proposes "
                   f"{f['company']['next_year']} events where both win.")
    if len(f["opportunities"]):
        top = f["opportunities"].iloc[0]
        out.append(f"Biggest listing gap: {top.description} at {top.market}. It's in stores doing {top.acv:.0f}% of "
                   f"the market's sales, against {top.target_acv:.0f}% in its best markets. Closing the gap is worth "
                   f"about {money(top.upside_annual)} a year in retail sales, or about {money(top.year1_net_margin)} "
                   "of year-1 net margin to us after the retailer's margin and a listing fee.")
    out += not_measured()
    if f.get("coming_up"):
        parts = [f"week ending {c['week_ending']}, {c['label']} ({c['segment']} {c['effect'] * 100:+.0f}% in a normal year)"
                 for c in f["coming_up"]]
        out.append(f"Coming up in {f['coming_up'][0]['region']}: " + "; ".join(parts) +
                   ". Baselines already expect these weeks, so a holiday dip won't read as a failed promo.")
    dnq = f["overview"]["do_not_quote"]
    out.append(f"Data quality: {len(f['quality']['issues'])} issues logged, {sum(i['severity'] == 'high' for i in f['quality']['issues'])} high severity. "
               + ("Don't quote: " + "; ".join(dnq) + "." if dnq else "Nothing to hold back this week."))
    return out


def llm_rephrase(lines: list[str]) -> tuple[list[str], str]:
    """Optional. Rejects any rewrite that introduces a number we did not supply."""
    if not os.getenv("ANTHROPIC_API_KEY") or os.getenv("GL_REPORT_LLM", "off") != "on":
        return lines, "Commentary written from templates (no LLM)."
    import httpx
    allowed = set(re.findall(r"\d+(?:\.\d+)?", " ".join(lines)))
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30,
                       headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                       json={"model": os.getenv("GL_LLM_MODEL", "claude-sonnet-5-5"), "max_tokens": 900,
                             "messages": [{"role": "user", "content":
                                 "Rephrase each line for a sales director, one line each, same order. "
                                 "Use ONLY numbers that appear in the lines. Lines:\n" + "\n".join(lines)}]})
        new = [l.strip("- ").strip() for l in r.json()["content"][0]["text"].splitlines() if l.strip()]
        used = set(re.findall(r"\d+(?:\.\d+)?", " ".join(new)))
        if len(new) != len(lines) or not used <= allowed:
            return lines, "LLM rewrite rejected (new or missing numbers); template text kept."
        return new, "Commentary rephrased by an LLM; every number checked against the computed facts."
    except Exception as exc:  # network, quota, parsing: never block the report
        return lines, f"LLM unavailable ({type(exc).__name__}); template text kept."


LIMITATIONS = [
    "[Assumption] All data is synthetic, generated for this demo. It mimics NielsenIQ-style, Numerator-style, "
    "retailer POS and shipment formats; none of it is real." if config.IS_DEMO else
    "[Confirmed] Figures come only from the files loaded for this company; Data quality lists what was left out.",
    "[Assumption] Latest 52 weeks vs prior 52 weeks is like-for-like: a market-week counts only if that market also "
    "has data 364 days away. Share is dollar share.",
    f"[Assumption] Promo baseline = median of the {config.ASSUMPTIONS['baseline_window_weeks']} prior clean weeks "
    f"(no promo, not in the {config.ASSUMPTIONS['post_promo_weeks']} week(s) after one, no competitor or sibling promo) "
    "after taking out season, holidays, weather, regular price and distribution, then put back for the promo week. "
    + ("The settings are chosen by make tune on held-out weeks. " if config.TUNED_PATH.exists() else
       "The settings are defaults; make tune can choose better ones from this data. ") +
    "Each lift and ROI carries a rough 95% range.",
    f"[Assumption] Promo ROI uses a {config.ASSUMPTIONS['gross_margin_pct']:.0%} gross margin, "
    f"{config.ASSUMPTIONS['retailer_margin_pct']:.0%} retailer margin, a ${config.ASSUMPTIONS['promo_fixed_fee']:,.0f} "
    f"fixed fee per event per market, and {config.ASSUMPTIONS['trade_funded_pct']:.0%} of the discount funded by us. "
    "ROI is driven by these settings, so the report also shows each event's break-even lift and break-even funding share.",
    f"[Assumption] The post-promo dip counts the {config.ASSUMPTIONS['post_promo_weeks']} week(s) after a promo. "
    "Units taken from our other items and from competitors are measured as pooled switching rates; the retailer's "
    "side is its category margin less its share of the discount. Stale returns and store traffic are not modelled.",
    f"[Assumption] Elasticity comes from {'one price step per item' if config.IS_DEMO else 'the price changes in the data'}; other events in the same weeks could bias it. "
    "The interval uses Newey-West errors."
    + (" Recovering the generator's true value is a sanity check, not proof." if config.IS_DEMO else ""),
    "[Assumption] The price-increase margin check compares regular weeks 26 weeks before and after, with unit cost "
    "held flat. It is not adjusted for trend or season.",
    "[Confirmed] Missing weeks are not imputed (see Data quality). Totals for those weeks are understated.",
    "[Estimate] Out-of-stocks are inferred from store POS (an item that stopped selling in a store that kept selling "
    "everything else), only for the retailers that send it; there are no inventory feeds. Lost sales are expected "
    "minus actual units at the store's recent price. Shelf changes are not in the data.",
]


# ------------------------------------------------------------------ charts
def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=8)


def charts(f: dict, outdir) -> dict:
    paths = {}
    t = f["trend"].copy()
    t["week_ending"] = pd.to_datetime(t.week_ending)
    fig, ax = plt.subplots(figsize=(7, 2.6), dpi=150)
    ax.plot(t.week_ending, t.dollars / 1e3, color=OURS, lw=1.8, label="Latest 52 weeks")
    ax.plot(t.week_ending, t.dollars_ya / 1e3, color=OTHER, lw=1.4, label="Year ago")
    ax.set_ylabel("Our sales, $K / week", color=MUTED, fontsize=8)
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout()
    paths["trend"] = outdir / "chart_trend.png"
    fig.savefig(paths["trend"])
    plt.close(fig)

    sc = pd.DataFrame(f["share_change"]).sort_values("share_chg_pts")
    fig, ax = plt.subplots(figsize=(7, 2.3), dpi=150)
    colors = [OURS if o else PL if b in f["company"]["private_label_brands"] else OTHER for o, b in zip(sc.is_ours, sc.brand)]
    ax.barh(sc.brand, sc.share_chg_pts, color=colors)
    ax.axvline(0, color=MUTED, lw=0.8)
    for y, v in enumerate(sc.share_chg_pts):
        ax.text(v + (0.05 if v >= 0 else -0.05), y, f"{v:+.1f}", va="center",
                ha="left" if v >= 0 else "right", fontsize=8, color=INK)
    ax.set_xlabel("Dollar share change, pts (L52 vs P52)", color=MUTED, fontsize=8)
    _style(ax)
    fig.tight_layout()
    paths["share"] = outdir / "chart_share.png"
    fig.savefig(paths["share"])
    plt.close(fig)
    return paths


# ------------------------------------------------------------------ writers
def write_pdf(f: dict, lines: list[str], how: str, paths: dict, out) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13, textColor=colors.HexColor(INK))
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor(MUTED))
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, textColor=colors.HexColor(INK))
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=colors.HexColor(INK), spaceBefore=10)

    def table(df, cols, fmts, widths, headers, num_from=1):
        cell = ParagraphStyle("c", parent=body, fontSize=7.5, leading=9.5)
        data = [headers] + [[Paragraph(escape(fmts[i](r[c])), cell) if i < num_from else fmts[i](r[c])
                             for i, c in enumerate(cols)] for _, r in df.iterrows()]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(MUTED)),
                               ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor(MUTED)),
                               ("ALIGN", (num_from, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    day = lambda x: str(pd.Timestamp(x).date())
    p0 = lambda x: f"{x * 100:.0f}%"

    o = f["overview"]
    story = [Paragraph(f"{escape(f['company']['name'])}: weekly growth report", h1),
             Paragraph(f"Week ending {o['latest_week']}. Generated {datetime.now():%Y-%m-%d %H:%M}.", small),
             Paragraph(f"<b>{escape(company.label())}</b>", small), Spacer(1, 8),
             Paragraph("Headlines", h2)]
    story += [Paragraph(f"&bull; {escape(l)}", body) for l in lines]
    story += [Paragraph(how, small), Paragraph("Since the last report", h2)]
    story += [Paragraph(f"&bull; {l}", body) for l in f["since_last"]]
    story += [Paragraph("KPI alerts", h2)]
    if f["alerts"]:
        story += [Paragraph(f"&bull; <b>{a['severity'].upper()}</b> ({a['status']}"
                            f"{', owner ' + escape(a['owner']) if a.get('owner') else ''}): {escape(a['message'])}", body)
                  for a in f["alerts"]]
    else:
        story += [Paragraph("No KPI alert is firing this week.", body)]
    story += [Paragraph(f"Rules and thresholds: {config.rel(alerts.RULES_PATH)}.", small)]
    story += [
              KeepTogether([Paragraph("Our sales vs year ago", h2),
                            Image(str(paths["trend"]), width=7 * inch, height=2.6 * inch)]),
              KeepTogether([Paragraph("Who gained and lost share", h2),
                            Image(str(paths["share"]), width=7 * inch, height=2.3 * inch)])]
    bb = f["sales_by_banner"]
    story += [Paragraph("Our sales by retailer, latest 52 weeks", h2),
              table(bb, ["name", "dollars_l52", "yoy_pct", "contribution_pct"],
                    [str, money, pct, pct], [2.6 * inch, 1.3 * inch, 1.1 * inch, 1.4 * inch],
                    ["Retailer", "Sales $ L52", "YoY", "Contribution to our change"])]
    p = f["promos"]
    if len(p):
        top = p.sort_values("roi").head(8)
        story += [Paragraph("Promotions, all our items and markets, latest 52 weeks: the 8 lowest ROI", h2),
                  table(top, ["segment", "market", "start", "depth_pct", "lift_pct", "breakeven_lift", "roi"],
                        [str, str, day, p0, p0, lambda x: "n/a" if x == float("inf") else f"{x * 100:.0f}%", p0],
                        [1.2 * inch, 1.9 * inch, 0.9 * inch, 0.7 * inch, 0.6 * inch, 0.8 * inch, 0.6 * inch],
                        ["Segment", "Market", "Start", "Discount", "Lift", "Break-even lift", "ROI"], num_from=3)]
    op = f["opportunities"]
    if len(op):
        story += [Paragraph("Top growth opportunities", h2),
                  table(op, ["description", "market", "acv", "target_acv", "upside_annual", "year1_net_margin"],
                        [str, str, lambda x: f"{x:.0f}", lambda x: f"{x:.0f}", money, money],
                        [2.2 * inch, 1.8 * inch, 0.5 * inch, 0.7 * inch, 0.8 * inch, 0.9 * inch],
                        ["Product", "Market", "%ACV", "Target", "Retail $/yr", "Year-1 net"], num_from=2)]
    issues = pd.DataFrame(f["quality"]["summary"])
    story += [Paragraph("Data quality", h2),
              table(issues, ["check_name", "severity", "source", "issues", "action"],
                    [str, str, str, str, str], [1.3 * inch, 0.7 * inch, 1.2 * inch, 0.5 * inch, 3.2 * inch],
                    ["Check", "Severity", "Source", "Issues", "Action"], num_from=5),
              Paragraph("Assumptions &amp; limitations", h2)]
    story += [Paragraph(f"&bull; {l}", body) for l in LIMITATIONS]
    doc = SimpleDocTemplate(str(out), pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.6 * inch, bottomMargin=0.6 * inch, title="Weekly growth report")
    doc.build(story)


def write_excel(f: dict, lines: list[str], out) -> None:
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        pd.DataFrame({"Headlines": lines + ["", "Since the last report:"] + f["since_last"] + ["", company.label()]}
                     ).to_excel(xw, sheet_name="Headlines", index=False)
        al = pd.DataFrame(f["alerts"], columns=["severity", "status", "label", "scope", "value", "threshold",
                                                "message", "first_week", "owner", "note"])
        al.to_excel(xw, sheet_name="KPI alerts", index=False)
        f["trend"].to_excel(xw, sheet_name="Weekly trend", index=False)
        f["sales_by_brand"].to_excel(xw, sheet_name="Sales by brand", index=False)
        f["sales_by_banner"].to_excel(xw, sheet_name="Our sales by retailer", index=False)
        pd.DataFrame(f["share_change"]).to_excel(xw, sheet_name="Share change", index=False)
        pd.DataFrame(f["price_gaps"]).to_excel(xw, sheet_name="Price gaps", index=False)
        f["promos"].to_excel(xw, sheet_name="Promotions L52", index=False)
        f["opportunities"].to_excel(xw, sheet_name="Opportunities", index=False)
        pd.DataFrame(f["quality"]["issues"]).to_excel(xw, sheet_name="Data quality", index=False)
        pd.DataFrame({"Assumptions & limitations": LIMITATIONS}).to_excel(xw, sheet_name="Assumptions", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    60, max(10, max(len(str(c.value or "")) for c in col[:50]) + 2))


SNAPSHOT_KEYS = [  # (key, label, format)
    ("latest_week", "Latest week in the data", str),
    ("our_share_l52", "Our dollar share, latest 52 weeks", lambda v: f"{v * 100:.1f}%"),
    ("pl_share_l52", "Private label share, latest 52 weeks", lambda v: f"{v * 100:.1f}%"),
    ("latest_week_dollars", "Our sales, latest week", money),
    ("promo_events_paying_back", "Promo events that paid back (52 weeks)", str),
    ("dq_new", "New data issues", str),
    ("dq_open", "Open data issues (new + recurring + acknowledged)", str),
    ("dq_resolved", "Data issues resolved", str),
    ("alerts_firing", "KPI alerts firing", str),
    ("alerts_high", "High-severity KPI alerts", str),
]


def snapshot(f: dict) -> dict:
    from . import register
    o, pp, c = f["overview"], f["promo_portfolio"]["summary"], register.counts()
    return {"taken_at": datetime.now().isoformat(timespec="seconds"), "latest_week": o["latest_week"],
            "our_share_l52": o["our_share_l52"], "pl_share_l52": o["pl_share_l52"],
            "latest_week_dollars": o["latest_week_dollars"],
            "promo_events_paying_back": pp.get("events_paying_back"),
            "dq_new": c.get("new", 0), "dq_resolved": c.get("resolved", 0),
            "dq_open": c.get("new", 0) + c.get("recurring", 0) + c.get("acknowledged", 0),
            "alerts_firing": len(f["alerts"]),
            "alerts_high": sum(a["severity"] == "high" for a in f["alerts"])}


def since_last(now: dict) -> list[str]:
    """Compare with the previous report's snapshot (Council 3: 'what changed since last Monday')."""
    snaps = sorted(config.RUNS_DIR.glob("kpis_*.json"))
    if not snaps:
        return ["First report: nothing to compare with yet."]
    prev = json.loads(snaps[-1].read_text())
    out = []
    for key, label, fmt in SNAPSHOT_KEYS:
        a, b = prev.get(key), now.get(key)
        if a is None or b is None or fmt(a) == fmt(b):
            continue
        out.append(f"{label}: {fmt(a)} → {fmt(b)}")
    when = prev["taken_at"].replace("T", " ")[:16]
    return [f"Compared with the report of {when}:"] + (out or ["No change in the headline numbers or the data-issue counts."])


def write_sales_pdf(f: dict, tp: dict, out) -> None:
    """Sales edition: one card per retailer in plain sentences. No SQL, no statistics."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14, textColor=colors.HexColor(INK))
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor(MUTED))
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, textColor=colors.HexColor(INK))
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, textColor=colors.HexColor(INK), spaceBefore=12)
    o = f["overview"]
    story = [Paragraph(f"Retailer talking points, week ending {o['latest_week']}", h1),
             Paragraph("Sales edition of the Monday report. " + (
                 "SYNTHETIC DEMO DATA for a fictional bakery; NielsenIQ-style and Numerator-style files, not real data."
                 if config.IS_DEMO else escape(company.label())), small), Spacer(1, 8),
             Paragraph(f"Across all tracked retailers our sales are {pct(o['our_yoy'])} like-for-like against a category at "
                       f"{pct(o['cat_yoy'])}{'; private label is the brand gaining share' if (o['pl_share_chg_pts'] or 0) > 0 else ''}. "
                       + (f"Lead with premium ({escape(prem)}), ask" if (prem := f["company"]["premium_brand"]) else "Ask")
                       + " for the listings below, and ask for more retailer funding on promotions.", body)]
    for b in tp["banners"]:
        items = ListFlowable([ListItem(Paragraph(escape(p), body), leftIndent=12) for p in b["points"]], bulletType="bullet", start="•")
        block = [Paragraph(escape(b["banner"]), h2), items]
        if b["do_not_quote"]:
            block.append(Paragraph("<b>Don't quote:</b> " + escape("; ".join(b["do_not_quote"])), small))
        story.append(KeepTogether(block))
    story += [Spacer(1, 12), Paragraph("Figures come from the same model as the full report. Sales upside is retail sales a year; "
                                       "it is a ranking aid, not a forecast.", small)]
    SimpleDocTemplate(str(out), pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                      topMargin=0.7 * inch, bottomMargin=0.7 * inch, title="Retailer talking points").build(story)


def run() -> dict:
    f = build_facts()
    lines, how = llm_rephrase(insights(f))
    snap = snapshot(f)
    f["since_last"] = since_last(snap)
    week = f["overview"]["latest_week"]
    outdir = config.REPORT_DIR / week
    outdir.mkdir(parents=True, exist_ok=True)
    paths = charts(f, outdir)
    pdf, xlsx = outdir / f"weekly_report_{week}.pdf", outdir / f"weekly_report_{week}.xlsx"
    write_pdf(f, lines, how, paths, pdf)
    write_excel(f, lines, xlsx)
    sales = outdir / f"sales_talking_points_{week}.pdf"
    write_sales_pdf(f, analytics.talking_points(), sales)
    meta = {"week": week, "pdf": config.rel(pdf), "xlsx": config.rel(xlsx), "sales_pdf": config.rel(sales),
            "headlines": lines, "commentary": how, "since_last": f["since_last"],
            "alerts": {"firing": snap["alerts_firing"], "high": snap["alerts_high"]},
            "generated_at": datetime.now().isoformat(timespec="seconds")}
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RUNS_DIR / f"kpis_{datetime.now():%Y%m%d-%H%M%S%f}.json").write_text(json.dumps(snap, indent=2))
    (outdir / "report.json").write_text(json.dumps(meta, indent=2))
    (config.REPORT_DIR / "latest.json").write_text(json.dumps(meta, indent=2))
    return meta


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
