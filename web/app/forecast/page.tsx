"use client";
import { useEffect, useMemo, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Kpi, Legend, PageHead, Select, Status, TagSelect } from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, money, pct, tone } from "@/lib/format";

type Week = { week_ending: string; forecast: number; low: number; high: number; year_ago: number | null; promo_share: number; holidays: string[] };
type Backtest = {
  origins: number; weeks_scored: number; weekly_error: number; naive_weekly_error: number; beats_naive: boolean;
  total_error: number; naive_total_error: number; range_coverage: number; total_range_coverage: number; level: number;
};
type Series = {
  key: string;
  history: { week_ending: string; dollars: number }[];
  forecast: Week[];
  total: { forecast: number; low: number; high: number; year_ago: number | null; vs_year_ago: number | null; last_13: number; vs_last_13: number };
  drivers: { trend_per_year: number; promo_effect: number; fit_r2: number; n_weeks: number };
  backtest: Backtest;
};
type Forecast = { scope: string; by: string; horizon: number; last_actual_week: string; first_week: string; last_week: string; series: Series[]; method: string };

const BY: Record<string, string> = { Total: "total", Retailer: "banner", Region: "region", Segment: "segment" };
const BAND = "#dbe5ef";

/** How far to trust it, in words. */
function trust(b: Backtest): { neg: boolean; text: string } {
  if (!b?.origins) return { neg: false, text: "Not enough history to test this forecast." };
  if (!b.beats_naive)
    return { neg: true, text: `Week by week it did no better than "same week last year" (${pct(b.weekly_error, 0, false)} vs ${pct(b.naive_weekly_error, 0, false)} off). Use the 13-week total, not the weekly shape.` };
  return { neg: false, text: `Week by week it was ${pct(b.weekly_error, 0, false)} off on average, against ${pct(b.naive_weekly_error, 0, false)} for "same week last year".` };
}

