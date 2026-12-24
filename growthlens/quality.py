"""Data quality rules and cross-source reconciliation.

Every check writes rows to `dq_issues` (the discrepancy log) and the run writes a
plain-English methods note to data/runs/. Checks never change data; the cleaning
rules in sql/20_facts.sql do, and each one leaves a flag that is counted here.
"""
from __future__ import annotations

import difflib
from datetime import datetime

import pandas as pd

from . import company, config, filecheck, register

SEV_ORDER = {"high": 0, "medium": 1, "low": 2}


def d(x) -> str:
    """Format a date-like value as YYYY-MM-DD."""
    return "" if x is None or pd.isna(x) else str(pd.Timestamp(x).date())


def _issue(check, source, severity, entity, detail, rows=0, week=None, action="Flagged, not changed"):
    return {"check_name": check, "source": source, "severity": severity, "entity": entity,
            "week_ending": week, "detail": detail, "rows_affected": int(rows), "action": action}


# ----------------------------------------------------------------- rule checks (staged data)
def check_nulls(con) -> list[dict]:
    out = []
    required = {"stg_syndicated": ["market", "upc", "week_ending", "dollars", "units"],
                "stg_pos": ["banner", "store", "upc", "week_ending", "units"],
                "stg_shipments": ["customer", "sku", "week_ending", "cases"]}
    for table, cols in required.items():
        for c in cols:
            n = con.execute(f"SELECT count(*) FROM {table} WHERE {c} IS NULL").fetchone()[0]
            if n:
                out.append(_issue("nulls", table, "high", c, f"{n:,} rows have no {c}", n))
    return out


def check_duplicates(con) -> list[dict]:
    """Duplicates inside one file are an error; the same key in a later file is a resend."""
    out = []
    keys = {"stg_syndicated": "market, upc, week_ending",
            "stg_pos": "banner, store, upc, week_ending",
            "stg_shipments": "customer, sku, week_ending"}
    for table, key in keys.items():
        df = con.execute(f"""
            SELECT {key.split(',')[0]} AS entity, week_ending, load_seq,
                   count(*) - count(DISTINCT ({key})) AS extra
            FROM {table} GROUP BY ALL HAVING count(*) > count(DISTINCT ({key}))
            ORDER BY extra DESC""").df()
        for r in df.itertuples():
            out.append(_issue("duplicates", table, "high", r.entity,
                              f"{r.extra:,} duplicate rows on key ({key}) inside one file", r.extra, r.week_ending,
                              "Auto-fixed: kept one row per key"))
        resent = con.execute(f"""
            WITH k AS (SELECT {key}, count(DISTINCT load_seq) AS files FROM {table} GROUP BY ALL)
            SELECT {key.split(',')[0]} AS entity, week_ending, count(*) AS n FROM k WHERE files > 1
            GROUP BY ALL ORDER BY 2""").df()
        for r in resent.itertuples():
            out.append(_issue("resent_rows", table, "low", r.entity,
                              f"{r.n:,} rows were sent again in a later file; the later file replaced them.",
                              r.n, r.week_ending, "Auto-fixed: latest file wins"))
    return out


def check_gaps(con) -> list[dict]:
    out = []
    syn = con.execute("""
        SELECT m.market, w.week_ending FROM dim_market m CROSS JOIN dim_week w
        ANTI JOIN (SELECT DISTINCT market, week_ending FROM stg_syndicated) s
          ON s.market = m.market AND s.week_ending = w.week_ending
        ORDER BY 1, 2""").df()
    for r in syn.itertuples():
        out.append(_issue("missing_week", "stg_syndicated", "high", r.market,
                          "No rows for this market and week. Not imputed: totals for this week understate the market.",
                          0, r.week_ending))
    pos = con.execute("""
        WITH streams AS (SELECT DISTINCT banner, province FROM stg_pos)
        SELECT s.banner, s.province, w.week_ending FROM streams s CROSS JOIN dim_week w
        SEMI JOIN dim_market m ON upper(m.banner) = s.banner   -- unknown retailers: check_unused_rows
        ANTI JOIN (SELECT DISTINCT banner, province, week_ending FROM stg_pos) p
          ON p.banner = s.banner AND p.province = s.province AND p.week_ending = w.week_ending
        ORDER BY 1, 2, 3""").df()
    for r in pos.itertuples():
        out.append(_issue("missing_week", "stg_pos", "high", f"{r.banner} {r.province}",
                          "POS feed has no rows for this week. Not imputed.", 0, r.week_ending))
    return out


