"""Buyer deck: an editable PowerPoint for a meeting with one retailer's buyer.

    python -m growthlens.deck "ValuMax"         -> exports/decks/buyer_deck_valumax_<week>.pptx
    GET /api/deck?banner=ValuMax                 -> the same file, downloaded

Nine slides, native (editable) charts, talking points in the speaker notes:
  1 title  2 where we stand + the three asks  3 the category at this retailer
  4 our sales and the 13-week forecast  5 our segments  6 promotions, from the retailer's side
  7 listings to ask for  8 our slower items and why they stay  9 the asks

The deck is written for the buyer, so it carries only what we would show them: sales, share,
the forecast, lift and the retailer's estimated margin from promotions, and listing upside in
their sales. Our own margins, promotion ROI and break-even funding stay out of the file
entirely, notes included, because decks get forwarded. So does our side of the assortment
review: what a cut would cost us and which item we would give up stay in the app.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from . import analytics, assortment, company, config
from . import forecast as fc
from .db import connect

OUT_DIR = config.EXPORT_DIR / "decks"

# Colours mirror the web app's tokens (web/app/globals.css).
INK, MUTED, LINE = "15181C", "5D656B", "E6E4DE"
OURS, OURS2, PL, COMP2 = "2F5D8A", "6E93B8", "C2702E", "B9C1C5"
POS, NEG, DARK, TINT, ON_DARK = "2E6B45", "B3261E", "161B1F", "EEF2F6", "AFC3D8"
HEAD, BODY = "Cambria", "Calibri"
W, H = Inches(13.333), Inches(7.5)
M = Inches(0.6)                                   # side margin
TOP = Inches(1.75)                                # where content starts under the title
PANEL_X = M + Inches(7.8)                         # right-hand panel next to a chart
PANEL_W = W - 2 * M - Inches(7.8)
PAD = Inches(0.3)


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h)


def money(x: float) -> str:
    a, s = abs(x), "−" if x < 0 else ""
    if a >= 1e6:
        return f"{s}${a / 1e6:.2f}M"
    if a >= 1e4:
        return f"{s}${a / 1e3:,.0f}K"
    if a >= 1e3:
        return f"{s}${a / 1e3:,.1f}K"
    return f"{s}${a:,.0f}"


def pct(x: float, d: int = 1, sign: bool = True) -> str:
    return f"{'+' if sign and x > 0 else '−' if x < 0 else ''}{abs(x) * 100:.{d}f}%"


def pts(x: float) -> str:
    return f"{'+' if x > 0.05 else '−' if x < -0.05 else ''}{abs(x):.1f} pts"


# ------------------------------------------------------------------ data
def banners() -> list[str]:
    return [str(b) for b in analytics.q("banner_scorecard", premium="").dropna(subset=["our_l52"]).banner]


def _df(sql: str, *params) -> pd.DataFrame:
    con = connect(read_only=True)
    try:
        return con.execute(sql, list(params)).df()
    finally:
        con.close()


def gather(banner: str) -> dict:
    """Every number the deck shows, for one retailer."""
    if banner not in banners():
        raise ValueError(f"Unknown retailer: {banner}")
    sc = analytics.q("banner_scorecard", premium=analytics.premium_brand()).set_index("banner").loc[banner]
    week = _df("SELECT max(week_ending) AS w FROM v_sales").w.iloc[0]

    share = _df("""
        SELECT brand, bool_or(is_ours) AS ours, bool_or(is_private_label) AS pl,
               sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS l52, sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS p52
        FROM v_sales WHERE banner = ? GROUP BY brand""", banner)
    share["share"] = share.l52 / share.l52.sum()
    share["share_chg_pts"] = (share.share - share.p52 / share.p52.sum()) * 100
    share = _top_brands(share.sort_values("share", ascending=False).reset_index(drop=True))

    segs = _df("""
        SELECT segment, sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS l52, sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS p52,
               bool_or(brand = ?) AS premium
        FROM v_sales WHERE banner = ? AND is_ours GROUP BY segment""", analytics.premium_brand(), banner)
    segs = segs[(segs.l52 > 0) & (segs.p52 > 0)]                    # sold in both years, so a change means something
    segs["yoy"] = segs.l52 / segs.p52 - 1
    segs = segs.nlargest(MAX_BARS, "l52").sort_values("yoy", ascending=False).reset_index(drop=True)

    f = next(s for s in fc.forecast("ours", "banner")["series"] if s["key"] == banner)
    ya = _df("SELECT week_ending, sum(dollars) AS d FROM v_sales WHERE banner = ? AND is_ours GROUP BY 1", banner)

    pf = pd.DataFrame(analytics.promo_portfolio(52)["events"])
    ev = pf[pf.market.str.startswith(banner + " - ")] if len(pf) else pf
    promo = (ev.groupby("segment").agg(events=("event", "size"), lift=("lift_pct", "median"), retailer_gain=("retailer_gain", "sum"))
             .reset_index().nlargest(MAX_BARS, "events").sort_values("retailer_gain", ascending=False).reset_index(drop=True)) if len(ev) else pd.DataFrame()

    opps = pd.DataFrame(analytics.opportunities(100)["rows"])
    gaps = (opps[(opps.banner == banner) & (opps.year1_net_margin > 0)].sort_values("upside_annual", ascending=False)
            .head(5).reset_index(drop=True)) if len(opps) else pd.DataFrame()

    dnq = [x for x in analytics.overview()["do_not_quote"] if x.lower().startswith(banner.lower())]
    try:
        assort = pd.DataFrame(assortment.review(banner)["items"])
    except company.NeedsData:                    # no distribution data: the deck leaves that slide out
        assort = None
    return {"co": company.profile(), "assort": assort, "banner": banner, "week": pd.Timestamp(week).date(), "sc": sc, "share": share, "segs": segs,
            "forecast": f, "weekly": dict(zip(pd.to_datetime(ya.week_ending), ya.d)),
            "events": ev, "promo": promo, "gaps": gaps, "do_not_quote": dnq}


MAX_BRANDS, MAX_BARS = 7, 12             # what fits on a slide


def _top_brands(share: pd.DataFrame) -> pd.DataFrame:
    """Our brands, private label and the biggest others, with the rest added up in one line."""
    if len(share) <= MAX_BRANDS:
        return share
    keep = share.assign(first=share.ours | share.pl).sort_values(["first", "share"], ascending=False).head(MAX_BRANDS - 1).index
    rest = share.drop(keep)
    others = pd.DataFrame([{"brand": f"{len(rest)} other brands", "ours": bool(rest.ours.any()), "pl": False, "l52": rest.l52.sum(),
                            "p52": rest.p52.sum(), "share": rest.share.sum(), "share_chg_pts": rest.share_chg_pts.sum()}])
    return pd.concat([share.loc[keep].sort_values("share", ascending=False), others], ignore_index=True)


def asks(d: dict) -> list[tuple[str, str]]:
    """The (headline, detail) asks the deck builds to, strongest first; at most three."""
    out = []
    g = d["gaps"]
    if len(g):
        products = list(dict.fromkeys(g.description))
        regions = list(dict.fromkeys(g.region))
        if len(products) == 1:
            head = f"List {_short(products[0], d)} in {_join(regions)}"
            detail = (f"About {money(g.upside_annual.sum())} a year in sales for {d['banner']}; "
                      "it is stocked well below where it sells best.")
        else:
            head = f"Fill {len(g)} listing gaps for {len(products)} of our items"
            detail = (f"About {money(g.upside_annual.sum())} a year in sales for {d['banner']}, "
                      f"starting with {_short(products[0], d)} in {g.region.iloc[0]}.")
        out.append((head, detail))
    p = d["promo"]
    if len(p) and (p.retailer_gain > 0).any():
        good, bad = p[p.retailer_gain > 0].segment.tolist(), p[p.retailer_gain <= 0].segment.tolist()
        out.append((f"Move promotion weeks toward {_join(good[:3])}",
                    "These promotions grew the category and earned you margin"
                    + (f"; deals on {_join(bad[-2:])} cost margin." if bad else ".")))
    if pd.notna(d["sc"].premium_yoy) and d["sc"].premium_yoy > 0:
        prem = d["segs"][d["segs"].premium]
        best = f" {prem.iloc[0].segment} {pct(prem.iloc[0].yoy, 0)}." if len(prem) else "."
        name = d["co"]["premium_brand"]
        out.append((f"More shelf space for {name}, our premium line",
                    f"{name} grew {pct(d['sc'].premium_yoy, 0)} here this year;{best}"))
    if not out:
        t = d["forecast"]["total"]
        out.append(("Agree the plan for the next 13 weeks",
                    f"We expect about {money(t['forecast'])} of sales here, if last year's promotion weeks repeat."))
    return out[:3]


def _short(desc: str, d: dict) -> str:
    """'Maple Hearth English Muffins 6 pk' -> 'English Muffins'. The premium brand keeps its name."""
    for b in sorted(d["co"]["our_brands"], key=len, reverse=True):
        if b != d["co"]["premium_brand"] and desc.startswith(b + " "):
            desc = desc[len(b) + 1:]
            break
    return re.sub(r"\s+[\d%][^\s]*\s*(g|pk|ct)?\b.*$", "", desc).strip()


def _count(n: int) -> str:
    return f"{ {2: 'two', 3: 'three', 4: 'four', 5: 'five'}.get(n, n) } brands"


def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


# ------------------------------------------------------------------ drawing helpers
def _text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, font=BODY, align=PP_ALIGN.LEFT,
          anchor=MSO_ANCHOR.TOP, name=None, spacing_after=0):
    """A text box. `runs`: a string, or a list of paragraphs, each a string or a list of (text, {opts})."""
    tb = slide.shapes.add_textbox(Emu(int(x)), Emu(int(y)), Emu(int(w)), Emu(int(h)))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing_after)
        for text, o in ([(para, {})] if isinstance(para, str) else para):
            r = p.add_run()
            r.text = text
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.name = o.get("font", font)
            r.font.color.rgb = rgb(o.get("color", color))
    return tb


def _box(slide, x, y, w, h, fill=TINT, name=None):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(int(x)), Emu(int(y)), Emu(int(w)), Emu(int(h)))
    if name:
        s.name = name
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    s.line.fill.background()
    s.shadow.inherit = False
    s.adjustments[0] = 0.06
    return s


def _slide(prs, title: str | None, d: dict, dark: bool = False):
    s = prs.slides.add_slide(prs.slide_layouts[6])                  # blank
    if dark:
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(DARK)
    if title:
        _text(s, M, Inches(0.45), W - 2 * M, Inches(1.1), title, size=32, bold=True, font=HEAD,
              color="FFFFFF" if dark else INK, anchor=MSO_ANCHOR.BOTTOM, name="Title")
    foot = (f"{d['co']['name']} · {d['banner']} · week ending {d['week']:%b %d, %Y}"
            + (" · synthetic demo data" if d["co"]["demo"] else ""))
    _text(s, M, Inches(6.95), Inches(9), Inches(0.3), foot, size=10, color=ON_DARK if dark else MUTED, name="Footer")
    _text(s, W - M - Inches(1), Inches(6.95), Inches(1), Inches(0.3), str(len(prs.slides)), size=10,
          color=ON_DARK if dark else MUTED, align=PP_ALIGN.RIGHT, name="Slide number")
    return s


def _notes(slide, text: str):
    slide.notes_slide.notes_text_frame.text = text


def _style_chart(chart, title: str | None = None, legend: bool = False):
    chart.font.name = BODY
    chart.font.size = Pt(12)
    chart.font.color.rgb = rgb(MUTED)
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(12)
    if title:
        chart.has_title = True
        tf = chart.chart_title.text_frame
        tf.text = title
        f = tf.paragraphs[0].runs[0].font
        f.size, f.bold, f.name = Pt(14), True, BODY
        f.color.rgb = rgb(INK)
    else:
        chart.has_title = False
    va, ca = chart.value_axis, chart.category_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb(LINE)
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    ca.format.line.color.rgb = rgb(COMP2)
    ca.has_major_gridlines = False
    for ax in (va, ca):
        ax.tick_labels.font.size = Pt(12)
        ax.tick_labels.font.color.rgb = rgb(MUTED)


def _hbar(slide, name, title, categories, values, colours, fmt):
    """Horizontal bar chart, largest first, values labelled, no value axis."""
    cd = CategoryChartData()
    cd.categories = list(categories)
    cd.add_series(title, [float(v) for v in values])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, M, TOP, Inches(7.4), Inches(4.9), cd)
    gf.name = name
    ch = gf.chart
    _style_chart(ch, title)
    ch.category_axis.reverse_order = True
    ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ch.category_axis.major_tick_mark = XL_TICK_MARK.NONE
    # Keynote ignores a deleted axis, so hide the value axis by blanking it instead.
    va = ch.value_axis
    va.has_major_gridlines = False
    va.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    va.major_tick_mark = va.minor_tick_mark = XL_TICK_MARK.NONE
    va.format.line.fill.background()
    lo, hi = min(min(values), 0), max(max(values), 0)
    span = (hi - lo) or 1
    va.minimum_scale = lo - 0.35 * span if lo < 0 else 0      # room for labels outside the bar ends
    va.maximum_scale = hi + 0.25 * span if hi > 0 else 0
    plot = ch.plots[0]
    plot.gap_width = 60
    for i, c in enumerate(colours):
        pt = plot.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(c)
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = fmt, False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(12)
    dl.font.color.rgb = rgb(INK)
    return ch


def _tick_skip(chart, every: int):
    """Label every n-th category (python-pptx has no property for it)."""
    ax = chart.category_axis._element
    nm = ax.find(qn("c:noMultiLvlLbl"))
    for tag in ("c:tickLblSkip", "c:tickMarkSkip"):
        el = etree.Element(qn(tag))
        el.set("val", str(every))
        if nm is not None:
            nm.addprevious(el)                                       # schema order: skips come before it
        else:
            ax.append(el)


def _stat(slide, x, y, w, h, value, label, detail, detail_colour=MUTED, name=None):
    _box(slide, x, y, w, h, name=name)
    _text(slide, x + PAD, y + Inches(0.25), w - 2 * PAD, Inches(0.8), value, size=40, bold=True, font=HEAD)
    _text(slide, x + PAD, y + Inches(1.1), w - 2 * PAD, Inches(0.35), label, size=14)
    _text(slide, x + PAD, y + Inches(1.45), w - 2 * PAD, Inches(0.6), detail, size=14, color=detail_colour)


def _numbered(slide, x, y, i, head, detail, w, dark=False):
    c = slide.shapes.add_shape(MSO_SHAPE.OVAL, Emu(int(x)), Emu(int(y)), Inches(0.5), Inches(0.5))
    c.name = f"Ask {i} number"
    c.fill.solid()
    c.fill.fore_color.rgb = rgb(OURS2 if dark else OURS)
    c.line.fill.background()
    c.shadow.inherit = False
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = str(i)
    r.font.size, r.font.bold, r.font.name = Pt(16), True, BODY
    r.font.color.rgb = rgb("FFFFFF")
    _text(slide, x + Inches(0.75), y + Inches(0.02), w - Inches(0.75), Inches(0.8), head, size=18, bold=True,
          color="FFFFFF" if dark else INK, name=f"Ask {i}")
    if detail:
        _text(slide, x + Inches(0.75), y + Inches(0.45), w - Inches(0.75), Inches(0.7), detail, size=14,
              color=ON_DARK if dark else MUTED, name=f"Ask {i} detail")


# ------------------------------------------------------------------ slides
def _title_slide(prs, d, the_asks):
    s = _slide(prs, None, d, dark=True)
    _text(s, M, Inches(2.0), Inches(10), Inches(0.4), "CATEGORY REVIEW", size=14, bold=True, color=ON_DARK)
    _text(s, M, Inches(2.5), Inches(11.5), Inches(1.9), [d["co"]["name"], f"and {d['banner']}"], size=44, bold=True,
          font=HEAD, color="FFFFFF", name="Title")
    _text(s, M, Inches(4.6), Inches(11), Inches(0.9),
          f"{'Bread and baked goods' if d['co']['demo'] else 'Our category' if d['co']['category'] == 'the category' else d['co']['category'].capitalize()}: the latest 52 weeks to {d['week']:%B %d, %Y}, and the next 13", size=18, color=ON_DARK)
    _notes(s, f"Category review with the {d['banner']} buyer. Goal: agree the {['one ask', 'two asks', 'three asks'][len(the_asks) - 1]} on the last slide. "
              "About 15 minutes, leaving time for their questions.")


def _summary_slide(prs, d, the_asks):
    sc, t = d["sc"], d["forecast"]["total"]
    s = _slide(prs, f"Where we stand at {d['banner']}", d)
    gap = Inches(0.3)
    cw = (W - 2 * M - 2 * gap) / 3
    _stat(s, M, TOP, cw, Inches(2.15), money(sc.our_l52), "Our sales, latest 52 weeks",
          f"{pct(sc.our_yoy)} on the year before", NEG if sc.our_yoy < 0 else POS, "Sales")
    _stat(s, M + cw + gap, TOP, cw, Inches(2.15), f"{sc.our_share * 100:.1f}%", "Our share of category sales",
          f"{pts(sc.our_share_chg_pts)} on the year before", NEG if sc.our_share_chg_pts < 0 else POS, "Share")
    _stat(s, M + 2 * (cw + gap), TOP, cw, Inches(2.15), money(t["forecast"]), "Forecast, next 13 weeks",
          f"{pct(t['vs_year_ago'])} against the same weeks last year", MUTED, "Forecast")
    _text(s, M, Inches(4.3), Inches(8), Inches(0.45), "Today we'd like to agree", size=20, bold=True, font=HEAD)
    for i, (head, _detail) in enumerate(the_asks, 1):
        _numbered(s, M + (i - 1) * (cw + gap), Inches(4.95), i, head, "", cw)
    notes = [f"Our sales here: {money(sc.our_l52)}, {pct(sc.our_yoy)} on the year before; share {sc.our_share * 100:.1f}% "
             f"({pts(sc.our_share_chg_pts)}).",
             f"Forecast for the next 13 weeks: {money(t['forecast'])}, likely {money(t['low'])} to {money(t['high'])}."]
    if d["do_not_quote"]:
        notes.append("Check before quoting (gaps in this retailer's data feeds): " + "; ".join(d["do_not_quote"]))
    _notes(s, "\n".join(notes))


def _category_slide(prs, d):
    sh = d["share"]
    ours_chg = float(sh[sh.ours].share_chg_pts.sum())
    pl_chg = float(sh[sh.pl].share_chg_pts.sum())
    title = (f"Private label gained {pl_chg:.1f} pts at {d['banner']} this year" if pl_chg > 0.5
             else f"Who sells {d['co']['category']} at {d['banner']}")
    s = _slide(prs, title, d)
    _hbar(s, "Brand share chart", "Share of category sales, latest 52 weeks", sh.brand, sh.share,
          [OURS if o else PL if p else COMP2 for o, p in zip(sh.ours, sh.pl)], "0.0%")
    _box(s, PANEL_X, TOP, PANEL_W, Inches(4.9), name="Share change panel")
    _text(s, PANEL_X + PAD, TOP + Inches(0.3), PANEL_W - 2 * PAD, Inches(0.4), "Change on the year before", size=16, bold=True)
    y = TOP + Inches(0.9)
    for r in sh.itertuples():
        _text(s, PANEL_X + PAD, y, PANEL_W - 2 * PAD - Inches(1.4), Inches(0.35), r.brand, size=14,
              color=OURS if r.ours else PL if r.pl else INK, bold=bool(r.ours or r.pl))
        _text(s, PANEL_X + PANEL_W - PAD - Inches(1.4), y, Inches(1.4), Inches(0.35), pts(r.share_chg_pts), size=14,
              color=POS if r.share_chg_pts > 0.05 else NEG if r.share_chg_pts < -0.05 else MUTED, align=PP_ALIGN.RIGHT)
        y += Inches(0.5)
    _text(s, PANEL_X + PAD, TOP + Inches(4.1), PANEL_W - 2 * PAD, Inches(0.5),
          [[(f"Our {_count(len(d['co']['our_brands']))} together  " if len(d["co"]["our_brands"]) > 1 else "Our brand  ", {"bold": True}), (pts(ours_chg), {"color": POS if ours_chg > 0 else NEG, "bold": True})]],
          size=14)
    _notes(s, f"Our brands' share moved {pts(ours_chg)}; {f'private label {pts(pl_chg)}' if sh.pl.any() else 'there is no private label in the data'}. "
              "Dollar share of the category at this retailer, latest 52 weeks against the 52 before.")


def _trend_slide(prs, d):
    f, t = d["forecast"], d["forecast"]["total"]
    hist, fut = f["history"], f["forecast"]
    s = _slide(prs, "Our sales, the last 52 weeks and the next 13", d)
    weeks = [pd.Timestamp(h["week_ending"]) for h in hist] + [pd.Timestamp(w["week_ending"]) for w in fut]
    year_ago = [d["weekly"].get(w - pd.Timedelta(days=364)) for w in weeks]
    cd = CategoryChartData()
    cd.categories = [w.strftime("%b %d, %Y") for w in weeks]
    cd.add_series("Our sales", [h["dollars"] for h in hist] + [None] * len(fut))
    cd.add_series("Same week last year", [None if v is None else float(v) for v in year_ago])
    cd.add_series("Forecast", [None] * (len(hist) - 1) + [hist[-1]["dollars"]] + [w["forecast"] for w in fut])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE, M, TOP, Inches(8.4), Inches(4.9), cd)
    gf.name = "Sales and forecast chart"
    ch = gf.chart
    _style_chart(ch, legend=True)
    ch.value_axis.tick_labels.number_format = '"$"#,##0,"K"'
    ch.value_axis.tick_labels.number_format_is_linked = False
    ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    vals = [h["dollars"] for h in hist] + [w["forecast"] for w in fut] + [v for v in year_ago if v is not None]
    step = 5000 if max(vals) < 100_000 else 25_000
    ch.value_axis.minimum_scale = max(0, (min(vals) * 0.8 // step) * step)   # start near the data, not at $0
    _tick_skip(ch, 13)
    for ser, colour, width, dash in zip(ch.plots[0].series, (OURS, COMP2, OURS2), (2.5, 1.5, 2.5), (None, None, MSO_LINE.DASH)):
        ser.smooth = False
        ser.marker.style = XL_MARKER_STYLE.NONE
        ser.format.line.color.rgb = rgb(colour)
        ser.format.line.width = Pt(width)
        if dash:
            ser.format.line.dash_style = dash

    x, w = M + Inches(8.8), W - 2 * M - Inches(8.8)
    _box(s, x, TOP, w, Inches(4.9), name="Forecast panel")
    _text(s, x + PAD, TOP + Inches(0.3), w - 2 * PAD, Inches(0.4), "Next 13 weeks", size=16, bold=True)
    _text(s, x + PAD, TOP + Inches(0.8), w - 2 * PAD, Inches(0.8), money(t["forecast"]), size=40, bold=True, font=HEAD)
    _text(s, x + PAD, TOP + Inches(1.6), w - 2 * PAD, Inches(0.7), f"Likely {money(t['low'])} to {money(t['high'])}",
          size=14, color=MUTED)
    _text(s, x + PAD, TOP + Inches(2.4), w - 2 * PAD, Inches(2.3), [
        [(pct(t["vs_year_ago"]), {"bold": True}), (" against the same weeks last year", {})],
        [("Assumes last year's promotion weeks repeat.", {"color": MUTED})],
    ], size=14, spacing_after=10)
    b = f["backtest"]
    _notes(s, f"Forecast {pd.Timestamp(fut[0]['week_ending']):%b %d} to {pd.Timestamp(fut[-1]['week_ending']):%b %d, %Y}: "
              f"{money(t['forecast'])} (likely {money(t['low'])} to {money(t['high'])}), {pct(t['vs_year_ago'])} on the same weeks "
              f"last year. Tested from {b.get('origins', 0)} past starting points, the 13-week total was "
              f"{pct(b.get('total_error', 0), 1, False)} off on average. It assumes last year's promotion weeks repeat and leaves "
              "weather out.")


def _segments_slide(prs, d):
    sg = d["segs"]
    prem_yoy = d["sc"].premium_yoy
    title = (f"{d['co']['premium_brand']}, our premium line, grew {pct(prem_yoy, 0)} here" if pd.notna(prem_yoy) and prem_yoy > 0
             else f"Our segments at {d['banner']}")
    s = _slide(prs, title, d)
    _hbar(s, "Segment growth chart", "Our sales by segment, against the year before", sg.segment, sg.yoy,
          [POS if v > 0 else NEG for v in sg.yoy], '"+"0%;"−"0%;0%')
    grow = sg[sg.yoy > 0]
    _box(s, PANEL_X, TOP, PANEL_W, Inches(4.9), name="Segment panel")
    _text(s, PANEL_X + PAD, TOP + Inches(0.3), PANEL_W - 2 * PAD, Inches(0.4), "Growing here", size=16, bold=True)
    y = TOP + Inches(0.9)
    for r in grow.head(4).itertuples():
        _text(s, PANEL_X + PAD, y, PANEL_W - 2 * PAD, Inches(0.75),
              [[(r.segment, {"bold": True}), (f"  {pct(r.yoy, 0)}", {"color": POS, "bold": True})],
               [(f"{money(r.l52)} a year" + (f", {d['co']['premium_brand']}" if r.premium else ""), {"color": MUTED})]], size=14)
        y += Inches(0.9)
    if not len(grow):
        _text(s, PANEL_X + PAD, y, PANEL_W - 2 * PAD, Inches(0.7), "None of our segments grew here this year.", size=14, color=MUTED)
    _notes(s, "Growing segments: " + ("; ".join(f"{r.segment} {pct(r.yoy, 0)} ({money(r.l52)})" for r in grow.itertuples()) or "none") + ".")


def _promo_slide(prs, d):
    p, ev = d["promo"], d["events"]
    good = p[p.retailer_gain > 0].segment.tolist() if len(p) else []
    premium = set(d["segs"][d["segs"].premium].segment)
    if good and set(good) <= premium:
        title = f"Our premium promotions earned {d['banner']} margin"
    elif good:
        title = f"{len(good)} of {len(p)} segments' promotions earned {d['banner']} margin"
    else:
        title = f"What our promotions did for {d['banner']}"
    s = _slide(prs, title, d)
    if not len(p):
        _text(s, M, TOP, Inches(10), Inches(0.5), "No promotions of ours ran here in the latest 52 weeks.", size=16)
        return
    _hbar(s, "Promotion margin chart", f"Estimated margin to {d['banner']} from our promotions, latest 52 weeks",
          p.segment, p.retailer_gain, [POS if v > 0 else NEG for v in p.retailer_gain], '"$"#,##0.0,"K";"−$"#,##0.0,"K"')
    _box(s, PANEL_X, TOP, PANEL_W, Inches(4.9), name="Promotion panel")
    _text(s, PANEL_X + PAD, TOP + Inches(0.3), PANEL_W - 2 * PAD, Inches(0.8), f"{len(ev)}", size=40, bold=True, font=HEAD)
    _text(s, PANEL_X + PAD, TOP + Inches(1.1), PANEL_W - 2 * PAD, Inches(0.4), "promotions of ours in 52 weeks", size=14)
    _text(s, PANEL_X + PAD, TOP + Inches(1.75), PANEL_W - 2 * PAD, Inches(0.8), pct(float(ev.lift_pct.median()), 0),
          size=40, bold=True, font=HEAD)
    _text(s, PANEL_X + PAD, TOP + Inches(2.55), PANEL_W - 2 * PAD, Inches(0.4), "median lift in promoted weeks", size=14)
    _text(s, PANEL_X + PAD, TOP + Inches(3.35), PANEL_W - 2 * PAD, Inches(1.3),
          "Margin estimate: extra sales at shelf margin, less the discount the retailer funds and the dip after.",
          size=12, color=MUTED)
    _notes(s, "Our promotions here in the latest 52 weeks, by segment: " + "; ".join(
        f"{r.segment}: {r.events} events, median lift {pct(r.lift, 0)}, estimated margin to them {money(r.retailer_gain)}"
        for r in p.itertuples()) + ". These are our estimates of their margin; invite them to check against their own.")


def _gaps_slide(prs, d):
    g = d["gaps"]
    title = (f"{len(g)} listings would add about {money(g.upside_annual.sum())} a year in sales" if len(g)
             else f"Distribution at {d['banner']}")
    s = _slide(prs, title, d)
    if not len(g):
        _text(s, M, TOP, Inches(10), Inches(0.5), "No listing gaps worth raising this time.", size=16)
        return
    rows, tw, rh = len(g) + 1, W - 2 * M, Inches(0.55)
    gt = s.shapes.add_table(rows, 5, M, TOP, tw, rh * rows)
    gt.name = "Listing gaps table"
    tbl = gt.table
    widths = [Inches(5.2), Inches(1.6), Inches(1.75), Inches(1.9)]
    for i, wd in enumerate(widths + [tw - sum(widths)]):
        tbl.columns[i].width = Emu(int(wd))
    for c, h in enumerate(["Product", "Region", "Stocked now", "In its best markets", "Sales a year (est.)"]):
        _cell(tbl.cell(0, c), h, bold=True, colour="FFFFFF", fill=OURS, right=c >= 2)
    for r, row in enumerate(g.itertuples(), 1):
        vals = [row.description, row.region, f"{row.acv:.0f}% ACV", f"{row.target_acv:.0f}% ACV", money(row.upside_annual)]
        for c, v in enumerate(vals):
            _cell(tbl.cell(r, c), v, fill="FFFFFF" if r % 2 else TINT, right=c >= 2, bold=c == 4)
    _text(s, M, TOP + rh * rows + Inches(0.3), tw, Inches(0.7),
          "%ACV: the share of the retailer's sales that come from stores stocking the item. Sales estimates use the item's "
          "own selling rate in this region, cut where it is priced above competitors.", size=12, color=MUTED)
    _notes(s, "\n".join(f"{r.description} in {r.region}: {r.why}" for r in g.itertuples()))


def _item(desc: str) -> str:
    """'Hearthstone Ancient Grains Loaf 550g' -> 'Hearthstone Ancient Grains Loaf' (keeps the brand)."""
    return re.sub(r"\s+[\d%][^\s]*\s*(g|pk|ct)?$", "", desc).strip()


def _why_keep(r) -> str:
    """The retailer's reason to keep one of our slower items: growth, a segment of its own, or category sales."""
    bits = []
    if pd.notna(r.yoy_pct) and r.yoy_pct >= assortment.GROWING:
        bits.append(f"growing {pct(r.yoy_pct, 0)} here")
    if r.seg_items == 1:
        bits.append(f"the only {r.segment.lower()} on the shelf")
    if pd.notna(r.category_loss):              # known only with brand-switching data
        bits.append(f"{money(r.category_loss)} a year would leave the category with it")
    if not bits:
        bits.append(f"{money(r.dollars_l52)} a year in sales here")
    t = "; ".join(bits)
    return t[0].upper() + t[1:]


