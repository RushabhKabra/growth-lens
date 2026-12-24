"""Assortment review: which of our items a retailer is likely to cut, what each cut would cost us,
and which competitor items are weak enough that we could argue for their space.

Retailers trim the shelf from the bottom of sales per point of distribution (dollars a week per
%ACV point), so an item's rank on that measure at the retailer is its risk.

What a cut costs: the item's shoppers move to the brands the brand-switching study says they move
to, limited to brands with an item in that segment at this retailer (if none, to any brand); the
study's "left category" share is lost to the retailer. What we keep is the share going to our
other brands. A competitor cut works the other way: we gain our brands' share of its shoppers.
These are estimates from brand-level switching, not item-level, and say so on the page.

Sales numbers only, so safe to show a buyer.
Why: Crisp and NIQ both offer assortment work; replica/features.csv "Assortment optimization".
"""
from __future__ import annotations

import pandas as pd

from . import attributes, company
from .db import connect, q

BOTTOM = 0.25        # bottom quarter of the retailer's items by sales per point = at risk of a cut
GROWING = 0.05       # an at-risk item growing faster than this is "watch", not "defend"
GROW_ACV = 80        # under this %ACV with a top-half rate: worth more distribution


def banners() -> list[str]:
    con = connect(read_only=True)
    try:
        return [r[0] for r in con.execute("SELECT DISTINCT banner FROM v_sales ORDER BY 1").fetchall()]
    finally:
        con.close()


def _switching() -> pd.DataFrame:
    con = connect(read_only=True)
    try:
        return con.execute("SELECT from_brand, to_brand, share_pct / 100.0 AS share FROM fact_switching").df()
    finally:
        con.close()


def _where_shoppers_go(brand: str, present: set[str], sw: pd.DataFrame) -> tuple[float, float]:
    """(share staying in the category, share of those that come to our brands)."""
    s = sw[sw.from_brand == brand]
    left = float(s[s.to_brand == "Left category"].share.sum())
    dest = s[(s.to_brand != "Left category") & (s.to_brand != brand)]
    near = dest[dest.to_brand.isin(present)]
    dest = near if len(near) and near.share.sum() > 0 else dest
    ours = float(dest[dest.to_brand.isin(company.profile()["our_brands"])].share.sum()) / float(dest.share.sum() or 1)
    return 1 - left, ours


def _verdict(r) -> str:
    if r.at_risk:
        return "watch" if (r.yoy_pct or 0) >= GROWING else "defend"
    if r.acv < GROW_ACV and r.per_point_rank <= r["items"] / 2:
        return "grow"
    return "keep"


def review(banner: str, attr: str = "All") -> dict:
    """attr: a product tag. Ranks and cut costs are worked out on the whole shelf (that is how the
    retailer ranks), then only the tagged items are shown and summed."""
    if banner not in banners():
        raise ValueError(f"No sales for '{banner}'")
    tagged = None if attr == "All" else set(attributes.members(attr))
    d = q("assortment", banner=banner)
    sw = _switching()
    company.need("distribution", "The assortment review")
    known = len(sw) > 0          # without switching data, where a cut item's shoppers go is unknown
    d["at_risk"] = d.per_point_rank > d["items"] * (1 - BOTTOM)
    seg_brands = d.groupby("segment").brand.agg(set)
    stay, ours_share = zip(*[_where_shoppers_go(r.brand, seg_brands[r.segment] - {r.brand}, sw) for r in d.itertuples()])
    d["stays_in_category"], d["to_our_brands"] = stay, ours_share
    # our item cut: we keep what moves to our other brands; competitor cut: we gain that share
    d["we_keep_pct"] = d.stays_in_category * d.to_our_brands
    d["cut_cost_us"] = d.dollars_l52 * (1 - d.we_keep_pct)
    d["category_loss"] = d.dollars_l52 * (1 - d.stays_in_category)
    d["gain_if_cut"] = d.dollars_l52 * d.stays_in_category * d.to_our_brands
    if not known:                # a cut could cost up to all of the item's sales; the rest can't be split out
        d["category_loss"] = d["gain_if_cut"] = None
    d["verdict"] = [(_verdict(r) if r.is_ours else ("opening" if r.at_risk else "")) for _, r in d.iterrows()]
    d.loc[~d.is_ours, ["cut_cost_us"]] = None
    d.loc[d.is_ours, ["gain_if_cut"]] = None

    if tagged is not None:
        d = d[d.upc.isin(tagged)]
    ours, comp = d[d.is_ours], d[~d.is_ours]
    risk = ours[ours.at_risk]
    # an item to offer if the buyer asks for one back: cheapest for us among the falling ones
    falling = risk[risk.verdict == "defend"]
    offer = (falling if len(falling) else risk).sort_values("cut_cost_us").head(1)
    openings = comp[comp.at_risk].sort_values("gain_if_cut", ascending=False)
    lines = []
    for r in risk.sort_values("per_point_rank", ascending=False).itertuples():
        lines.append(
            f"{r.description} is {r.per_point_rank} of {r.items} at {banner} on sales per point of distribution"
            + (f", but growing {r.yoy_pct:+.0%}: show the trend before the review." if r.verdict == "watch" else
               f" and {r.yoy_pct:+.0%} on a year ago: likely on the list.")
            + (f" A cut would cost us about ${r.cut_cost_us:,.0f} a year after we keep {r.we_keep_pct:.0%} through our other items;"
               f" the category would lose ${r.category_loss:,.0f}." if known else
               f" A cut would cost us up to ${r.cut_cost_us:,.0f} a year, before what moves to our other items."))
    if len(offer):
        o = offer.iloc[0]
        lines.append(f"If the buyer asks us to give up one item, offer {o.description}: about ${o.cut_cost_us:,.0f} a year, "
                     f"the least of our {'falling' if len(falling) else 'at-risk'} items.")
    for r in openings.head(2).itertuples():
        lines.append(f"{r.description} is {r.per_point_rank} of {r.items}: " + (
            f"if {banner} cuts it, we would pick up about ${r.gain_if_cut:,.0f} a year. Its" if known else "its") +
            " space is worth asking for.")
    cols = ["upc", "description", "brand", "segment", "is_ours", "dollars_l52", "yoy_pct", "acv", "per_point", "per_point_rank",
            "items", "seg_share", "seg_items", "at_risk", "verdict", "we_keep_pct", "cut_cost_us", "category_loss", "gain_if_cut"]
    rows = d[cols].astype(object).where(d[cols].notna(), None).to_dict("records")
    rows = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rows]
    return {
        "banner": banner, "banners": banners(), "attr": attr,
        "summary": {"our_items": int(len(ours)), "at_risk": int(len(risk)), "defend": int((ours.verdict == "defend").sum()),
                    "sales_at_risk": float(risk.dollars_l52.sum()), "cost_if_all_cut": float(risk.cut_cost_us.sum()),
                    "openings": int(len(openings)), "gain_from_openings": float(openings.gain_if_cut.sum())},
        "lines": lines, "items": rows, "switching_known": known,
        "method": (f"Ranked by sales per point of distribution: dollars a week per %ACV point, latest 52 weeks. The bottom "
                   f"quarter at the retailer is at risk of a cut. A cut's cost moves the item's shoppers where the brand-switching "
                   f"study says that brand's shoppers go, among brands with an item in the segment here (shoppers are assumed to stay in the segment); "
                   f"the study's 'left category' share is lost. Brand-level switching applied to items, so treat the dollars as estimates."
                   + ("" if known else " No brand-switching data is loaded, so the cost shown is the item's whole sales: the most a cut could cost.")),
    }