def check_upcs(con) -> list[dict]:
    out = []
    for table in ("stg_syndicated", "stg_pos"):
        df = con.execute(f"""
            SELECT length(upc_digits(upc)) AS len, count(*) AS n, count(DISTINCT upc) AS codes
            FROM {table} WHERE length(upc_digits(upc)) <> 12 GROUP BY 1""").df()
        for r in df.itertuples():
            out.append(_issue("upc_format", table, "medium", f"{r.len}-digit UPC",
                              f"{r.codes} UPC codes arrive with {r.len} digits (check digit missing). "
                              "Restored with the UPC-A check digit formula.", r.n,
                              action="Auto-fixed: check digit appended"))
        un = con.execute(f"""
            SELECT upc12(upc) AS upc, count(*) AS n FROM {table}
            WHERE upc12(upc) NOT IN (SELECT upc FROM dim_product) GROUP BY 1""").df()
        for r in un.itertuples():
            out.append(_issue("upc_unmatched", table, "high", r.upc,
                              "UPC not found in the product master after normalizing.", r.n))
    master = con.execute("SELECT sku FROM dim_product WHERE sku IS NOT NULL").df().sku.tolist()
    aliases = dict(con.execute("SELECT alias_sku, sku FROM sku_aliases").fetchall())
    skus = con.execute("""SELECT sku, count(*) n FROM stg_shipments
                          WHERE sku NOT IN (SELECT sku FROM dim_product WHERE sku IS NOT NULL) GROUP BY 1""").df()
    for r in skus.itertuples():
        guess = difflib.get_close_matches(r.sku, master, n=1, cutoff=0.6)
        if r.sku in aliases:
            out.append(_issue("sku_unmatched", "stg_shipments", "medium", r.sku,
                              f"SKU not in product master. Resolved by approved alias -> {aliases[r.sku]}.", r.n,
                              action="Auto-fixed: config/sku_aliases.csv"))
        else:
            hint = f" Closest master SKU: {guess[0]}. Add it to config/sku_aliases.csv if correct." if guess else ""
            out.append(_issue("sku_unmatched", "stg_shipments", "high", r.sku,
                              f"SKU not in product master; rows excluded from reconciliation.{hint}", r.n))
    return out


def check_unused_rows(con) -> list[dict]:
    """Rows that load but join to nothing, so they never reach a page. Codes missing from the
    product list have their own check (upc_unmatched, sku_unmatched)."""
    out = []
    for source in ("pos", "syndicated", "shipments"):
        table = f"stg_{source}"
        for p in filecheck.check(con.execute(f"SELECT * FROM {table}").df(), source, con)["problems"]:
            if "product list" in p["text"] or "readable" in p["text"] or "store number" in p["text"]:
                continue
            out.append(_issue("rows_not_used", table, "high", ", ".join(p["examples"]) or "no week",
                              f"{p['rows']:,} rows {p['text']}. They are not in any page or total.", p["rows"],
                              action="Not used: fix the file and send it again"))
    return out


# ----------------------------------------------------------------- fixes applied by the model
def check_fixes(con) -> list[dict]:
    out = []
    df = con.execute("""SELECT store, upc, week_ending FROM fact_pos WHERE outlier_replaced""").df()
    for r in df.itertuples():
        out.append(_issue("outlier", "stg_pos", "medium", f"store {r.store} / UPC {r.upc}",
                          "Quantity above 20x this store-item's median. Replaced by the median.", 1,
                          r.week_ending, "Auto-fixed: replaced by median"))
    df = con.execute("""SELECT customer, min(week_ending) w0, max(week_ending) w1, count(*) n
                        FROM fact_shipments WHERE units_as_cases_fixed GROUP BY 1""").df()
    for r in df.itertuples():
        out.append(_issue("units_vs_cases", "stg_shipments", "high", r.customer,
                          f"Cases look keyed as units from {d(r.w0)} to {d(r.w1)} (about units-per-case times normal). "
                          "Divided by units per case.", r.n, r.w0, "Auto-fixed: divided by units per case"))
    return out


