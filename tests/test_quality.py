"""The pipeline must find every planted problem and apply each documented fix."""
import pandas as pd
import pytest

from growthlens import db, generate


@pytest.fixture(scope="module")
def issues():
    con = db.connect(read_only=True)
    try:
        return con.execute("SELECT * FROM dq_issues").df()
    finally:
        con.close()


@pytest.fixture()
def con():
    c = db.connect(read_only=True)
    yield c
    c.close()


def has(issues, check, entity_contains="", week=None):
    hit = issues[(issues.check_name == check) & issues.entity.str.contains(entity_contains, case=False)]
    if week:
        hit = hit[pd.to_datetime(hit.week_ending) == pd.Timestamp(week)]
    return len(hit) > 0


def test_missing_weeks_found(issues):
    assert has(issues, "missing_week", "Cedar Market - Atlantic", "2025-08-09")
    assert has(issues, "missing_week", "Cedar Market - Atlantic", "2025-08-16")
    assert has(issues, "missing_week", "LAKESHORE FOODS ON", "2025-12-27")


def test_duplicates_found_and_removed(issues):
    assert has(issues, "duplicates", "NORTHWAY", "2026-06-13")
    con = db.connect(read_only=True)
    n = con.execute("""SELECT count(*) - count(DISTINCT (store, upc, week_ending)) FROM fact_pos""").fetchone()[0]
    con.close()
    assert n == 0


def test_upc_mismatch_found_and_fixed(issues):
    assert has(issues, "upc_format", "11-digit")
    assert has(issues, "sku_unmatched", "MH-WHT-675-B")
    con = db.connect(read_only=True)
    unmatched = con.execute("SELECT count(*) FROM fact_pos WHERE upc NOT IN (SELECT upc FROM dim_product)").fetchone()[0]
    ship_unmatched = con.execute("SELECT count(*) FROM fact_shipments WHERE upc IS NULL").fetchone()[0]
    con.close()
    assert unmatched == 0 and ship_unmatched == 0


def test_units_vs_cases_found_and_fixed(issues):
    assert has(issues, "units_vs_cases", "VALUMAX DC ON")
    con = db.connect(read_only=True)
    fixed = con.execute("""SELECT min(week_ending), max(week_ending) FROM fact_shipments
                           WHERE units_as_cases_fixed""").fetchone()
    con.close()
    assert str(fixed[0]) == "2026-07-04" and str(fixed[1]) == "2026-07-25"


def test_pos_vs_shipments_disagreement_found(issues):
    row = issues[(issues.check_name == "pos_vs_shipments") & (issues.entity == "Lakeshore Foods - Quebec")]
    assert len(row) == 1
    assert row.rows_affected.iloc[0] == 5          # the 5 weeks with missing stores


def test_outlier_found(issues):
    assert has(issues, "outlier", "NAB004", "2026-02-14")


def test_no_false_alarms_on_clean_streams(issues):
    flagged = set(issues[issues.check_name == "pos_vs_shipments"].entity)
    assert flagged == {"Lakeshore Foods - Quebec"}


def test_methods_note_written():
    from growthlens import config
    note = (config.RUNS_DIR / "latest_methods.md").read_text()
    assert "## Cleaning rules" in note and "[Assumption]" in note and "[Confirmed]" in note


def test_upc_check_digit_sql_matches_python():
    con = db.connect(read_only=True)
    try:
        for eleven in ("06234500107", "07123400149", "04999900233"):
            sql = con.execute(f"SELECT upc12('{eleven}')").fetchone()[0]
            assert sql == eleven + generate.upc_check_digit(eleven)
    finally:
        con.close()


def test_like_for_like_drops_counterparts_of_missing_weeks():
    con = db.connect(read_only=True)
    try:
        dropped = con.execute("SELECT DISTINCT market, week_ending FROM v_lfl_excluded ORDER BY 2").fetchall()
        n_l52 = con.execute("""SELECT count(DISTINCT week_ending) FROM v_sales_lfl
                               WHERE market = 'Cedar Market - Atlantic' AND l52_bucket = 'L52'""").fetchone()[0]
    finally:
        con.close()
    # P52 is missing W/E 2025-08-09 and 08-16, so their L52 counterparts are left out too
    assert [str(w) for _, w in dropped] == ["2026-08-08", "2026-08-15"]
    assert n_l52 == 50


def test_stream_table_counts_each_flagged_week_once():
    from growthlens import analytics
    lq = [s for s in analytics.quality()["streams"] if s["banner"] == "Lakeshore Foods" and s["region"] == "Quebec"][0]
    assert lq["flagged_weeks"] == 5    # same 5 weeks the discrepancy log and the chart show


def test_feed_that_was_always_off_is_flagged_with_its_missing_stores(con):
    df = con.execute("SELECT entity, detail FROM dq_issues WHERE check_name = 'feed_level'").df()
    assert list(df.entity) == ["Northway Grocers - West"]          # planted: never sent 3 stores
    for store in ("NAB002", "NAB007", "NAB012"):
        assert store in df.detail.iloc[0]
    # the weekly check alone sees nothing there, because nothing changes
    n = con.execute("""SELECT count(*) FROM recon_weekly WHERE flag_pos_vs_ship
                       AND banner = 'Northway Grocers' AND region = 'West'""").fetchone()[0]
    assert n == 0


def test_rolling_norm_still_catches_the_five_week_gap(con):
    weeks = con.execute("""SELECT week_ending FROM recon_weekly WHERE flag_pos_vs_ship
                           AND banner = 'Lakeshore Foods' AND region = 'Quebec' ORDER BY 1""").df()
    assert len(weeks) == 5 and str(weeks.week_ending.iloc[0])[:10] == "2026-09-05"
