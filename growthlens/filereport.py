"""A short PDF about one loaded file: totals, what changed, what moved it, and the forecast.

Every figure comes from anyview and askfile, so the report, Your datasets and the Assistant agree. Nothing is saved.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from . import anydata, anyview, askfile
from .report import INK, MUTED, OTHER, OURS, _style

LABEL = {"sales": "Sales", "units": "Units", "price": "Average price"}
ROWS = 8
EXPLAINED = ("Change over time", "Trend over time", "Breakdown", "Forecast", "What moved sales: price or volume")        # what the report itself would hold


def show(x: float | None, measure: str, currency: str, signed: bool = False) -> str:
    """1,234,567 -> 1.23M, in the file's own currency (the same rounding as Your datasets)."""
    if x is None:
        return "–"
    x = 0 if abs(x) < 0.005 else x
    a, sign = abs(x), "−" if x < 0 else "+" if signed and x > 0 else ""
    c = sign + ("" if measure == "units" else currency)
    if measure == "price":
        return f"{c}{a:.2f}"
    for size, letter, digits in ((1e9, "B", 2), (1e6, "M", 2), (1e4, "K", 0)):
        if a >= size:
            n = f"{a / (1e3 if letter == 'K' else size):,.{1 if 1e4 <= a < 1e5 else digits}f}"
            return f"{c}{n.removesuffix('.0')}{letter}"
    return f"{c}{a:,.0f}" if a >= 100 or a == int(a) else f"{c}{a:.2f}"


def pct(x: float | None, digits: int = 1) -> str:
    return "–" if x is None else "over +1,000%" if x > 9.995 else f"{100 * x:+.{digits}f}%".replace("-", "−")


def _moved(x: float) -> str:
    return "level with" if abs(x) < 0.0005 else f"{'up' if x > 0 else 'down'} {pct(abs(x)).lstrip('+')} on"


def movers(meta: dict, measure: str, dim: str, down: bool) -> list[dict]:
    """The biggest falls or gains, of everything in the file and not only its largest names."""
    slots = {"metric": "dollars" if measure == "sales" else "units", "dim": dim, "change": "down" if down else "up"}
    rows = askfile.answer(meta["id"], slots, {})[0]
    out = []
    for r in rows:
        name, now, was, change, percent = r.values()
        if name != "Not given" and max(now, was) > 0 and (change < 0 if down else change > 0):      # below zero both times: a fee, not a product
            out.append({"name": name, "now": now, "was": was, "change": change, "pct": None if percent is None else percent / 100})
    return out[:5]


def headlines(v: dict, main: str, up: list[dict], down: list[dict]) -> list[str]:
    meta, m, w, cur = v["dataset"], v["measure"], v["compare"], v["dataset"]["currency"]
    out = []
    for k in meta["measures"]:
        t = v["totals"][k]
        if not w or t["now"] is None:
            out.append(f"{LABEL[k]}: {show(t['value'], k, cur)}" + (" in the whole file." if meta["first"] else "."))
        elif t["change"] is None:
            out.append(f"{LABEL[k]}: {show(t['now'], k, cur)} in the {w['label']}.")
        elif k == "price":
            out.append(f"Prices were {_moved(t['change'])} {_before(w)}, for the same products in the same places. The average price was {show(t['now'], k, cur)}."
                       if meta["dims"] else f"The average price was {show(t['now'], k, cur)}, {_moved(t['change'])} {_before(w)}.")
        else:
            out.append(f"{LABEL[k]} were {show(t['now'], k, cur)} in the {w['label']}, {_moved(t['change'])} {_before(w)}.")
    if d := v["drivers"]:
        parts = {"prices": d["price"], "units sold": d["volume"], "new products": d["new"], "products no longer sold": d["gone"]}
        name, most = max(parts.items(), key=lambda p: abs(p[1]))
        if abs(most) >= 0.001 * (d["was"] or 1):
            out.append(f"The biggest effect on sales came from {name}: {show(most, 'sales', cur, True)}.")
    thing = {"store": "store or retailer"}.get(main, main)
    for word, rows in (("gained", up), ("lost", down)):
        if rows:
            r = rows[0]
            out.append(f"The {thing} that {word} most was {r['name']}: {show(r['change'], m, cur, True)}" + (f" ({pct(r['pct'])})." if r["pct"] is not None else "."))
    if m == "price" and w and v["by"]:                       # the largest names only: one rarely sold product can double in price
        rows = sorted((r for r in v["breakdown"] if r["change"] is not None and r["name"] != "Not given"), key=lambda r: r["change"])
        if len(rows) > 1:
            out.append(f"Prices by {v['by']} moved between {pct(rows[0]['change'])} ({rows[0]['name']}) and {pct(rows[-1]['change'])} ({rows[-1]['name']})"
                       f"{f', among the {len(rows)} with the most prices' if meta['counts'][v['by']] > len(rows) else ''}.")
    if f := v["forecast"]:
        t = f["total"]
        out.append(f"The next {f['n']} {f['one']}s are expected to bring {show(t['value'], m, cur)} in {LABEL[m].lower()}, likely between {show(t['low'], m, cur)} and "
                   f"{show(t['high'], m, cur)}: {_moved(t['change'])} the same {f['one']}s last year."
                   + (" Treat it with care: in tests on this file, simply repeating last year was as close or closer." if f["backtest"]["total_error"] >= f["backtest"]["naive_total_error"] else ""))
    return out