# ----------------------------------------------------------------- reconciliation
def build_reconciliation(con) -> None:
    con.execute("""
    CREATE OR REPLACE TABLE recon_weekly AS
    WITH syn AS (
        SELECT m.banner, m.region, f.week_ending, sum(f.units) syn_units
        FROM fact_market_sales f JOIN dim_market m USING (market) JOIN dim_product p USING (upc)
        WHERE p.is_ours GROUP BY ALL),
    pos AS (SELECT banner, region, week_ending, sum(units) pos_units FROM fact_pos
            WHERE upc IN (SELECT upc FROM dim_product WHERE is_ours) GROUP BY ALL),
    pos_streams AS (SELECT DISTINCT banner, region FROM fact_pos),
    shp AS (SELECT banner, region, week_ending, sum(units) ship_units FROM fact_shipments
            WHERE upc IS NOT NULL GROUP BY ALL),
    grid AS (SELECT m.banner, m.region, w.week_ending FROM dim_market m CROSS JOIN dim_week w)
    SELECT g.banner, g.region, g.week_ending,
           syn.syn_units, pos.pos_units, shp.ship_units,
           (ps.banner IS NOT NULL) AS has_pos_feed,
           pos.pos_units / nullif(shp.ship_units, 0) AS pos_to_ship,
           syn.syn_units / nullif(pos.pos_units, 0) AS syn_to_pos,
           syn.syn_units / nullif(shp.ship_units, 0) AS syn_to_ship
    FROM grid g
    LEFT JOIN syn USING (banner, region, week_ending)
    LEFT JOIN pos USING (banner, region, week_ending)
    LEFT JOIN shp USING (banner, region, week_ending)
    LEFT JOIN pos_streams ps ON ps.banner = g.banner AND ps.region = g.region
    ORDER BY 1, 2, 3""")
    # Each week is judged against the stream's own previous weeks (a rolling median), so a
    # change is caught from the week it starts; the first weeks, with little history, use the
    # whole-history median. A stream that has ALWAYS been off is caught by check_feed_levels.
    w = int(config.ASSUMPTIONS["recon_window_weeks"])
    con.execute(f"""
    CREATE OR REPLACE TABLE recon_weekly AS
    WITH r AS (
      SELECT *,
        median(pos_to_ship) OVER (PARTITION BY banner, region ORDER BY week_ending
                                  ROWS BETWEEN {w} PRECEDING AND 1 PRECEDING) AS pos_roll,
        count(pos_to_ship) OVER (PARTITION BY banner, region ORDER BY week_ending
                                 ROWS BETWEEN {w} PRECEDING AND 1 PRECEDING) AS pos_hist,
        median(pos_to_ship) OVER (PARTITION BY banner, region) AS pos_all,
        median(syn_to_ship) OVER (PARTITION BY banner, region) AS syn_to_ship_norm
      FROM recon_weekly)
    SELECT * EXCLUDE (pos_roll, pos_hist, pos_all),
      CASE WHEN pos_hist >= {w // 2} THEN pos_roll ELSE pos_all END AS pos_to_ship_norm,
      abs(pos_to_ship / CASE WHEN pos_hist >= {w // 2} THEN pos_roll ELSE pos_all END - 1)
          > {config.ASSUMPTIONS['pos_vs_shipment_tolerance']} AS flag_pos_vs_ship,
      abs(syn_to_pos - 1) > {config.ASSUMPTIONS['syndicated_vs_pos_tolerance']} AS flag_syn_vs_pos
    FROM r""")


def check_reconciliation(con) -> list[dict]:
    out = []
    df = con.execute("""
        SELECT banner, region, min(week_ending) w0, max(week_ending) w1, count(*) n_weeks,
               avg(pos_to_ship / pos_to_ship_norm - 1) AS gap
        FROM recon_weekly WHERE flag_pos_vs_ship AND pos_units IS NOT NULL AND ship_units IS NOT NULL
        GROUP BY 1, 2""").df()
    for r in df.itertuples():
        out.append(_issue("pos_vs_shipments", "recon_weekly", "high" if r.n_weeks >= 2 else "medium",
                          f"{r.banner} - {r.region}",
                          f"POS differs from shipments by {r.gap:+.0%} vs its normal ratio in {r.n_weeks} week(s), "
                          f"{d(r.w0)} to {d(r.w1)}. Check the POS feed for missing stores before using these weeks.",
                          r.n_weeks, r.w0))
    df = con.execute("""
        SELECT banner, region, count(*) n_weeks, avg(syn_to_pos - 1) gap, min(week_ending) w0, max(week_ending) w1
        FROM recon_weekly WHERE flag_syn_vs_pos AND pos_units IS NOT NULL AND syn_units IS NOT NULL
        GROUP BY 1, 2""").df()
    for r in df.itertuples():
        out.append(_issue("syndicated_vs_pos", "recon_weekly", "medium", f"{r.banner} - {r.region}",
                          f"Syndicated units differ from POS by more than "
                          f"{config.ASSUMPTIONS['syndicated_vs_pos_tolerance']:.0%} in {r.n_weeks} week(s) "
                          f"(average {r.gap:+.0%}), {d(r.w0)} to {d(r.w1)}.", r.n_weeks, r.w0))
    return out


