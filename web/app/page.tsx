"use client";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Kpi, Legend, PageHead, Status } from "@/components/ui";
import { useApi } from "@/lib/api";
import { AXIS, C, colourFor, money, pct, pts } from "@/lib/format";

type Overview = {
  latest_week: string; our_dollars_l52: number; our_yoy: number; our_units_yoy: number; cat_yoy: number;
  our_share_l52: number; our_share_chg_pts: number; pl_share_l52: number; pl_share_chg_pts: number;
  latest_week_dollars: number; latest_week_yoy: number; dq_high: number; dq_total: number; do_not_quote: string[]; lfl_excluded_market_weeks: number;
};
type Trend = { week_ending: string; dollars: number; dollars_ya: number | null };
type ShareRow = { brand: string; share_chg_pts: number; share_l52: number; is_ours: boolean };
type Issue = { check_name: string; entity: string; detail: string; rows_affected: number };
type Portfolio = { scope?: string; events?: number; events_paying_back?: number; median_lift_pct?: number; median_breakeven_lift?: number; median_breakeven_funded_pct?: number; total_spend?: number; total_incremental_margin?: number; funded_pct?: number; median_net_lift_pct?: number; retailer_gain?: number; win_win_events?: number };

export default function OverviewPage() {
  const o = useApi<Overview>("/api/overview");
  const s = useApi<{ trend: Trend[] }>("/api/sales?scope=ours");
  const sh = useApi<{ change: ShareRow[] }>("/api/share");
  const rep = useApi<{ headlines?: string[]; week?: string; commentary?: string }>("/api/report/latest");
  const q = useApi<{ issues: Issue[] }>("/api/quality");
  const pr = useApi<Portfolio>("/api/promotions/portfolio");
  const pm = useApi<{ segments: { segment: string; yoy: number; l52: number }[] }>("/api/premium");
  const op = useApi<{ rows: { year1_net_margin: number; upside_annual: number }[] }>("/api/opportunities?limit=25");
  const grow = pm.data?.segments.filter((x) => x.yoy > 0.03).sort((a, b) => b.yoy - a.yoy) ?? [];
  const opNet = op.data?.rows.reduce((a, r) => a + r.year1_net_margin, 0);
  const d = o.data;
  const gap = q.data?.issues.find((i) => i.check_name === "pos_vs_shipments");
  const gapPct = gap?.detail.match(/by ([+-]?\d+%)/)?.[1];
  const level = q.data?.issues.find((i) => i.check_name === "feed_level");
  const levelPct = level?.detail.match(/run ([+-]?\d+%)/)?.[1];
  const pl = sh.data?.change.find((c) => c.brand === "Pantry Select");
  return (
    <>
      <PageHead
        title="This week's story"
        lede={d ? `Latest 52 weeks to week ending ${d.latest_week}, all tracked banners. Our brands: Maple Hearth and Hearthstone.` : undefined}
      />
      <Status loading={o.loading} error={o.error} />
      <section className="card story" style={{ marginBottom: 16 }} data-testid="demo-path">
        <h2>The 5-minute story: start here</h2>
        <p className="small muted">Fictional bakery, synthetic NielsenIQ-style, Numerator-style, POS and shipment files generated for this demo. Every problem below was planted on purpose and is listed in growthlens/generate.py.</p>
        <ol>
          <li><Link href="/quality">Why don&apos;t the numbers agree?</Link>{" "}
            {gap ? <>POS for {gap.entity} is {gapPct ?? "well"} off its normal ratio to shipments for {gap.rows_affected} weeks. Before anyone calls that a sales drop, the drill-down shows stores missing from the feed.{level && <> And {level.entity} POS has run {levelPct} against the other feeds for its whole history, which a week-by-week check never sees.</>}</> : "Loading the reconciliation flag…"}</li>
          <li><Link href="/share">Who is taking our share?</Link>{" "}
            {d && pl ? <>Our dollar share is down {Math.abs(d.our_share_chg_pts).toFixed(1)} pts in a flat category; private label (Pantry Select) is up {pl.share_chg_pts.toFixed(1)} pts.</> : null}</li>
          <li><Link href="/promotions">Which promotions pay back?</Link>{" "}
            {pr.data?.events ? <>Across all our items and markets in the latest 52 weeks ({pr.data.events} events), promos lifted units {pct(pr.data.median_lift_pct, 0)} ({pct(pr.data.median_net_lift_pct, 0)} net of sales taken from our own other items) but needed {pct(pr.data.median_breakeven_lift, 0)} to pay back, so {pr.data.events_paying_back} did. The retailer came out {money(pr.data.retailer_gain)}, and {pr.data.win_win_events} events had a funding share that would have left both sides ahead. <Link href="/planner">The 2027 plan</Link> keeps only events where both win.</> : "Loading the promo summary…"}</li>
          <li><Link href="/premium">Where do we grow?</Link>{" "}
            {grow.length ? <>Premium is the bright spot: Hearthstone {grow.map((g) => `${g.segment} ${pct(g.yoy, 0)}`).join(", ")} like-for-like. </> : null}
            {opNet !== undefined ? <>Closing the top 25 distribution gaps is worth about <strong>{money(opNet)}</strong> of year-1 net margin to us (<Link href="/opportunities">ranked list</Link>).</> : null}</li>
          <li><Link href="/reports">Monday report</Link> One click builds the PDF and the Excel file, with Assumptions &amp; limitations always included.</li>
          <li><Link href="/ask">Ask a question, see the SQL</Link> A plain-English question becomes one read-only SELECT, shown before its result.</li>
        </ol>
      </section>
      {d && (
        <div className="grid g5" style={{ marginBottom: 16 }}>
          <Kpi testId="kpi-sales" label="Our sales, latest 52 weeks" value={money(d.our_dollars_l52)}
               delta={`${pct(d.our_yoy)} vs prior 52 weeks (category ${pct(d.cat_yoy)})`} deltaValue={d.our_yoy} />
          <Kpi label="Our dollar share (Maple Hearth + Hearthstone)" value={`${(d.our_share_l52 * 100).toFixed(1)}%`}
               delta={pts(d.our_share_chg_pts)} deltaValue={d.our_share_chg_pts} />
          <Kpi label="Private label share" value={`${(d.pl_share_l52 * 100).toFixed(1)}%`}
               delta={`${pts(d.pl_share_chg_pts)}: the share is moving here`} deltaValue={-d.pl_share_chg_pts} />
          <Kpi label="Latest week, our sales" value={money(d.latest_week_dollars)}
               delta={`${pct(d.latest_week_yoy)} vs same week last year`} deltaValue={d.latest_week_yoy} />
          <Kpi testId="kpi-listing" label="Listing upside, year-1 net margin" value={opNet !== undefined ? money(opNet) : "…"}
               delta="top 25 distribution gaps, after retailer margin and listing fees" />
        </div>
      )}
      <div className="grid g3">
        <Card title="Our weekly sales vs a year ago" className="span2"
              note="Year-ago line = the same week 52 weeks earlier. Dips after spikes are post-promo weeks.">
          <Legend items={[{ name: "Latest 52 weeks", colour: C.ours }, { name: "Year ago", colour: C.comp2 }]} />
          <div style={{ height: 260 }}>
            <ResponsiveContainer>
              <LineChart data={s.data?.trend ?? []} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={60} />
                <Tooltip formatter={(v: number) => money(v)} />
                <Line dataKey="dollars_ya" name="Year ago" stroke={C.comp2} dot={false} strokeWidth={1.5} isAnimationActive={false} />
                <Line dataKey="dollars" name="Latest 52 weeks" stroke={C.ours} dot={false} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Share change, pts" note={<Link href="/share">Who took our share →</Link>}>
          <div style={{ height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={sh.data?.change ?? []} layout="vertical" margin={{ left: 10, right: 16 }}>
                <XAxis type="number" tick={AXIS} />
                <YAxis type="category" dataKey="brand" tick={AXIS} width={96} />
                <Tooltip formatter={(v: number) => pts(v)} />
                <Bar dataKey="share_chg_pts" name="Share change" isAnimationActive={false}>
                  {(sh.data?.change ?? []).map((r) => <Cell key={r.brand} fill={colourFor(r.brand)} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="This week's headlines" className="span2"
              note={rep.data?.week ? `From the weekly report for ${rep.data.week}. ${rep.data.commentary ?? ""}` : "Run the weekly report to fill this in."}>
          {rep.data?.headlines ? (
            <ul className="list-clean">{rep.data.headlines.map((h) => <li key={h}>{h}</li>)}</ul>
          ) : (
            <Link className="btn secondary" href="/reports">Open the weekly report</Link>
          )}
        </Card>
        <Card title="Data quality">
          {d && (
            <>
              <p><strong>{d.dq_total}</strong> issues logged in the last load, <strong className="neg">{d.dq_high}</strong> high severity.</p>
              <p className="small" style={{ marginTop: 8 }}><strong>Don&apos;t quote these this week:</strong></p>
              <ul className="list-clean small" data-testid="do-not-quote">{d.do_not_quote.map((x) => <li key={x}>{x}</li>)}</ul>
              <Link className="btn secondary" href="/quality">Review the discrepancy log</Link>
            </>
          )}
        </Card>
      </div>
    </>
  );
}
