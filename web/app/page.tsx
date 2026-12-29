"use client";
import Link from "next/link";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Kpi, Legend, PageHead, Severity, Status } from "@/components/ui";
import { NEEDS_DATA, useApi } from "@/lib/api";
import { colourFor, useCompany, withoutBrand } from "@/lib/company";
import { useCanEdit } from "@/lib/me";
import { AXIS, C, money, pct, pts, tone } from "@/lib/format";

type Overview = {
  latest_week: string; our_dollars_l52: number; our_yoy: number; our_units_yoy: number; cat_yoy: number;
  our_share_l52: number; our_share_chg_pts: number; pl_share_l52: number | null; pl_share_chg_pts: number | null;
  latest_week_dollars: number; latest_week_yoy: number; dq_high: number; dq_total: number; do_not_quote: string[]; lfl_excluded_market_weeks: number;
};
type Trend = { week_ending: string; dollars: number; dollars_ya: number | null };
type ShareRow = { brand: string; share_chg_pts: number; share_l52: number; is_ours: boolean };
type ByRow = { name: string; dollars_l52: number; yoy_pct: number };
type Score = { scope: string; sales_yoy: number | null; cat_yoy: number | null; share_chg_pts: number | null };
type Alert = { alert_key: string; severity: string; status: string; message: string };
type Portfolio = { events?: number; events_paying_back?: number; median_lift_pct?: number; median_breakeven_lift?: number; total_spend?: number; total_incremental_margin?: number; net_after_spend?: number };
type Gap = { description: string; market: string; acv: number; year1_net_margin: number };