def check_feed_levels(con) -> list[dict]:
    """A feed that has always been off never strays from its own history. Compare each POS
    feed's usual POS-to-shipments ratio with the middle of all feeds' ratios instead (shipments
    run a few % high everywhere because of stales and returns), and name the stores in the
    store master that never appear in the feed."""
    lv = con.execute("""
        SELECT banner, region, median(pos_to_ship) AS ratio, count(pos_to_ship) AS n_weeks
        FROM recon_weekly WHERE has_pos_feed AND pos_to_ship IS NOT NULL GROUP BY 1, 2""").df()
    if len(lv) < 3:
        return []
    fleet = float(lv.ratio.median())
    tol = config.ASSUMPTIONS["feed_level_tolerance"]
    out = []
    # stores in the store master that never send a row, per feed: small stores that don't stock
    # our items are normal everywhere, so compare the missing share with the other feeds
    miss = con.execute("""
        SELECT s.banner, s.region, s.store, s.acv_weight FROM dim_store s
        WHERE NOT EXISTS (SELECT 1 FROM fact_pos p WHERE p.banner = s.banner AND p.region = s.region
                          AND p.store = s.store)""").df()
    share = miss.groupby(["banner", "region"]).acv_weight.sum()
    for r in lv[(lv.ratio / fleet - 1).abs() > tol].itertuples():
        own = float(share.get((r.banner, r.region), 0.0))
        usual = float(share.drop((r.banner, r.region), errors="ignore").median()) if len(share) > 1 else 0.0
        hint = " Every store in the store master appears, so check units or item coverage."
        if own > usual + 0.03:
            m = miss[(miss.banner == r.banner) & (miss.region == r.region)].sort_values("acv_weight", ascending=False)
            top = m[m.acv_weight.cumsum().shift(fill_value=0) < own - usual]
            hint = (f" Stores that never send data cover {own:.0%} of the banner's sales there, against about "
                    f"{usual:.0%} for the other feeds (small stores that don't stock our items). Start with the "
                    f"biggest: {', '.join(f'{x.store} ({x.acv_weight:.0%})' for x in top.itertuples())}.")
        out.append(_issue("feed_level", "recon_weekly", "high", f"{r.banner} - {r.region}",
                          f"POS has run {r.ratio / fleet - 1:+.0%} against shipments compared with the other feeds "
                          f"for its whole history ({r.n_weeks} weeks): ratio {r.ratio:.2f} vs {fleet:.2f}. "
                          f"A weekly check can't see this because nothing changes." + hint,
                          int(r.n_weeks)))
    return out


# ----------------------------------------------------------------- run + methods note
def run_all(con, load_log: list[dict]) -> dict:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    build_reconciliation(con)
    issues = (check_nulls(con) + check_duplicates(con) + check_gaps(con) + check_upcs(con)
              + check_unused_rows(con) + check_fixes(con) + check_reconciliation(con) + check_feed_levels(con))
    df = pd.DataFrame(issues, columns=["check_name", "source", "severity", "entity", "week_ending",
                                       "detail", "rows_affected", "action"])
    df.insert(0, "run_id", run_id)
    df["week_ending"] = pd.to_datetime(df.week_ending).dt.date
    df = df.sort_values(["severity", "check_name"], key=lambda s: s.map(SEV_ORDER) if s.name == "severity" else s)
    df = register.sync(df, run_id)          # new / recurring / acknowledged, remembered across runs
    con.register("issues_df", df)
    con.execute("CREATE OR REPLACE TABLE dq_issues AS SELECT * FROM issues_df")
    con.unregister("issues_df")
    note = methods_note(con, run_id, df, load_log)
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.RUNS_DIR / f"{run_id}_methods.md"
    path.write_text(note)
    (config.RUNS_DIR / "latest_methods.md").write_text(note)
    con.execute("CREATE TABLE IF NOT EXISTS dq_runs (run_id VARCHAR, run_at TIMESTAMP, issues INT, high INT, note_path VARCHAR)")
    con.execute("INSERT INTO dq_runs VALUES (?, now(), ?, ?, ?)",
                [run_id, len(df), int((df.severity == "high").sum()), config.rel(path)])
    return {"run_id": run_id, "issues": len(df), "note": str(path)}


