"""The Monday routine: inbox -> pipeline -> register -> report. Runs last (file name)
because it adds an upload to the test data."""
import shutil

from growthlens import analytics, config, register, weekly


def test_weekly_loads_inbox_resolves_issue_and_reports_the_change():
    config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(config.SAMPLE_DIR / "lakeshore_on_resend_2025-12-27.csv", config.INBOX_DIR)
    (config.INBOX_DIR / "unknown_layout.csv").write_text("Region,Mystery Col,Value\nON,a,1\n")
    weekly.report.run()                          # a "last Monday" report to compare against

    out = weekly.run()

    assert [f["file"] for f in out["inbox"]["loaded"]] == ["lakeshore_on_resend_2025-12-27.csv"]
    assert out["inbox"]["needs_mapping"][0]["file"] == "unknown_layout.csv"
    assert (config.INBOX_DIR / "unknown_layout.csv").exists()          # left for the analyst
    issues = analytics.quality()["issues"]
    assert not any(i["check_name"] == "missing_week" and "LAKESHORE" in i["entity"] for i in issues)
    assert any(r["entity"] == "LAKESHORE FOODS ON" for r in register.resolved())
    assert any("Data issues resolved" in line for line in out["report"]["since_last"])


def test_register_statuses_and_acknowledge():
    issues = analytics.quality()["issues"]
    assert {i["status"] for i in issues} <= {"new", "recurring", "acknowledged"}
    key = next(i["issue_key"] for i in issues if i["check_name"] == "pos_vs_shipments")
    out = register.acknowledge(key, "Priya (POS feeds)", "Asked Lakeshore to resend Sept-Oct")
    assert out["status"] == "acknowledged"
    from growthlens import pipeline
    pipeline.run()                                # still present -> stays acknowledged
    again = next(i for i in analytics.quality()["issues"] if i["issue_key"] == key)
    assert again["status"] == "acknowledged" and again["owner"] == "Priya (POS feeds)"


def test_feed_freshness():
    feeds = {f["source"]: f for f in analytics.quality()["feeds"]}
    assert feeds["pos"]["last_week_loaded"] == "2026-12-12"
    assert feeds["pos"]["next_due"] == "2026-12-22" and feeds["pos"]["status"] == "on time"   # as of 2026-12-20
