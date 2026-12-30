"""The analyses one dataset (growthlens/anydata.py) has enough columns for, and why the others are missing.

Two rules keep the comparisons fair. A first or last week with days missing is left out of them. And a change in price
is measured on the same products in the same places, so a new shop or a new product can't look like a price rise.
Weeks missing or cut short in one of the two stretches are left out of both.
"""
from __future__ import annotations

import functools
import time
from datetime import date, timedelta

import duckdb
import numpy as np

from . import anydata
from .forecast import ORIGINS, score

TOP = 25
PER_YEAR = {"days": 52, "week": 52, "month": 12, "quarter": 4, "year": 1}
ONE = {"day": "day", "days": "week", "week": "week", "month": "month", "quarter": "quarter", "year": "year"}
AHEAD = {"days": (13, 2), "week": (13, 2), "month": (3, 1)}       # forecast: periods ahead, step between tests
MONTHS = {"month": 1, "quarter": 3, "year": 12}
WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def _shift(d: date, n: int, grain: str) -> date:
    """n periods later (or earlier, when negative)."""
    if grain in MONTHS:
        m = d.year * 12 + d.month - 1 + n * MONTHS[grain]
        return date(m // 12, m % 12 + 1, 1)
    return d + timedelta(days=n * (1 if grain == "day" else 7))


def _steps(a: date, b: date, grain: str) -> int:
    if grain in MONTHS:
        return ((b.year - a.year) * 12 + b.month - a.month) // MONTHS[grain]
    return (b - a).days // (1 if grain == "day" else 7)


def _ahead(y: np.ndarray, year: int, n: int) -> np.ndarray:
    """The next n periods: last year's same ones, moved by the growth since, with their ups and downs halved.
    Never the recent average: in January that would carry Christmas on into spring."""
    was, growth = y[-year:][:n], y[-n:].sum() / y[-year - n:-year].sum()
    return growth * (was + was.mean()) / 2


def _windows(first: date, last: date, grain: str) -> dict | None:
    """The latest stretch and what to hold it against: the same stretch a year before whenever the data goes back that far."""
    have, one = _steps(first, last, grain) + 1, ONE[grain]
    year = PER_YEAR.get(grain)
    if year and have >= year + max(1, year // 12):
        n = min(year, have - year)
        back, how = year, "a year earlier"
    elif have >= 4:
        n = have // 2
        back, how = n, f"the {n} {one}s before"
    else:
        return None
    start = _shift(last, 1 - n, grain)
    return {"n": n, "seasonal": how == "a year earlier", "start": start, "end": last, "was_start": _shift(start, -back, grain), "was_end": _shift(last, -back, grain),
            "label": f"latest {n} {one}s" if n > 1 else f"latest {one}", "against": how}


class View:
    def __init__(self, dataset_id: str, measure: str = "", by: str = "", only: str = "", value: str = "", latest: int = 0, where: str = ""):
        folder = anydata.folder_of(dataset_id)
        self.meta = m = anydata.meta_of(dataset_id)
        self.con = duckdb.connect()
        self.measure = measure or m["measures"][0]
        self.by = by or (m["dims"] or [""])[0]
        if self.measure not in m["measures"] or (self.by and self.by not in m["dims"]) or (only and only not in m["dims"]):
            raise anydata.CantRead("This dataset has no such column")
        self.con.execute(f"CREATE VIEW everything AS SELECT * FROM read_parquet({anydata.lit(folder / 'facts.parquet')})")
        self.con.execute(f"CREATE TABLE f AS SELECT * FROM everything {f'WHERE {only} = ?' if only else f'WHERE {where}' if where else ''}", [value] if only else None)
        self.con.execute(f"CREATE VIEW days AS SELECT * FROM read_parquet({anydata.lit(folder / 'days.parquet')})")
        self.filtered = bool(only)
        self.latest = latest                       # compare only the latest so many weeks (0: as long a stretch as the data allows)
        self.grain = m["grain"]
        self.adds = [x for x in ("sales", "units") if x in m["measures"]]          # what can be added up; a price can't
        self.missing: list[dict] = []
        self._periods()

    def rows(self, sql: str, args: list | None = None) -> list[dict]:
        cur = self.con.execute(sql, args)
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def one(self, sql: str, args: list | None = None) -> dict:
        return self.rows(sql, args)[0]

    # price: sales / units where both are known, else the average of the prices given
    @property
    def value_sql(self) -> str:
        if self.measure != "price":
            return f"sum({self.measure})"
        return "sum(sales) / nullif(sum(units), 0)" if len(self.adds) == 2 else "sum(price_sum) / nullif(sum(price_n), 0)"

    def _periods(self) -> None:
        """Drop a half-covered first or last week from comparisons: it would always look like a fall."""
        self.partial: list[date] = []
        self.periods: list[date] = []
        self.windows, self.now, self.was = None, "true", "false"
        if self.grain == "none":
            return
        ps = [r["period"] for r in self.rows("SELECT DISTINCT period FROM everything WHERE period IS NOT NULL ORDER BY 1")]
        if self.grain == "days" and len(ps) > 3:
            days = {r["p"]: r["n"] for r in self.rows(f"SELECT {anydata.PERIOD['days']} AS p, count(*) AS n FROM days GROUP BY 1")}
            usual = sorted(days.values())[len(days) // 2]
            ends = (ps[0], ps[-1])
            self.partial = [p for p in ps if days.get(p, 0) < (usual if p in ends else 0.5 * usual)]
            ps = [p for p in ps if p not in self.partial]
        self.periods = ps
        if ps:
            self.windows = w = _windows(ps[0], ps[-1], self.grain)
            if w and self.latest and self.latest < w["n"]:
                cut = w["n"] - self.latest
                w |= {"n": self.latest, "start": _shift(w["start"], cut, self.grain), "was_start": _shift(w["was_start"], cut, self.grain), "label": f"latest {self.latest} {ONE[self.grain]}s"}
        self.now, self.was = "true", "false"
        if w := self.windows:
            have, back = set(ps), _steps(w["was_start"], w["start"], self.grain)
            pairs = [(p, _shift(p, -back, self.grain)) for p in (_shift(w["start"], i, self.grain) for i in range(w["n"]))]
            pairs = [(a, b) for a, b in pairs if a in have and b in have]
            if not pairs:
                self.windows = None
                return
            w["used"] = len(pairs)
            self.now, self.was = (f"period IN ({', '.join(f"DATE '{p}'" for p in side)})" for side in zip(*pairs))

    def skip(self, name: str, why: str) -> None:
        self.missing.append({"name": name, "why": why})

    # ------------------------------------------------------------ the analyses

    def totals(self) -> dict:
        out = {}
        for m in self.meta["measures"]:
            keep, self.measure = self.measure, m
            v = self.value_sql
            r = self.one(f"SELECT {v} AS value, {v} FILTER (WHERE {self.now}) AS now, {v} FILTER (WHERE {self.was}) AS was FROM f"
                         if m != "price" else
                         f"SELECT (SELECT {v} FROM f) AS value, (SELECT {v} FROM f WHERE {self.now}) AS now, (SELECT {v} FROM f WHERE {self.was}) AS was") \
                if self.windows else self.one(f"SELECT {v} AS value, NULL AS now, NULL AS was FROM f")
            self.measure = keep
            r["change"] = self.price_change() if m == "price" else (r["now"] / r["was"] - 1 if r["now"] is not None and r["was"] and r["was"] > 0 else None)
            out[m] = r
        return out

    def _pairs(self) -> str:
        """Average price of each product in each place, now and before."""
        keys = ", ".join(d for d in ("product", "store", "region") if d in self.meta["dims"]) or "1"
        num, den = ("sales", "units") if len(self.adds) == 2 else ("price_sum", "price_n")
        return (f"SELECT {keys}{', ' + self.by if self.by and self.by not in keys else ''}, sum({num}) FILTER (WHERE {self.now}) / nullif(sum({den}) FILTER (WHERE {self.now}), 0) AS p1, "
                f"sum({num}) FILTER (WHERE {self.was}) / nullif(sum({den}) FILTER (WHERE {self.was}), 0) AS p0, "
                f"sum({den}) FILTER (WHERE {self.now}) AS w1, sum({den}) FILTER (WHERE {self.was}) AS w0 FROM f GROUP BY ALL")

    def price_change(self, group: str = "") -> float | dict | None:
        """Same products, same places. Each counts by how much of it there was in the two stretches."""
        if not self.windows:
            return {} if group else None
        agg = "sum(p1 * least(w1, w0)) / nullif(sum(p0 * least(w1, w0)), 0) - 1"
        have = f"FROM ({self._pairs()}) WHERE p1 > 0 AND p0 > 0 AND w1 > 0 AND w0 > 0"
        if group:
            return {r["g"]: r["c"] for r in self.rows(f"SELECT coalesce({group}, 'Not given') AS g, {agg} AS c {have} GROUP BY 1")}
        return self.one(f"SELECT {agg} AS c {have}")["c"]

    def trend(self) -> list[dict]:
        if self.grain == "none":
            self.skip("Trend over time", "the file has no date column")
            return []
        got = self.rows(f"SELECT period, {self.value_sql} AS value FROM f WHERE period IS NOT NULL GROUP BY 1 ORDER BY 1")
        if len(got) < 2:
            self.skip("Trend over time", "all the rows have the same date")
            return []
        return [{"period": str(r["period"]), "value": r["value"], "partial": r["period"] in self.partial} for r in got]

    def breakdown(self) -> list[dict]:
        if not self.by:
            self.skip("Breakdown", "the file has no product, brand, category, store or region")
            return []
        v = self.value_sql
        if self.measure == "price":
            change = self.price_change(self.by)
            got = self.rows(f"""SELECT coalesce({self.by}, 'Not given') AS name, {v} AS value, sum({'units' if len(self.adds) == 2 else 'price_n'}) AS weight,
                sum(sale_n) / nullif(sum(n), 0) AS sale_share FROM f WHERE {self.now} GROUP BY 1 HAVING {v} IS NOT NULL ORDER BY name""")
            got = [{**r, "change": change.get(r["name"])} for r in got]
            return sorted(got, key=lambda r: (-(r["weight"] or 0), -abs(r["change"] or 0)))[:TOP]
        got = self.rows(f"""WITH g AS (SELECT coalesce({self.by}, 'Not given') AS name, sum({self.measure}) FILTER (WHERE {self.now}) AS value,
                sum({self.measure}) FILTER (WHERE {self.was}) AS was FROM f GROUP BY 1)
            SELECT name, coalesce(value, 0) AS value, was, value / nullif(sum(value) OVER (), 0) AS share, CASE WHEN was > 0 THEN coalesce(value, 0) / was - 1 END AS change,
                (coalesce(value, 0) - coalesce(was, 0)) / nullif(sum(was) OVER (), 0) AS adds FROM g ORDER BY 2 DESC, name LIMIT {TOP}""")
        if not self.windows:
            for r in got:
                r["adds"] = r["change"] = None
        return got

    def few(self) -> dict | None:
        """How few products make most of the total."""
        if "product" not in self.meta["dims"] or not self.adds:
            return None
        m = self.adds[0]
        r = self.one(f"""WITH g AS (SELECT product, sum({m}) AS s FROM f WHERE {self.now} AND product IS NOT NULL GROUP BY 1 HAVING s > 0),
            c AS (SELECT s, sum(s) OVER (ORDER BY s DESC, product ROWS UNBOUNDED PRECEDING) - s AS before, sum(s) OVER () AS t FROM g)
            SELECT count(*) AS products, count(*) FILTER (WHERE before < 0.8 * t) AS few FROM c""")
        return {**r, "measure": m} if r["products"] >= 10 else None

    def drivers(self) -> dict | None:
        """Split the change in sales into price, volume, and products that came or went. The parts add up exactly."""
        name = "What moved sales: price or volume"
        if len(self.adds) < 2:
            return self.skip(name, "it needs both units and sales value (or units and price)")
        if "product" not in self.meta["dims"]:
            return self.skip(name, "it needs a product column")
        if not self.windows:
            return self.skip(name, "there aren't enough dates to compare")
        r = self.one(f"""WITH g AS (SELECT product, coalesce(sum(sales) FILTER (WHERE {self.now}), 0) AS s1, coalesce(sum(units) FILTER (WHERE {self.now}), 0) AS u1,
                coalesce(sum(sales) FILTER (WHERE {self.was}), 0) AS s0, coalesce(sum(units) FILTER (WHERE {self.was}), 0) AS u0 FROM f GROUP BY 1)
            SELECT sum(s0) AS was, sum(s1) AS now, sum((s1 / u1 - s0 / u0) * u1) FILTER (WHERE u1 > 0 AND u0 > 0) AS price,
                sum((u1 - u0) * s0 / u0) FILTER (WHERE u1 > 0 AND u0 > 0) AS volume, sum(s1) FILTER (WHERE u1 > 0 AND u0 <= 0) AS new,
                -sum(s0) FILTER (WHERE u1 <= 0 AND u0 > 0) AS gone, sum(s1 - s0) FILTER (WHERE u1 <= 0 AND u0 <= 0) AS other FROM g""")
        r = {k: v or 0 for k, v in r.items()}
        r["gone"] += r["now"] - r["was"] - r["price"] - r["volume"] - r["new"] - r["gone"]       # odd rows: value with no units
        return {k: r[k] for k in ("was", "price", "volume", "new", "gone", "now")}

    def promotions(self) -> dict | None:
        name = "Promotions"
        if not self.meta["promo"]:
            return self.skip(name, "the file has no promotion, discount or old-price column with a promotion in it")
        r = self.one("SELECT sum(sale_n) / nullif(sum(n), 0) AS share, sum(off_sum) / nullif(sum(off_n), 0) AS depth FROM f")
        out = {**r, "by": [], "lift": None, "lift_why": None}
        if self.by:
            out["by"] = self.rows(f"""SELECT coalesce({self.by}, 'Not given') AS name, sum(sale_n) / sum(n) AS share, sum(off_sum) / nullif(sum(off_n), 0) AS depth,
                sum(n) AS n FROM f GROUP BY 1 HAVING sum(n) >= 20 ORDER BY n DESC, name LIMIT {TOP}""")
        if "units" not in self.adds:
            out["lift_why"] = "The file has no units sold, so it can't show whether promotions sell more."
        elif not self.meta["one_row_each"] or "product" not in self.meta["dims"]:
            out["lift_why"] = "Units on and off promotion can only be compared when each row is one product in one place on one day."
        else:
            keys = ", ".join(d for d in ("product", "store", "region") if d in self.meta["dims"])
            r = self.one(f"""WITH g AS (SELECT {keys}, sum(sale_units) AS su, sum(sale_n) AS sn, sum(units) - coalesce(sum(sale_units), 0) AS ou, sum(n) - sum(sale_n) AS o
                FROM f GROUP BY ALL HAVING sn >= 4 AND o >= 4)
                SELECT count(*) AS pairs, sum(su) / nullif(sum(ou / o * sn), 0) - 1 AS lift FROM g""")
            if r["pairs"] >= 10 and r["lift"] is not None:
                out["lift"], out["pairs"] = r["lift"], r["pairs"]
            else:
                out["lift_why"] = "Too few products were sold both on and off promotion to compare."
        return out

    def reach(self) -> dict | None:
        """In how many stores each product sells, and the strong ones that many stores don't have."""
        name = "Where products are sold"
        if not {"product", "store"} <= set(self.meta["dims"]) or not self.adds:
            return self.skip(name, "it needs products, stores, and units or sales")
        m = self.adds[0]
        stores = self.one(f"SELECT count(DISTINCT store) AS n FROM f WHERE {self.now} AND {m} > 0")["n"]
        if stores < 5:
            return self.skip(name, "it needs at least 5 stores")
        got = self.rows(f"""WITH g AS (SELECT product, store, sum({m}) AS s FROM f WHERE {self.now} AND product IS NOT NULL AND store IS NOT NULL GROUP BY 1, 2 HAVING s > 0)
            SELECT product AS name, count(*) AS stores, sum(s) AS value, median(s) AS per_store FROM g GROUP BY 1 ORDER BY per_store DESC, name""")
        found, got = len(got), [r for r in got if r["stores"] >= 5]
        if not got:
            return self.skip(name, "no product is sold in 5 stores or more")
        strong = got[:max(1, len(got) // 4)]
        gaps = sorted((r for r in strong if r["stores"] < 0.5 * stores), key=lambda r: -r["per_store"] * (stores - r["stores"]))
        return {"stores": stores, "measure": m, "gaps": gaps[:10], "everywhere": sum(r["stores"] >= 0.9 * stores for r in got), "products": len(got), "left_out": found - len(got)}

    def weekdays(self) -> list[dict]:
        name = "Days of the week"
        if self.grain not in ("day", "days") or not self.adds:
            self.skip(name, "it needs daily units or sales")
            return []
        if self.filtered:
            self.skip(name, "it is only worked out for the whole dataset, not one part of it")
            return []
        m = self.adds[0]
        got = {r["w"]: r for r in self.rows(f"SELECT dayofweek(d) AS w, avg({m}) AS value, count(*) AS n FROM days WHERE {m} IS NOT NULL GROUP BY 1")}
        most = max((r["n"] for r in got.values()), default=0)
        got = {w: r for w, r in got.items() if r["n"] >= max(2, 0.1 * most)}          # not the one Saturday a year it opened
        if len(got) < 2:
            self.skip(name, "it needs at least two weeks of days")
            return []
        return [{"name": WEEKDAYS[w], "value": got[w]["value"] if w in got else None} for w in (1, 2, 3, 4, 5, 6, 0)]

    def unusual(self, trend: list[dict]) -> list[dict]:
        """Periods far from the ones around them."""
        pts = [t for t in trend if not t["partial"] and t["value"] is not None]
        if self.measure == "price" or len(pts) < 12:
            if self.measure != "price":
                self.skip("Unusual periods", "it needs at least 12 weeks or months")
            return []
        near, gaps = [], []
        for i in range(len(pts)):
            around = sorted(p["value"] for p in pts[max(0, i - 4):i + 5])
            near.append(around[len(around) // 2])
            gaps.append(pts[i]["value"] - near[-1])
        spread = 1.4826 * sorted(abs(g) for g in gaps)[len(gaps) // 2]
        odd = [{"period": p["period"], "value": p["value"], "usual": u, "gap": g / u} for p, u, g in zip(pts, near, gaps)
               if u > 0 and abs(g) > 4 * spread and abs(g) > 0.15 * u]
        return sorted(odd, key=lambda o: -abs(o["gap"]))[:8]

    def forecast(self) -> dict | None:
        name = "Forecast"
        if self.measure == "price":
            return self.skip(name, "it is for sales or units, not prices")
        if self.grain not in AHEAD:
            return self.skip(name, "it needs dates by day, week or month")
        out = self._outlook({r["period"]: r["v"] or 0.0 for r in self.rows(f"SELECT period, sum({self.measure}) AS v FROM f GROUP BY 1")})
        return self.skip(name, out) if isinstance(out, str) else out

    def forecasts(self, names: list[str]) -> list[dict]:
        """The same forecast for each product, store or other part, or why it has none."""
        got: dict[str, dict] = {name: {} for name in names}
        for r in self.rows(f"SELECT coalesce({self.by}, 'Not given') AS name, period, sum({self.measure}) AS v FROM f WHERE list_contains(?, coalesce({self.by}, 'Not given')) GROUP BY 1, 2", [names]):
            got[r["name"]][r["period"]] = r["v"] or 0.0
        found = ((name, self._outlook(sold)) for name, sold in got.items())
        return [{"name": name, "why": o} if isinstance(o, str) else {"name": name, **o} for name, o in found]

    def _outlook(self, got: dict[date, float]) -> dict | str:
        """The next quarter, with ranges from how far off the same rule was on this data's own past. Text says why there is none.

        One fixed rule (_ahead), not the best of several: picking per dataset would flatter the errors shown.
        shortcut: holidays that move (Easter) and planned promotions are not known, add them when a dataset can carry a calendar.
        """
        n, step = AHEAD[self.grain]
        year, one = PER_YEAR[self.grain], ONE[self.grain]
        have = set(self.periods)
        ps = [_shift(self.periods[0], i, self.grain) for i in range(_steps(self.periods[0], self.periods[-1], self.grain) + 1)] if have else []
        y = np.array([got.get(p, 0.0) if p in have else np.nan for p in ps], dtype=float)
        sold = np.flatnonzero(y > 0)
        ps, y = (ps[sold[0]:], y[sold[0]:]) if len(sold) else ([], y[:0])            # from its first sale on
        need = year + 2 * n + 4 * step                                                 # a year, its growth, and five tests
        if len(y) < need:
            return f"it needs {need} {one}s of sales to learn the season and test itself, and there are {len(y)}"
        known = ~np.isnan(y)
        if known.mean() < 0.9:
            return f"too many {one}s are missing"
        if (y[known] <= 0).any():
            return f"some {one}s have no sales"
        full = np.interp(np.arange(len(y)), np.flatnonzero(known), y[known])           # a missing week is read off its neighbours
        runs = []
        for cut in range(len(y) - n, max(year + n, len(y) - n - len(ORIGINS) * step + 1) - 1, -step):
            ok = known[cut:cut + n]
            if ok.mean() > 0.5:
                runs.append({"f": _ahead(full[:cut], year, n)[ok], "a": y[cut:cut + n][ok], "ly": full[cut - year:cut - year + n][ok]})
        tested = score(runs)
        if not tested:
            return f"too many {one}s are missing"
        f, was = _ahead(full, year, n), full[-year:][:n]
        (lo, hi), (tlo, thi) = np.exp(tested.pop("week_band")), np.exp(tested.pop("total_band"))
        return {"n": n, "one": one, "tested": len(y) - cut, "backtest": tested,
                "history": [{"period": str(p), "value": float(v) if k else None} for p, v, k in list(zip(ps, y, known))[-year:]],
                "next": [{"period": str(_shift(ps[-1], i + 1, self.grain)), "value": float(v), "low": float(v * lo), "high": float(v * hi), "year_ago": float(w) if k else None}
                         for i, (v, w, k) in enumerate(zip(f, was, known[-year:]))],
                "total": {"value": float(f.sum()), "low": float(f.sum() * tlo), "high": float(f.sum() * thi), "year_ago": float(was.sum()), "change": float(f.sum() / was.sum() - 1)}}

    def choices(self) -> dict:
        size = f"sum({self.adds[0]})" if self.adds else "sum(n)"
        return {d: [r["v"] for r in self.rows(f"SELECT {d} AS v FROM everything WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY {size} DESC NULLS LAST, 1 LIMIT 300")]
                for d in self.meta["dims"]}

    def all(self) -> dict:
        if not self.windows:
            self.skip("Change over time", "the file has no date column" if self.grain == "none" else "it needs at least 4 full weeks, months or other periods")
        trend = self.trend()
        w = self.windows
        breakdown, forecast = self.breakdown(), self.forecast()
        out = {"dataset": self.meta, "measure": self.measure, "by": self.by, "one": ONE.get(self.grain, ""),
               "compare": w and {"label": w["label"], "against": w["against"], "left_out": w["n"] - w["used"], "seasonal": w["seasonal"], "from": str(w["start"]), "to": str(w["end"])},
               "partial": [str(p) for p in self.partial], "gaps": self._gaps(), "totals": self.totals(), "trend": trend, "forecast": forecast, "breakdown": breakdown,
               "forecasts": self.forecasts([r["name"] for r in breakdown]) if forecast and len(breakdown) > 1 else [],
               "few": self.few(), "drivers": self.drivers(), "promotions": self.promotions(), "reach": self.reach(), "weekdays": self.weekdays(),
               "unusual": self.unusual(trend) if trend else [], "choices": self.choices(), "missing": self.missing}
        if "price" not in self.meta["measures"]:
            self.skip("Prices", "the file has no price, and it takes both units and sales value to work one out")
        if not self.adds:
            self.skip("Sales, share and growth", "the file has prices but no units or sales value")
        return out

    def _gaps(self) -> int:
        """Weeks or months between the first and the last with nothing in them."""
        if self.grain == "none" or not self.periods:
            return 0
        return max(0, _steps(self.periods[0], self.periods[-1], self.grain) + 1 - len(self.periods))


@functools.lru_cache(maxsize=64)
def _view(dataset_id: str, loaded_at: str, measure: str, by: str, only: str, value: str) -> dict:
    v = View(dataset_id, measure, by, only, value)
    try:
        return v.all()
    finally:
        v.con.close()


def view(dataset_id: str, measure: str = "", by: str = "", only: str = "", value: str = "") -> dict:
    ask = (measure, by, only, value)
    try:
        return _view(dataset_id, anydata.meta_of(dataset_id)["loaded_at"], *ask)
    except duckdb.Error:                           # its files were swapped or removed mid-read: read what is there now
        time.sleep(0.2)
        return _view(dataset_id, anydata.meta_of(dataset_id)["loaded_at"], *ask)