export default function HomePage() {
  const co = useCompany();
  const canEdit = useCanEdit();
  const o = useApi<Overview>("/api/overview");
  const s = useApi<{ trend: Trend[] }>("/api/sales?scope=ours");
  const sh = useApi<{ change: ShareRow[] }>("/api/share");
  const by = useApi<{ by: ByRow[] }>("/api/sales?dim=banner&scope=ours");
  const sc = useApi<{ rows: Score[] }>("/api/scorecard?by=banner&weeks=4");
  const tot = useApi<{ rows: Score[] }>("/api/scorecard?by=total&weeks=4");
  const al = useApi<{ alerts: Alert[] }>("/api/alerts");
  const pr = useApi<Portfolio>("/api/promotions/portfolio");
  const op = useApi<{ rows: Gap[] }>("/api/opportunities?limit=25");
  const pm = useApi<{ segments: { segment: string; yoy: number | null }[] }>(co?.premium_brand ? "/api/premium" : null);
  const fc = useApi<{ last_week: string; series: { forecast: { week_ending: string; forecast: number; low: number; high: number; year_ago: number | null }[];
    total: { forecast: number; low: number; high: number; vs_year_ago: number | null } }[] }>("/api/forecast");
  const fcSeries = fc.data?.series[0];
  const fcTotal = fcSeries?.total;
  // Actual weeks, then the forecast joined to the latest actual week so the lines meet.
  const trend: (Partial<Trend> & { week_ending: string; forecast?: number; band?: [number, number] })[] = [...(s.data?.trend ?? [])];
  if (fcSeries && trend.length) {
    const last = trend[trend.length - 1];
    trend[trend.length - 1] = { ...last, forecast: last.dollars, band: [last.dollars!, last.dollars!] };
    for (const f of fcSeries.forecast)
      trend.push({ week_ending: f.week_ending, dollars_ya: f.year_ago, forecast: f.forecast, band: [f.low, f.high] });
  }
  const trendWithForecast = trend;

  const d = o.data;
  const alerts = al.data?.alerts ?? [];
  const high = alerts.filter((a) => a.severity === "high").length;
  const gaps = op.data?.rows ?? [];
  const gapNet = op.data ? gaps.reduce((a, r) => a + r.year1_net_margin, 0) : undefined;
  const score = new Map((sc.data?.rows ?? []).map((r) => [r.scope, r]));
  const total4 = tot.data?.rows[0];
  const shares = [...(sh.data?.change ?? [])].sort((a, b) => b.share_chg_pts - a.share_chg_pts);
  const biggest = new Set([...shares].sort((a, b) => Math.abs(b.share_chg_pts) - Math.abs(a.share_chg_pts)).slice(0, 8).map((r) => r.brand));
  const maxMove = Math.max(0.01, ...shares.map((r) => Math.abs(r.share_chg_pts)));
  const banners = by.data?.by ?? [];
  const totalL52 = banners.reduce((a, r) => a + r.dollars_l52, 0);
  const grow = (pm.data?.segments ?? []).filter((x) => (x.yoy ?? 0) > 0.03).sort((a, b) => (b.yoy ?? 0) - (a.yoy ?? 0));
  const net = pr.data?.net_after_spend ?? (pr.data?.total_incremental_margin !== undefined && pr.data?.total_spend !== undefined ? pr.data.total_incremental_margin - pr.data.total_spend : undefined);

  return (
    <>
      <PageHead title="Home"
                lede={d && co ? `All tracked banners · latest 52 weeks against the prior 52, like-for-like · our brand${co.our_brands.length > 1 ? "s" : ""} ${co.our_brands.join(" and ")}` : undefined}>
        {canEdit && <Link className="btn" href="/reports">Build weekly report</Link>}
      </PageHead>
      <Status loading={o.loading} error={o.error} />

      {d && (
        <div className="kpis" style={{ marginBottom: 16 }}>
          <Kpi testId="kpi-sales" label="Our sales, 52 weeks" value={money(d.our_dollars_l52)}
               delta={`${pct(d.our_yoy)} · category ${pct(d.cat_yoy)}`} deltaValue={d.our_yoy} />
          <Kpi label="Our dollar share" value={`${(d.our_share_l52 * 100).toFixed(1)}%`}
               delta={`${pts(d.our_share_chg_pts)} vs prior 52 weeks`} deltaValue={d.our_share_chg_pts} />
          <Kpi testId="kpi-pl" label="Private label share" value={pct(d.pl_share_l52, 1, false)}
               delta={d.pl_share_chg_pts === null ? "no private label in the data" : `${pts(d.pl_share_chg_pts)}${d.pl_share_chg_pts > 0.05 ? ", taking share" : " vs prior 52 weeks"}`}
               deltaValue={d.pl_share_chg_pts === null ? null : -d.pl_share_chg_pts} />
          <Kpi label="Latest week, our sales" value={money(d.latest_week_dollars)}
               delta={`${pct(d.latest_week_yoy)} vs same week last year`} deltaValue={d.latest_week_yoy} />
          <Kpi testId="kpi-listing" label="Listing upside" value={gapNet !== undefined ? money(gapNet) : op.error ? "–" : "…"}
               delta={op.error ? op.error.replace(NEEDS_DATA, "") : "year-1 net margin, top 25 distribution gaps"} />
        </div>
      )}

      <div className="row" style={{ marginBottom: 16 }}>
        <section className="card wide">
          <div className="card-head">
            <h2>Weekly sales against a year ago, and the next 13 weeks</h2>
            <Legend items={[{ name: "Latest 52 weeks", colour: C.ours }, { name: "Year ago", colour: C.comp2 }, { name: "Forecast", colour: C.ours2 }]} />
          </div>
          <div style={{ height: 260 }} data-testid="home-trend">
            <ResponsiveContainer>
              <ComposedChart data={trendWithForecast} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={60} domain={["auto", "auto"]} />
                <Tooltip formatter={(v: number | [number, number]) => (Array.isArray(v) ? `${money(v[0])} to ${money(v[1])}` : money(v))} />
                <Area dataKey="band" name="Likely range" stroke="none" fill="#dbe5ef" fillOpacity={0.9} isAnimationActive={false} />
                <Line dataKey="dollars_ya" name="Year ago" stroke={C.comp2} dot={false} strokeWidth={1.5} isAnimationActive={false} />
                <Line dataKey="dollars" name="Latest 52 weeks" stroke={C.ours} dot={false} strokeWidth={2.5} isAnimationActive={false} />
                <Line dataKey="forecast" name="Forecast" stroke={C.ours2} strokeDasharray="6 4" dot={false} strokeWidth={2.5} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <p className="note small muted" style={{ marginTop: 8 }} data-testid="home-forecast">
            {fcTotal ? <>Next 13 weeks: <strong>{money(fcTotal.forecast)}</strong> (likely {money(fcTotal.low)} to {money(fcTotal.high)}), {pct(fcTotal.vs_year_ago)} against the same weeks last year. <Link href="/forecast" className="link-more">Forecast</Link></>
              : "Dips after spikes are the weeks after promotions."}
          </p>
        </section>

        <section className="card side stack" data-testid="alerts-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-head" style={{ marginBottom: 0 }}>
            <h2>Alerts</h2>
            {al.data && <span className="small muted">{alerts.length} firing · <strong className="neg">{high} high</strong></span>}
          </div>
          {al.error ? <p className="error small">Could not check the alerts: {al.error.replace(NEEDS_DATA, "")}</p>
            : !al.data ? <p className="muted small">Checking the alert rules…</p>
            : alerts.length === 0 ? <p className="small">Nothing is firing this week.</p>
            : alerts.slice(0, 5).map((a) => (
                <Link key={a.alert_key} href="/alerts" className={`alert-item ${a.severity}`} style={{ marginTop: 0 }}>
                  <Severity level={a.severity} /> {a.message}
                </Link>
              ))}
          <Link className="link-more" href="/alerts" style={{ marginTop: "auto" }}>Open all alerts →</Link>
        </section>
      </div>

      <div className="row" style={{ marginBottom: 16 }}>
        <section className="card wide">
          <div className="card-head"><h2>Retailers</h2><Link className="link-more" href="/sales">Sales detail →</Link></div>
          <div className="table-wrap">
            <table data-testid="retailer-table">
              <thead><tr><th>Retailer</th><th className="n">Our sales, 52 wks</th><th className="n">vs prior 52</th><th className="n">Last 4 wks vs LY</th><th className="n">Share change, 4 wks</th></tr></thead>
              <tbody>
                {banners.map((b) => {
                  const r = score.get(b.name);
                  return (
                    <tr key={b.name}>
                      <td>{b.name}</td>
                      <td className="n">{money(b.dollars_l52, 2)}</td>
                      <td className={`n ${tone(b.yoy_pct)}`}>{pct(b.yoy_pct)}</td>
                      <td className={`n ${tone(r?.sales_yoy)}`}>{pct(r?.sales_yoy)}</td>
                      <td className={`n ${tone(r?.share_chg_pts, 0.05)}`}>{pts(r?.share_chg_pts)}</td>
                    </tr>
                  );
                })}
              </tbody>
              {banners.length > 0 && d && (
                <tfoot><tr><th>All banners</th><td className="n"><strong>{money(totalL52, 2)}</strong></td>
                  <td className={`n ${tone(d.our_yoy)}`}><strong>{pct(d.our_yoy)}</strong></td>
                  <td className={`n ${tone(total4?.sales_yoy)}`}><strong>{pct(total4?.sales_yoy)}</strong></td>
                  <td className={`n ${tone(total4?.share_chg_pts, 0.05)}`}><strong>{pts(total4?.share_chg_pts)}</strong></td></tr></tfoot>
              )}
            </table>
          </div>
        </section>

        <section className="card side">
          <div className="card-head"><h2>Who is moving share</h2><Link className="link-more" href="/share">Detail →</Link></div>
          <p className="small muted" style={{ marginTop: -6 }}>Dollar share change, latest 52 weeks</p>
          <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 14 }}>
            {(shares.length > 9 ? shares.filter((r) => r.is_ours || biggest.has(r.brand)) : shares).map((r) => (
              <div key={r.brand}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span>{r.brand}{r.is_ours ? " (ours)" : co?.private_label_brands.includes(r.brand) ? " (private label)" : ""}</span>
                  <strong className={tone(r.share_chg_pts, 0.05)}>{pts(r.share_chg_pts)}</strong>
                </div>
                <div className="bar-track"><div className="bar-fill" style={{ width: `${Math.max(2, (Math.abs(r.share_chg_pts) / maxMove) * 100)}%`, background: colourFor(r.brand, co) }} /></div>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="row">
        <Link href="/promotions" className="card side" style={{ textDecoration: "none", display: "block" }} data-testid="promo-card">
          <h2>Promotions, 52 weeks</h2>
          {pr.data?.events ? (
            <>
              <div className={`kpi`}><div className={`value ${tone(net)}`}>{money(net)}</div></div>
              <p className="small muted" style={{ marginTop: 4 }}>
                {pr.data.events} events lifted units {pct(pr.data.median_lift_pct, 0)} but needed {pct(pr.data.median_breakeven_lift, 0)} to pay back; {pr.data.events_paying_back} did.
                {" "}{money(pr.data.total_spend)} of trade spend bought {money(pr.data.total_incremental_margin)} of margin.
              </p>
            </>
          ) : <p className="muted small">{pr.data ? "No promotions of ours in the latest 52 weeks." : pr.error ? pr.error.replace(NEEDS_DATA, "") : "Loading…"}</p>}
          <span className="link-more">See every event →</span>
        </Link>

        <section className="card side">
          <div className="card-head"><h2>Where to grow</h2><Link className="link-more" href="/opportunities">All gaps →</Link></div>
          <ol style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 10, fontSize: 14 }}>
            {op.error && <li className="muted small">{op.error.replace(NEEDS_DATA, "")}</li>}
            {gaps.slice(0, 3).map((g) => (
              <li key={g.description + g.market} style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
                <span>{withoutBrand(g.description, co)} · {g.market}<br /><span className="small muted">{g.acv.toFixed(0)}% ACV today</span></span>
                <strong>{money(g.year1_net_margin)}</strong>
              </li>
            ))}
          </ol>
          {grow.length > 0 && <p className="small" style={{ marginTop: 12 }} data-testid="premium-line">Premium is growing: {co?.premium_brand} {grow.map((g) => `${g.segment} ${pct(g.yoy, 0)}`).join(", ")} like-for-like. <Link href="/premium">Premium →</Link></p>}
        </section>

        <section className="card side">
          <div className="card-head"><h2>Data health</h2><Link className="link-more" href="/quality">Review →</Link></div>
          {d && (
            <>
              <div className="kpi"><div className="value">{d.dq_total} issues <span className="small neg" style={{ fontWeight: 600 }}>{d.dq_high} high</span></div></div>
              <p className="small" style={{ marginTop: 8 }}><strong>Don&apos;t quote these this week:</strong></p>
              <ul className="list-clean small" data-testid="do-not-quote">{d.do_not_quote.map((x) => <li key={x}>{x}</li>)}</ul>
            </>
          )}
        </section>
      </div>
    </>
  );
}