def _weaker(a: pd.DataFrame, low: pd.DataFrame) -> list[tuple[pd.Series, pd.Series]]:
    """(competitor item in the bottom quarter, our best item in its segment) where ours sells more per point."""
    out = []
    for _, r in low[~low.is_ours].iterrows():
        mine = a[a.is_ours & (a.segment == r.segment)].sort_values("per_point")
        if len(mine) and mine.per_point.iloc[-1] > r.per_point:
            out.append((r, mine.iloc[-1]))
    return out


def _assortment_slide(prs, d):
    a = d["assort"]
    low = a[a.at_risk].sort_values("per_point", ascending=False)
    ours, comp = low[low.is_ours], low[~low.is_ours]
    if len(low) > MAX_BARS:                      # a long shelf: chart our weakest, then the weakest of the others
        mine = ours.tail(MAX_BARS // 2)
        shown = pd.concat([mine, comp.tail(MAX_BARS - len(mine))]).sort_values("per_point", ascending=False)
    else:
        shown = low
    title = ("Why our slower items still earn their space" if len(ours)
             else f"All our items sell above the bottom quarter at {d['banner']}")
    s = _slide(prs, title, d)
    _hbar(s, "Shelf productivity chart", "Sales a week per point of distribution, bottom quarter of the shelf",
          [_item(x) for x in shown.description], shown.per_point, [OURS if o else COMP2 for o in shown.is_ours], '"$"0')
    _box(s, PANEL_X, TOP, PANEL_W, Inches(4.9), name="Assortment panel")
    weaker = _weaker(a, low)
    # up to 4 entries: our items first, then same-segment competitor items that sell less than ours
    show_ours = ours.sort_values("per_point").head(5)          # weakest first: the ones the buyer will raise
    show_comp = weaker[: max(0, 4 - len(show_ours) - (1 if len(show_ours) else 0))] if len(show_ours) < 3 else []
    sections = []
    if len(show_ours):
        sections.append(("Why ours stay", [(_item(r.description), _why_keep(r)) for r in show_ours.itertuples()]))
    if show_comp:
        sections.append(("Earning less than ours", [(_item(r.description), f"{money(r.per_point)} a week per point; ours {money(m.per_point)}")
                                                    for r, m in show_comp]))
    x, tw = PANEL_X + PAD, PANEL_W - 2 * PAD
    head_h, gap = Inches(0.5), Inches(0.18)

    def height(text: str, size: int) -> int:                     # lines Calibri needs at this width, measured in Keynote
        per_line = 44 if size == 14 else 51
        lines = 1 + -(-len(text) // per_line)
        return int(lines * Inches(0.29 if size == 14 else 0.245))

    def total(size: int) -> int:
        return sum(head_h + sum(height(t, size) + gap for _, t in items) for _, items in sections)

    size = 14 if total(14) <= Inches(4.5) else 12
    y = TOP + Inches(0.25)
    for k, (heading, items) in enumerate(sections):
        _text(s, x, y, tw, Inches(0.4), heading, size=16, bold=True, name=f"Panel heading {k + 1}")
        y += head_h
        for name, text in items:
            hh = height(text, size)
            _text(s, x, y, tw, hh, [[(name, {"bold": True})], [(text, {"color": MUTED})]], size=size)
            y += hh + gap
    notes = [f"Sales per point = dollars a week for each point of %ACV, latest 52 weeks; {d['banner']} carries {len(a)} items here "
             f"and these are its bottom quarter."
             + (" Category losses use the brand-switching study: the share of a brand's shoppers who leave the category "
                "when they stop buying it." if low.category_loss.notna().any() else "")]
    notes += [f"{r.description}: {r.per_point_rank} of {r.items}. {_why_keep(r)}." for r in ours.itertuples()]
    for r, m in weaker:
        notes.append(f"If space is needed: {r.description} sells {money(r.per_point)} a week per point against "
                     f"{money(m.per_point)} for {m.description}.")
    _notes(s, "\n".join(notes))


def _cell(cell, text, bold=False, colour=INK, fill="FFFFFF", right=False):
    cell.fill.solid()
    cell.fill.fore_color.rgb = rgb(fill)
    cell.margin_left = cell.margin_right = Inches(0.12)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = cell.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(14), bold, BODY
    r.font.color.rgb = rgb(colour)


def _asks_slide(prs, d, the_asks):
    s = _slide(prs, "What we're asking for", d, dark=True)
    y = TOP + Inches(0.1)
    for i, (head, detail) in enumerate(the_asks, 1):
        _numbered(s, M, y, i, head, detail, Inches(11.5), dark=True)
        y += Inches(1.45)
    _notes(s, "Close by agreeing an owner and a date for each ask.")


def _keynote_fixes(prs) -> None:
    """Keynote refuses files PowerPoint repairs silently. python-pptx creates the notes master
    for speaker notes but never lists it in presentation.xml, and labels a 16:9 slide size
    'screen4x3'. Register the master and drop the wrong label."""
    pres = prs.part._element
    rid = next((r.rId for r in prs.part.rels.values() if r.reltype.endswith("/notesMaster")), None)
    if rid and pres.find(qn("p:notesMasterIdLst")) is None:
        lst = etree.Element(qn("p:notesMasterIdLst"))
        etree.SubElement(lst, qn("p:notesMasterId")).set(qn("r:id"), rid)
        pres.find(qn("p:sldMasterIdLst")).addnext(lst)  # schema order: sldMasterIdLst, notesMasterIdLst, ..., sldIdLst
    sz = pres.find(qn("p:sldSz"))
    if sz is not None and "type" in sz.attrib:
        del sz.attrib["type"]


def build(banner: str, out: Path | None = None) -> Path:
    d = gather(banner)
    the_asks = asks(d)
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    prs.core_properties.title = f"{d['co']['name']} and {banner}: category review"
    prs.core_properties.author = d["co"]["name"]
    prs.core_properties.subject = "Buyer deck, synthetic demo data" if d["co"]["demo"] else "Buyer deck"
    _title_slide(prs, d, the_asks)
    _summary_slide(prs, d, the_asks)
    _category_slide(prs, d)
    _trend_slide(prs, d)
    _segments_slide(prs, d)
    # a slide the market data can't support is left out: "none here" would be a false statement
    if not company.lacks("promotions"):
        _promo_slide(prs, d)
    if not company.lacks("distribution"):
        _gaps_slide(prs, d)
    if d["assort"] is not None:
        _assortment_slide(prs, d)
    _asks_slide(prs, d, the_asks)
    _keynote_fixes(prs)
    slug = re.sub(r"[^a-z0-9]+", "_", banner.lower()).strip("_")
    out = out or OUT_DIR / f"buyer_deck_{slug}_{d['week']:%Y-%m-%d}.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return out


if __name__ == "__main__":
    for b in (sys.argv[1:] or banners()):
        print(build(b))
