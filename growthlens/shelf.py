"""How our brands are priced against others, shop by shop, from any loaded price file (see anydata).

A plain average says little: a 675 g loaf and a 6-pack of bagels aren't comparable, and a brand that sells mostly in
discount shops looks cheap. So brands are compared by price per 100 g, in the same shop, among the same kind of product,
over the same weeks. The prices are the ones on the shelf, with sale prices included.
"""
import functools
import json
import re

from . import anydata, anyview

WEEKS = (13, 52)
FEW = 3                    # a comparison needs at least this many products from other brands
TOP = 12

# Kinds of bread, read from the name. The first match wins; None is not bread, or can't be compared.
KINDS = [(None, r"crumb|crouton|\bmix\b|flour|cake|cookie|chips?\b|cracker|pudding|stuffing|dough|garlic|banana|hanger|basket|warmer|toaster|\bpan\b|paper|holder|donut|croissant|pizza|bites\b|snack|hummus|strips|blanket|salad|crisps?\b|\bcases? of\b|\bpack of [2-9]\d? ?-|seasoning"),
         ("Gluten-free or keto", r"gluten[- ]?free|\bketo\b|low[- ]carb|carbonaut|\bgf\b"),
         ("Bagels", r"bagel"), ("English muffins", r"english muffin"), ("Tortillas and wraps", r"tortilla|\bwraps?\b"),
         ("Pita, naan and flatbread", r"\bpitas?\b|naan|flat ?bread|lavash|\broti\b|chapati"),
         ("Buns and rolls", r"\bbuns?\b|\brolls?\b|kaiser|crustini"), ("Raisin and cinnamon bread", r"raisin|cinnamon"),
         ("Rye, sourdough and artisan", r"\brye\b|sourdough|pumpernickel|baguette|ciabatta|focaccia|artisan"),
         ("Whole wheat and grain bread", r"^(?!.*white (bread|sliced)).*(whole ?wheat|whole ?grain|multi ?-?grain)"),
         ("White bread", r"white bread|white sliced|\bwhite\b.*\b(loaf|toast)|texas toast|italian|sesame.*bread|brizzolio|\bwhite long bread"),
         ("Whole wheat and grain bread", r"(whole ?wheat|whole ?grains?|\bgrains?\b|multi ?-?grain|\boats?\b|flax|quinoa|\bseeds?\b|sprouted|100%|wheat)"),
         ("White bread", r"\bwhite\b")]


def kind(name: str | None) -> str | None:
    name = (name or "").lower()
    return next((k for k, pat in KINDS if re.search(pat, name)), None)


def usable(meta: dict) -> bool:
    return "price" in meta["measures"] and {"product", "brand", "store"} <= set(meta["dims"]) and bool(meta.get("sized"))