def methods_note(con, run_id: str, issues: pd.DataFrame, load_log: list[dict]) -> str:
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("fact_market_sales", "fact_pos", "fact_shipments", "fact_panel")}
    pos_n, all_n = con.execute("SELECT (SELECT count(DISTINCT banner) FROM fact_pos), "
                               "(SELECT count(DISTINCT banner) FROM dim_market)").fetchall()[0]
    wk = con.execute("SELECT min(week_ending), max(week_ending), count(*) FROM dim_week").fetchone()
    lines = [
        f"# Methods note, run {run_id}",
        "",
        f"_{company.label()}_",
        "",
        "Written automatically by the pipeline. Labels: **[Confirmed]** = measured in this run; "
        "**[Assumption]** = a rule or parameter we chose; **[Unknown]** = cannot be checked from these files.",
        "",
        "## Sources loaded",
        "",
        "| File | Detected as | Rows | Mapping |",
        "|---|---|---|---|",
    ]
    for l in load_log:
        lines.append(f"| {l['file']} | {l['source_type']} | {l['rows']:,} | "
                     f"{'saved mapping reused' if l.get('reused_saved_mapping') else 'auto-mapped and saved'} |")
    lines += [
        "",
        f"[Confirmed] Calendar: {wk[2]} weeks, week ending {wk[0]} to {wk[1]} (Saturday week-ending).",
        f"[Confirmed] Model rows: syndicated {counts['fact_market_sales']:,}; POS {counts['fact_pos']:,}; "
        f"shipments {counts['fact_shipments']:,}; panel {counts['fact_panel']:,}.",
        "",
        "## Cleaning rules (sql/20_facts.sql)",
        "",
        "1. [Assumption] UPCs are normalized to 12-digit UPC-A; an 11-digit code gets its check digit recomputed.",
        "2. [Assumption] Duplicate rows on the natural key are dropped, keeping one.",
        "3. [Assumption] A POS quantity above 20x the store-item median is a keying error and is replaced by the median.",
        "4. [Assumption] A shipment row about units-per-case times its normal level was keyed in units and is divided back.",
        "5. [Assumption] SKU aliases in config/sku_aliases.csv are applied only after an analyst approves them.",
        "6. [Assumption] Missing weeks are not imputed. Affected totals are understated and flagged.",
        "",
        "## Reconciliation method",
        "",
        "Units for our UPCs are compared weekly by banner and region across three sources. "
        f"Each week's POS-to-shipments ratio is compared with the stream's previous "
        f"{config.ASSUMPTIONS['recon_window_weeks']} weeks (shipments run a little high because of stales and "
        f"returns); a week is flagged when it strays more than "
        f"{config.ASSUMPTIONS['pos_vs_shipment_tolerance']:.0%} from that rolling norm. A feed whose usual ratio "
        f"sits more than {config.ASSUMPTIONS['feed_level_tolerance']:.0%} away from the other feeds' is flagged "
        f"as always off, with the stores the store master lists but the feed never sends. Syndicated vs POS is "
        f"flagged past {config.ASSUMPTIONS['syndicated_vs_pos_tolerance']:.0%}.",
        "",
        "## Findings this run",
        "",
        f"[Confirmed] {len(issues)} issues logged ("
        + ", ".join(f"{k} {v}" for k, v in issues.status.value_counts().items()) + "): "
        + ", ".join(f"{k} {v}" for k, v in issues.severity.value_counts().reindex(["high", "medium", "low"]).fillna(0).astype(int).items())
        + ".",
        "",
        "| Check | Severity | Entity | Week | Detail | Action |",
        "|---|---|---|---|---|---|",
    ]
    grouped = issues.groupby(["check_name", "severity", "source"], sort=False)
    for (chk, sev, src), g in grouped:
        if len(g) > 4:
            lines.append(f"| {chk} | {sev} | {g.entity.nunique()} entities in {src} | {d(g.week_ending.min())} to {d(g.week_ending.max())} | "
                         f"{len(g)} rows, e.g. {g.detail.iloc[0]} | {g.action.iloc[0]} |")
        else:
            for r in g.itertuples():
                lines.append(f"| {chk} | {sev} | {r.entity} | {d(r.week_ending)} | {r.detail} | {r.action} |")
    lines += [
        "",
        "## Limits",
        "",
        "- [Unknown] Why the POS feed dropped stores; the tool can show the gap, not its cause.",
        "- [Unknown] Whether syndicated projections cover all outlets in each region.",
        f"- [Confirmed] {pos_n} of {all_n} retailers send store-level POS, so POS checks cover only those.",
    ]
    return "\n".join(lines) + "\n"