def _before(w: dict) -> str:
    return "a year earlier" if w["seasonal"] else w["against"]


def chart(v: dict) -> io.BytesIO | None:
    got = {date.fromisoformat(t["period"]): t["value"] for t in v["trend"] if not t["partial"] and t["value"] is not None}
    if len(got) < 2:
        return None
    first, last, grain = min(got), max(got), v["dataset"]["grain"]
    every = (anyview._shift(first, i, grain) for i in range(anyview._steps(first, last, grain) + 1))
    pts = [(p, got.get(p, float("nan"))) for p in every]                  # a gap in the data is a gap in the line
    m, cur = v["measure"], v["dataset"]["currency"]
    fig = Figure(figsize=(7.2, 2.3), dpi=150)
    ax = fig.subplots()
    ax.plot(*zip(*pts), color=OURS, lw=1.5, label=f"{LABEL[m]} by {v['one']}")
    if f := v["forecast"]:
        x = [date.fromisoformat(r["period"]) for r in f["next"]]
        ax.fill_between(x, [r["low"] for r in f["next"]], [r["high"] for r in f["next"]], color=OTHER, alpha=0.4, lw=0, label="Likely range")
        ax.plot(x, [r["value"] for r in f["next"]], color=INK, lw=1.5, ls="--", label="Forecast")
        ax.legend(frameon=False, fontsize=7, ncols=3, loc="lower left")
    if m != "price":
        ax.set_ylim(bottom=min(0, min(got.values())))
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: show(y, m, cur).replace("$", r"\$")))
    _style(ax)
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format="png")
    out.seek(0)
    return out


def about(v: dict) -> list[str]:
    meta, w = v["dataset"], v["compare"]
    out = [f"{meta['used']:,} of {meta['rows']:,} rows used, from {', '.join(meta['files'])}."]
    out += [f"Left out: {x['rows']:,} rows that {x['text']}." for x in meta["left_out"]] + [n for n in meta["notes"]]
    if w and not w["seasonal"]:
        out.append("There isn't a full year to compare with, so the season may explain part of a change.")
    if w and w["left_out"]:
        out.append(f"Left out of both sides of the comparison because data is missing: {w['left_out']} {v['one']}{'s' if w['left_out'] > 1 else ''}.")
    if v["partial"]:
        out.append(f"Not in the comparison or the chart, because days are missing: {len(v['partial'])} {v['one']}{'s' if len(v['partial']) > 1 else ''}.")
    if v["measure"] == "price":
        out.append("An average price also moves when products come and go. The changes shown compare the same products in the same places.")
    if f := v["forecast"]:
        b = f["backtest"]
        out.append(f"The forecast was tested on {b['origins']} past starting points: its total was off by {100 * b['total_error']:.1f}% on average, against "
                   f"{100 * b['naive_total_error']:.1f}% for simply repeating last year. It doesn't know about planned promotions or holidays that move.")
    return out + [f"{x['name']} not shown: {x['why']}." for x in v["missing"] if x["name"] in EXPLAINED]