class Shelf:
    def __init__(self, meta: dict, weeks: int, against: str):
        self.meta, self.ours, self.against = meta, meta.get("ours", []), against
        self.v = v = anyview.View(meta["id"], "price", "brand", latest=weeks)
        by_category = "category" in meta["dims"]
        names = [n for (n,) in v.con.execute("SELECT DISTINCT product FROM f WHERE product IS NOT NULL").fetchall()]
        v.con.execute("CREATE TABLE kinds (product VARCHAR, kind VARCHAR)")
        if rows := [(n, kind(n)) for n in names if not by_category]:
            v.con.executemany("INSERT INTO kinds VALUES (?, ?)", rows)
        v.con.execute("CREATE TABLE ours AS SELECT unnest(?::VARCHAR[]) AS brand", [self.ours])
        # One row per product in a shop. A few sellers list cases or imports at several times the usual price: left out.
        v.con.execute(f"""CREATE TABLE item AS WITH g AS (
            SELECT f.brand, f.product, f.store, f.grams, {'f.category' if by_category else 'k.kind'} AS kind, sum(price_sum) / sum(price_n) AS price, sum(price_n) AS n
            FROM f LEFT JOIN kinds k USING (product) WHERE {v.now} AND f.brand IS NOT NULL AND f.product IS NOT NULL AND f.store IS NOT NULL GROUP BY ALL HAVING sum(price_n) > 0),
            u AS (SELECT *, 100 * price / grams AS per FROM g),
            m AS (SELECT kind, median(per) AS usual FROM u WHERE kind IS NOT NULL AND per > 0 GROUP BY 1)
            SELECT u.*, coalesce(kind IS NOT NULL AND per BETWEEN usual / 4 AND usual * 4, false) AS fair, u.brand IN (SELECT brand FROM ours) AS mine FROM u LEFT JOIN m USING (kind)""")

    def _gap(self, cells: str, group: str) -> list[dict]:
        """Our price per 100 g against the others', kind by kind in each shop, then put together by how
        often we are on the shelf. Middle prices, so that a few premium loaves don't set the level."""
        other = "NOT mine" + (" AND brand = $1" if self.against else "")
        enough = 1 if self.against else FEW
        return self.v.rows(f"""WITH a AS (SELECT brand, store, kind, median(per) AS per, sum(n) AS n, count(*) AS products FROM item WHERE fair AND mine GROUP BY 1, 2, 3),
            b AS (SELECT store, kind, median(per) AS per, count(DISTINCT brand || product) AS products FROM item WHERE fair AND {other} GROUP BY 1, 2 HAVING products >= {enough})
            SELECT {cells}, sum(a.per * a.n) / sum(a.n) AS per, sum(b.per * a.n) / sum(a.n) AS others, sum(a.per * a.n) / sum(b.per * a.n) - 1 AS gap, sum(a.products) AS products
            FROM a JOIN b USING (store, kind) GROUP BY {group} ORDER BY {group}""", [self.against] if self.against else None)

    def _sale_shops(self) -> list[str]:
        """Shops whose prices carry the price before the sale. For the others "never on sale" would be wrong."""
        return [r["store"] for r in self.v.rows(f"SELECT store FROM f WHERE store IS NOT NULL AND {self.v.now} GROUP BY 1 HAVING sum(sale_n) > 0.005 * sum(n) ORDER BY 1")]

    def sales(self, brands: list[str]) -> dict:
        shops = self._sale_shops()
        where = "list_contains(?::VARCHAR[], store) AND list_contains(?::VARCHAR[], brand)"
        rows = self.v.rows(f"""SELECT brand, sum(sale_n) / sum(n) AS share, sum(off_sum) / nullif(sum(off_n), 0) AS depth FROM f
            WHERE {self.v.now} AND {where} GROUP BY 1 HAVING sum(n) >= 20""", [shops, brands])
        cells = self.v.rows(f"""SELECT brand, store, sum(sale_n) / sum(n) AS share, sum(off_sum) / nullif(sum(off_n), 0) AS depth FROM f
            WHERE {self.v.now} AND {where} GROUP BY 1, 2 HAVING sum(n) >= 20""", [shops, self.ours])
        trend = self.v.rows(f"""SELECT period, sum(sale_n) FILTER (WHERE brand IN (SELECT brand FROM ours)) / nullif(sum(n) FILTER (WHERE brand IN (SELECT brand FROM ours)), 0) AS ours,
            sum(sale_n) FILTER (WHERE {'brand = ?' if self.against else 'brand NOT IN (SELECT brand FROM ours)'}) / nullif(sum(n) FILTER (WHERE {'brand = ?' if self.against else 'brand NOT IN (SELECT brand FROM ours)'}), 0) AS others
            FROM f WHERE period IS NOT NULL AND brand IS NOT NULL AND list_contains(?::VARCHAR[], store) GROUP BY 1 ORDER BY 1""", [*([self.against] * 2 if self.against else []), shops])
        part = set(self.v.partial)
        return {"brands": rows, "cells": cells, "shops": shops, "trend": [{**r, "period": str(r["period"])} for r in trend if r["period"] not in part]}

    def shops(self) -> list[dict]:
        """The same product in different shops. Only shops that had it for at least half of the weeks."""
        weeks = (self.v.windows or {}).get("used") or len(self.v.periods) or 1
        rows = self.v.rows(f"""WITH p AS (SELECT brand, product, grams, store, sum(price_sum) / sum(price_n) AS price, sum(price_n) AS n FROM f
                WHERE {self.v.now} AND brand IN (SELECT brand FROM ours) AND product IS NOT NULL AND store IS NOT NULL
                GROUP BY ALL HAVING sum(price_n) > 0 AND count(DISTINCT period) >= {weeks} / 2)
            SELECT brand, product, grams, map_from_entries(list((store, price))) AS prices, max(price) / min(price) - 1 AS spread, sum(n) AS n FROM p
            GROUP BY ALL HAVING count(DISTINCT store) > 1 ORDER BY spread DESC, product""")
        return [{k: v for k, v in r.items() if k != "n"} for r in rows]

    def all(self) -> dict:
        v, w = self.v, self.v.windows
        brands = v.rows(f"SELECT brand AS name, sum(n) AS n FROM f WHERE brand IS NOT NULL AND {v.now} GROUP BY 1 ORDER BY 2 DESC, 1")
        change = v.price_change("brand")
        rivals = [b["name"] for b in brands if b["name"] not in self.ours]
        shown = self.ours + ([self.against] if self.against else []) + [r for r in rivals if r != self.against][:TOP - bool(self.against)]
        counted = v.one("SELECT count(*) AS items, count(*) FILTER (WHERE fair) AS fair, count(*) FILTER (WHERE grams IS NULL) AS no_size, "
                        "count(*) FILTER (WHERE grams IS NOT NULL AND kind IS NULL) AS no_kind FROM item WHERE mine")
        out = {"ours": self.ours, "against": self.against, "rivals": rivals[:60], "brands": [b["name"] for b in brands],
               "compare": w and {"label": w["label"], "against": w["against"], "weeks": w["used"], "from": str(w["start"]), "to": str(w["end"])},
               "total": None, "by_brand": [], "by_shop": [], "by_kind": [], "sale": None, "shops": [], "counted": counted,
               "change": [{"name": b, "change": change.get(b)} for b in shown]}
        if not self.ours:
            return out
        total = self._gap("'all' AS name", "1")
        return out | {"total": total[0] if total else None, "by_brand": self._gap("brand AS name", "1"), "by_shop": self._gap("brand AS name, store", "1, 2"),
                      "by_kind": self._gap("brand AS name, kind", "1, 2"), "sale": self.sales(shown) if self.meta["promo"] else None, "shops": self.shops()}


