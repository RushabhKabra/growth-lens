"""Phase 4 of docs/SYSTEM_DESIGN.md: the planner's work is done in bulk instead of row by row, and isn't done at all
when a load changed nothing it reads. The slow, plain versions are kept here, and the fast ones must match them."""
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from growthlens import company, config, db, metrics, pipeline, planner, prebuild, snapshots, switching


def plain_baseline(units, on_promo, window, post_weeks, exclude):
    u, p = np.asarray(units, float), np.asarray(on_promo, bool)
    clean = np.flatnonzero(~p & ~metrics.post_promo_mask(p, post_weeks) & ~np.isnan(u) & ~exclude)
    first = np.median(u[clean[:window]]) if len(clean) else np.nan
    out = np.empty_like(u)
    for t in range(len(u)):
        hist = clean[clean < t][-window:]
        out[t] = np.median(u[hist]) if len(hist) >= max(3, window // 2) else first
    return out


@pytest.mark.parametrize("weeks", [0, 1, 2, 5, 9, 60, 157])
@pytest.mark.parametrize("window", [1, 2, 3, 4, 8, 13])
def test_the_baseline_matches_the_plain_version(weeks, window):
    rng = np.random.default_rng(weeks * 100 + window)
    for share in (0.0, 0.2, 0.9):
        u = np.where(rng.random(weeks) < 0.1, np.nan, rng.normal(100, 20, weeks))
        on, out = rng.random(weeks) < share, rng.random(weeks) < 0.1
        np.testing.assert_array_equal(metrics.baseline(u, on, window, 2, out), plain_baseline(u, on, window, 2, out))


@pytest.fixture(params=["demo", "messy"])
def sales(request, tmp_path, monkeypatch):
    """The demo model, and one with missing weeks, no-sale weeks, missing distribution and promotions that overlap."""
    if request.param == "messy":
        path = tmp_path / "messy.duckdb"
        shutil.copyfile(config.DB_PATH, path)
        con = db.connect(path=path)
        con.execute("DELETE FROM fact_market_sales WHERE hash(upc || market || week_ending) % 23 = 0")
        con.execute("UPDATE fact_market_sales SET acv = NULL WHERE hash(market || week_ending) % 11 = 0")
        con.execute("UPDATE fact_market_sales SET units = 0 WHERE hash(upc || week_ending || market) % 37 = 0")
        con.execute("UPDATE fact_market_sales SET on_promo = true WHERE hash(upc || market || week_ending || 'p') % 29 = 0")
        con.close()
        monkeypatch.setattr(config, "DB_PATH", path)
    return request.param


def test_all_series_at_once_match_one_at_a_time(sales):
    db._SERIES.clear()
    db.load_all_promo_series()
    names = [k[:3] for k in db._SERIES if len(k) == 4]
    assert len(names) > 200
    for brand, segment, market in names[::1 if sales == "messy" else 7]:
        one = db.q("promo_series", brand=brand, segment=segment, market=market)
        pd.testing.assert_frame_equal(db.promo_series(brand, segment, market), one, check_dtype=False, rtol=1e-9)


def plain_switching_events():
    """What each promotion took from every other item, one week at a time."""
    s = switching._series()
    s["dev"] = s.baseline - s.units                                     # shortfall vs baseline
    group = company.sibling_groups()
    # two of our brands in one segment also take sales from each other, named group or not
    pairs = s[s.ours].groupby("segment").brand.nunique()
    group = {**{seg: seg for seg, n in pairs.items() if n > 1}, **group}
    s["group"] = s.segment.map(group).astype(object).where(lambda x: x.notna(), None)
    ok = s.units.notna() & s.baseline.notna() & ~s.post            # an item in its own post-promo dip isn't measurable
    # a week where a brand other than ours promoted in a segment: every item there is hit by it
    third = set(map(tuple, s[~s.ours & s.on_promo][["market", "segment", "week_ending"]].values))
    own_on = s[s.ours & s.on_promo].groupby(["market", "group", "week_ending"]).size()
    rows = []
    for (brand, seg, market), g in s[s.ours].groupby(["brand", "segment", "market"]):
        g = g.reset_index(drop=True)
        grp = group.get(seg)
        sibs = s[(s.market == market) & s.ours & (s.group == grp) & ~((s.brand == brand) & (s.segment == seg))] \
            if grp else s.iloc[0:0]
        comps = s[(s.market == market) & ~s.ours & (s.segment == seg)]
        run = (g.on_promo != g.on_promo.shift()).cumsum()
        for _, ev in g[g.on_promo].groupby(run[g.on_promo]):
            if ev.units.isna().any():
                continue
            r = {"brand": brand, "segment": seg, "market": market, "start": ev.week_ending.iloc[0],
                 "weeks": len(ev), "group": grp, "incremental": float((ev.units - ev.baseline).sum()),
                 "inc_own": 0.0, "own_loss": 0.0, "inc_comp": 0.0, "comp_loss": 0.0, "comp_baseline": 0.0,
                 "comp_value": 0.0, "own_value": 0.0}
            for w, u, b in zip(ev.week_ending, ev.units, ev.baseline):
                # own siblings: count the week only if every sibling is measurable and we're the only own promo
                sw = sibs[sibs.week_ending == w]
                if len(sw) and own_on.get((market, grp, w), 0) == 1 and sw.pipe(lambda x: (ok[x.index] & ~x.on_promo).all()) \
                        and not any((market, sg, w) in third for sg in sw.segment):
                    r["inc_own"] += u - b
                    r["own_loss"] += float(sw.dev.sum())
                    r["own_value"] += float((sw.dev * sw.base_price).sum())
                # competitors in the segment: only if no third brand promoted
                cw = comps[comps.week_ending == w]
                if len(cw) and (market, seg, w) not in third and ok[cw.index].all():
                    r["inc_comp"] += u - b
                    r["comp_loss"] += float(cw.dev.sum())
                    r["comp_baseline"] += float(cw.baseline.sum())
                    r["comp_value"] += float((cw.dev * cw.base_price).sum())
            rows.append(r)
    ev = pd.DataFrame(rows, columns=switching.EVENT_COLUMNS)
    return ev


def test_switching_matches_the_plain_version(sales):
    switching._CACHE.clear()
    want = plain_switching_events().reset_index(drop=True)
    assert len(want) > 100 and want.own_loss.ne(0).any() and want.comp_loss.ne(0).any()
    got, want = (d.assign(group=d.group.fillna("none").astype(object)) for d in (switching.measure()["events"], want))
    pd.testing.assert_frame_equal(got, want, check_dtype=False, rtol=1e-8, atol=1e-6)


# ------------------------------------------------------------------ not working it out again
@pytest.fixture
def finished():
    """A live version with its models saved, as after a load."""
    planner.plan()
    prebuild.save()
    path = prebuild.path_for_model()
    yield path
    path.unlink(missing_ok=True)


def new_version(tmp_path, monkeypatch, change=None):
    path = tmp_path / "next.duckdb"
    shutil.copyfile(db.live(), path)
    con = db.connect(path=path)
    con.execute(change or "UPDATE fact_pos SET units = units + 1")           # store sales, which the planner doesn't read
    con.close()
    monkeypatch.setattr(config, "DB_PATH", path)
    planner._CACHE.clear()


def test_a_load_without_market_data_keeps_the_plan(finished, tmp_path, monkeypatch):
    want = planner.plan()
    new_version(tmp_path, monkeypatch)
    monkeypatch.setattr(planner, "response_curves", lambda: pytest.fail("worked out again"))
    prebuild.save(finished)
    assert planner.plan()["slots"] == want["slots"]
    planner._CACHE.clear()
    assert prebuild.load() and planner.plan()["summary"] == want["summary"]            # and it was saved for this version


@pytest.mark.parametrize("change", [
    "UPDATE fact_market_sales SET units = units + 1 WHERE rowid = 0",
    "UPDATE dim_product SET list_price = list_price * 1.01 WHERE is_ours",
    "UPDATE fact_weather SET temp_anomaly_c = temp_anomaly_c + 1 WHERE rowid = 0",
    "DELETE FROM dim_holiday WHERE rowid = 0",
], ids=["one sale", "a list price", "the weather", "a holiday"])
def test_anything_the_planner_reads_means_a_new_plan(finished, tmp_path, monkeypatch, change):
    new_version(tmp_path, monkeypatch, change)
    assert not prebuild._reuse(finished)


def test_company_settings_and_code_mean_a_new_plan(finished, monkeypatch):
    assert prebuild._reuse(finished)
    monkeypatch.setattr(company, "settings", lambda: {"name": "x", "sibling_groups": {"all": ["White"]}})
    assert not prebuild._reuse(finished)
    monkeypatch.undo()
    monkeypatch.setattr(prebuild, "code_version", lambda: "newer")
    assert not prebuild._reuse(finished)


def test_a_missing_or_damaged_file_means_a_new_plan(tmp_path):
    assert not prebuild._reuse(tmp_path / "none.pkl")
    (tmp_path / "half.pkl").write_bytes(b"half")
    assert not prebuild._reuse(tmp_path / "half.pkl")


def test_a_real_load_takes_the_plan_over_from_the_live_version(monkeypatch):
    monkeypatch.setenv("GL_WARM", "1")
    pipeline.run()
    first = snapshots.listing()[0]["id"]
    pipeline.run()                                                       # the same files: nothing for the planner to do
    a, b = (prebuild.pickle.loads((snapshots.folder() / f"{v}.models.pkl").read_bytes()) for v in (first, db.live().stem))
    assert first != db.live().stem and a["inputs"] == b["inputs"] and a["fingerprint"] != b["fingerprint"]
    assert list(a["caches"]["plan"].values())[0]["slots"] == list(b["caches"]["plan"].values())[0]["slots"]
    assert prebuild.load()


def test_the_model_is_opened_by_one_request_at_a_time(monkeypatch):
    """Two opens at the same moment could leave one unable to read pandas tables, which failed a file check now and then."""
    real, inside, most = db.duckdb.connect, [], []

    def slow(*a, **k):
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.02)
        try:
            return real(*a, **k)
        finally:
            inside.pop()

    monkeypatch.setattr(db.duckdb, "connect", slow)
    with ThreadPoolExecutor(6) as pool:
        for con in pool.map(lambda _: db.connect(read_only=True), range(6)):
            con.close()
    assert most == [1] * 6