export default function ForecastPage() {
  const [scope, setScope] = useState("Our brands");
  const [by, setBy] = useState("Total");
  const [attr, setAttr] = useState("All");
  const [key, setKey] = useState<string | null>(null);
  const { data, loading, error } = useApi<Forecast>(`/api/forecast?${qs({ scope: scope === "Our brands" ? "ours" : "all", by: BY[by], attr })}`);
  useEffect(() => setKey(null), [scope, by]);
  const s = data?.series.find((x) => x.key === key) ?? data?.series[0];

  const chart = useMemo(() => {
    if (!s) return [];
    const hist = s.history.map((h) => ({ week_ending: h.week_ending, actual: h.dollars }));
    const last = hist[hist.length - 1];          // join the forecast to the latest actual so the lines meet
    const bridge = last ? [{ ...last, forecast: last.actual, band: [last.actual, last.actual] as [number, number] }] : [];
    return [...hist.slice(0, -1), ...bridge,
      ...s.forecast.map((f) => ({ week_ending: f.week_ending, forecast: f.forecast, band: [f.low, f.high] as [number, number], year_ago: f.year_ago }))];
  }, [s]);

  const t = s?.total;
  const b = s?.backtest;
  const tr = b ? trust(b) : null;
  return (
    <>
      <PageHead title="Forecast" lede={data ? `Weekly sales for the next 13 weeks, ${data.first_week} to ${data.last_week}, and the range they are likely to land in.` : "Weekly sales for the next 13 weeks, and the range they are likely to land in."}>
        <Select label="Scope" value={scope} options={["Our brands", "Whole category"]} onChange={setScope} />
        <Select label="Break down by" value={by} options={Object.keys(BY)} onChange={setBy} />
        <TagSelect value={attr} onChange={setAttr} />
      </PageHead>
      <Status loading={loading} error={error} />
      {data && s && t && b && (
        <>
          <div className="kpis" style={{ marginBottom: 16 }}>
            <Kpi testId="fc-total" label={`Next 13 weeks${by === "Total" ? "" : `, ${s.key}`}`} value={money(t.forecast)}
                 delta={`likely ${money(t.low)} to ${money(t.high)}`} />
            <Kpi testId="fc-vs-ya" label="Against the same weeks last year" value={pct(t.vs_year_ago)}
                 delta={t.year_ago ? `last year ${money(t.year_ago)}` : undefined} />
            <Kpi label="Against the last 13 weeks" value={pct(t.vs_last_13)} delta={`last 13 weeks ${money(t.last_13)}`} />
            <Kpi testId="fc-accuracy" label="13-week total, backtest error" value={pct(b.total_error, 1, false)}
                 delta={`"same weeks last year" was ${pct(b.naive_total_error, 1, false)} off`} />
          </div>

          <div className="row" style={{ marginBottom: 16 }}>
            <section className="card wide">
              <div className="card-head">
                <h2>{by === "Total" ? "Weekly sales and forecast" : `${s.key}: weekly sales and forecast`}</h2>
                <Legend items={[{ name: "Actual", colour: C.ours }, { name: "Forecast", colour: C.ours2 }, { name: "Likely range", colour: BAND }, { name: "Same week last year", colour: C.comp2 }]} />
              </div>
              <div style={{ height: 300 }} data-testid="fc-chart">
                <ResponsiveContainer>
                  <ComposedChart data={chart} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
                    <CartesianGrid stroke={C.line} vertical={false} />
                    <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                    <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={62} domain={["auto", "auto"]} />
                    <Tooltip formatter={(v: number | [number, number]) => (Array.isArray(v) ? `${money(v[0])} to ${money(v[1])}` : money(v))} />
                    <ReferenceLine x={data.last_actual_week} stroke={C.muted} strokeDasharray="2 3" />
                    <Area dataKey="band" name="Likely range" stroke="none" fill={BAND} fillOpacity={0.9} isAnimationActive={false} />
                    <Line dataKey="year_ago" name="Same week last year" stroke={C.comp2} dot={false} strokeWidth={1.5} isAnimationActive={false} />
                    <Line dataKey="actual" name="Actual" stroke={C.ours} dot={false} strokeWidth={2.5} isAnimationActive={false} />
                    <Line dataKey="forecast" name="Forecast" stroke={C.ours2} strokeDasharray="6 4" dot={false} strokeWidth={2.5} isAnimationActive={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </section>
            <section className="card side" data-testid="fc-trust">
              <h2>How far to trust it</h2>
              <p className={`small ${tr?.neg ? "neg" : ""}`} style={{ marginTop: 0 }}>{tr?.text}</p>
              <div style={{ display: "grid", gap: 8 }}>
                <div className="stat-box"><div className="small muted">Past weeks inside the likely range</div>
                  <strong>{pct(b.range_coverage, 0, false)}</strong> <span className="small muted">of {b.weeks_scored} (aim {pct(b.level, 0, false)})</span></div>
                <div className="stat-box"><div className="small muted">Past 13-week totals inside their range</div>
                  <strong>{pct(b.total_range_coverage, 0, false)}</strong> <span className="small muted">of {b.origins}</span></div>
                <div className="stat-box"><div className="small muted">Underlying trend</div>
                  <strong className={tone(s.drivers.trend_per_year)}>{pct(s.drivers.trend_per_year)}</strong> <span className="small muted">a year, after season, holidays and promotions</span></div>
              </div>
              <p className="note small muted">Tested by forecasting 13 weeks from {b.origins} past starting points and comparing with what sold.</p>
            </section>
          </div>

          {data.series.length > 1 && (
            <Card title={`By ${by.toLowerCase()}`} note="Select a row to chart it.">
              <div className="table-wrap">
                <table data-testid="fc-series">
                  <thead><tr><th>{by}</th><th className="n">Next 13 weeks</th><th className="n">Likely range</th><th className="n">vs last year</th><th className="n">Trend a year</th><th className="n">Weekly error</th><th className="n">&quot;Last year&quot; error</th></tr></thead>
                  <tbody>{data.series.map((x) => (
                    <tr key={x.key} className={`clickable ${x.key === s.key ? "selected" : ""}`} tabIndex={0} aria-selected={x.key === s.key}
                        onClick={() => setKey(x.key)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setKey(x.key); } }}>
                      <td>{x.key}</td>
                      <td className="n">{money(x.total.forecast)}</td>
                      <td className="n muted">{money(x.total.low)} to {money(x.total.high)}</td>
                      <td className={`n ${tone(x.total.vs_year_ago)}`}>{pct(x.total.vs_year_ago)}</td>
                      <td className={`n ${tone(x.drivers.trend_per_year)}`}>{pct(x.drivers.trend_per_year)}</td>
                      <td className={`n ${x.backtest.beats_naive ? "" : "neg"}`}>{pct(x.backtest.weekly_error, 0, false)}</td>
                      <td className="n muted">{pct(x.backtest.naive_weekly_error, 0, false)}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            </Card>
          )}

          <div style={{ marginTop: 16 }}>
            <Card title="Week by week" note={data.method}>
              <div className="table-wrap">
                <table data-testid="fc-weeks">
                  <thead><tr><th>Week ending</th><th className="n">Forecast</th><th className="n">Likely range</th><th className="n">Same week last year</th><th className="n">Sales on promotion (assumed)</th><th>Holiday</th></tr></thead>
                  <tbody>{s.forecast.map((f) => (
                    <tr key={f.week_ending}>
                      <td>{f.week_ending}</td>
                      <td className="n">{money(f.forecast)}</td>
                      <td className="n muted">{money(f.low)} to {money(f.high)}</td>
                      <td className="n">{money(f.year_ago)}</td>
                      <td className="n">{pct(f.promo_share, 0, false)}</td>
                      <td>{f.holidays.join(", ")}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