@functools.lru_cache(maxsize=32)
def _view(dataset_id: str, stamp: str, weeks: int, against: str) -> dict:
    s = Shelf(json.loads((anydata.folder_of(dataset_id) / "meta.json").read_text()), weeks, against)
    try:
        return s.all()
    finally:
        s.v.con.close()


def view(dataset_id: str = "", weeks: int = 13, against: str = "") -> dict:
    """The page. Without an id, the newest dataset that can be compared this way."""
    can = [m for m in anydata.saved() if usable(m)]
    choices = [{"id": m["id"], "name": m["name"]} for m in can]
    if not can and not dataset_id:
        return {"datasets": [], "dataset": None}
    meta = next((m for m in can if m["id"] == dataset_id), None) if dataset_id else can[0]
    if not meta:
        anydata.folder_of(dataset_id)
        raise anydata.CantRead("Brand prices need a price, a product, a brand, a store and pack sizes. This dataset doesn't have them all")
    if weeks not in WEEKS:
        raise anydata.CantRead("Choose 13 or 52 weeks")
    if against in meta.get("ours", []):
        against = ""
    return {"datasets": choices, "dataset": {k: meta[k] for k in ("id", "name", "currency", "first", "last")},
            **_view(meta["id"], meta["loaded_at"] + "|".join(meta.get("ours", [])), weeks, against)}