def pdf(dataset_id: str) -> tuple[bytes, str]:
    """The report and a name for the file."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Table, TableStyle

    # The built-in PDF fonts have no rupee sign or Polish, Greek or Cyrillic letters.
    # shortcut: no Chinese, Japanese or Korean letters either, add a font when a file needs them.
    fonts = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, f in (("GL", "DejaVuSans.ttf"), ("GL-Bold", "DejaVuSans-Bold.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(fonts / f)))

    meta = anydata.meta_of(dataset_id)
    m, cur = meta["measures"][0], meta["currency"]
    main = next((d for d in ("brand", "category", "store", "region", "product") if d in meta["dims"]), "")
    v = anyview.view(dataset_id, m, main)
    w, movable = v["compare"], bool(v["compare"]) and m != "price"
    detail = "product" if "product" in meta["dims"] else main
    up, down = (movers(meta, m, detail, d) if movable and detail else [] for d in (False, True))

    ink, muted = colors.HexColor(INK), colors.HexColor(MUTED)
    body = ParagraphStyle("b", fontName="GL", fontSize=9, leading=13.5, textColor=ink)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, leading=10.5, textColor=muted)
    cell = ParagraphStyle("c", parent=body, fontSize=7.5, leading=9.5)
    h1 = ParagraphStyle("h1", parent=body, fontName="GL-Bold", fontSize=16, leading=21)
    h2 = ParagraphStyle("h2", parent=body, fontName="GL-Bold", fontSize=11, leading=15, spaceBefore=9, spaceAfter=2, keepWithNext=1)

    def bullets(lines, style=body):
        return [Paragraph(escape(x), ParagraphStyle("li", parent=style, leftIndent=10, bulletFontName="GL", spaceAfter=2), bulletText="•") for x in lines]

    def table(heads, rows, total=False):
        t = Table([heads] + [[Paragraph(escape(str(r[0])), cell), *r[1:]] for r in rows], repeatRows=1, hAlign="LEFT", colWidths=[2.9 * inch] + [1.05 * inch] * (len(heads) - 1))
        t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "GL", 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), muted), ("TEXTCOLOR", (0, 1), (-1, -1), ink),
                               ("LINEBELOW", (0, 0), (-1, 0), 0.5, muted), ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)] + ([("LINEABOVE", (0, -1), (-1, -1), 0.5, muted)] if total else [])))
        return t

    def sizes(dim):
        rows = v["breakdown"] if dim == main else _breakdown(dataset_id, m, dim)
        added = m != "price"
        heads = [dim.capitalize(), LABEL[m]] + (["Share"] if added else []) + (["Change"] if w else [])
        note = f"{f'In the {w["label"]}, against {w["against"]}. ' if w else ''}" + (f"Showing {ROWS} of {meta['counts'][dim]:,}." if len(rows) > ROWS else "")
        return KeepTogether([Paragraph(f"{LABEL[m]} by {dim}", h2), table(heads, [
            [r["name"], show(r["value"], m, cur)] + ([pct(r["share"]).lstrip("+")] if added else []) + ([pct(r["change"]) if r["change"] is not None else "New" if added and r["value"] else "–"] if w else [])
            for r in rows[:ROWS]]), Paragraph(note, small)])

    span = f"{meta['first']} to {meta['last']}. " if meta["first"] else ""
    story = [Paragraph(escape(meta["name"]), h1), Paragraph(f"{span}Made on {datetime.now():%Y-%m-%d} with Growth Lens.", small),
             Paragraph("In short", h2), *bullets(headlines(v, detail, up, down))]
    if img := chart(v):
        story.append(KeepTogether([Paragraph(f"{LABEL[m]} by {v['one']}", h2), Image(img, width=7.2 * inch, height=2.3 * inch)]))
    if d := v["drivers"]:
        story.append(KeepTogether([Paragraph("What moved sales", h2), table(["", "Sales"], [
            [f"Sales, {w['against']}", show(d["was"], "sales", cur)], *([k, show(d[x], "sales", cur, True)] for k, x in (
                ("Higher or lower prices", "price"), ("More or fewer units", "volume"), ("New products", "new"), ("Products no longer sold", "gone"))),
            [f"Sales, {w['label']}", show(d["now"], "sales", cur)]], total=True),
            Paragraph("Price and units are for products sold in both periods. This splits the change into parts; it doesn't say why customers bought more or less.", small)]))
    story += [sizes(x) for x in dict.fromkeys((main, detail)) if x]
    for title, rows in (("Biggest gains", up), ("Biggest falls", down)):
        if rows:
            story.append(KeepTogether([Paragraph(f"{title} by {detail}", h2), table([detail.capitalize(), "Now", "Before", "Change", "Change %"], [
                [r["name"], show(r["now"], m, cur), show(r["was"], m, cur), show(r["change"], m, cur, True), "New" if r["pct"] is None and not r["was"] else pct(r["pct"])] for r in rows])]))
    story += [Paragraph("About these figures", h2), *bullets(about(v), small)]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=letter, leftMargin=0.65 * inch, rightMargin=0.65 * inch, topMargin=0.6 * inch, bottomMargin=0.6 * inch,
                      title=f"{meta['name']}: report", author="Growth Lens").build(story)
    return out.getvalue(), f"{dataset_id.rsplit('-', 1)[0]}-report{'-' + meta['last'] if meta['last'] else ''}.pdf"


def _breakdown(dataset_id: str, measure: str, dim: str) -> list[dict]:
    v = anyview.View(dataset_id, measure, dim)
    try:
        return v.breakdown()
    finally:
        v.con.close()
