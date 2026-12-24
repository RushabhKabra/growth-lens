"use client";
import { useMemo, useState } from "react";
import { Bar, CartesianGrid, Cell, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, EmptyNote, Kpi, Legend, PageHead, Select, Status } from "@/components/ui";
import { AssumptionsPanel, useAssumptions, type Money } from "@/components/Assumptions";
import SqlPeek from "@/components/SqlPeek";
import { NEEDS_DATA, qs, useApi } from "@/lib/api";
import { useCompany } from "@/lib/company";
import { AXIS, C, money, num, pct, tone } from "@/lib/format";

type Ev = { event: number; start: string; weeks: number; depth_pct: number; units: number; baseline: number; incremental: number; lift_pct: number; post_dip_pct: number | null; spend: number; roi: number; breakeven_lift: number | null; breakeven_funded_pct: number; competitor_promo_weeks: number; lift_low: number | null; lift_high: number | null; holiday?: string | null; net_lift_pct: number; retailer_gain: number; retailer_breakeven_funded_pct: number; win_win: boolean; fair_funded_pct: number | null; roi_low?: number | null; roi_high?: number | null };
type Data = {
  series: { week_ending: string; units: number; baseline: number; on_promo: boolean }[];
  events: Ev[];
  summary: { events?: number; avg_lift_pct?: number; avg_post_dip_pct?: number; total_incremental?: number; total_spend?: number; avg_roi?: number; events_paying_back?: number; median_breakeven_lift?: number; median_breakeven_funded_pct?: number; scope?: string; baseline_method?: string; own_switch_rate?: number; comp_switch_rate?: number; retailer_gain?: number; win_win_events?: number };
  calendar: { week_ending: string; banner: string; brand: string; upcs_on_promo: number; avg_discount: number }[];
  assumptions: Record<string, number>;
  defaults: Money;
};

type Portfolio = {
  scope?: string; events?: number; events_paying_back?: number; events_could_pay_back?: number; median_lift_pct?: number; median_breakeven_lift?: number;
  median_breakeven_funded_pct?: number; total_spend?: number; total_incremental_margin?: number; saving_at_breakeven?: number;
  net_after_spend?: number; net_after_spend_low?: number; net_after_spend_high?: number;
  retailer_gain?: number; retailer_events_gaining?: number; joint_value?: number; win_win_events?: number;
};
type View = "ours" | "retailer" | "joint";

/** All our items and markets, latest 52 weeks: the headline the product-level detail below sits under. */
function PortfolioStrip() {
  const { data: p } = useApi<Portfolio>("/api/promotions/portfolio");
  const [view, setView] = useState<View>("ours");
  if (!p?.events) return null;
  const head = view === "ours"
    ? { label: "Our net after trade spend", value: p.net_after_spend, note: `between ${money(p.net_after_spend_low)} and ${money(p.net_after_spend_high)}` }
    : view === "retailer"
      ? { label: "Retailer gain from our events", value: p.retailer_gain, note: `${num(p.retailer_events_gaining)} of ${num(p.events)} events gained the retailer money` }
      : { label: "Joint value, us and the retailer", value: p.joint_value, note: `${num(p.win_win_events)} events won for both sides` };
  return (
    <section className="stack" style={{ marginBottom: 16 }} data-testid="promo-portfolio">
      <div className="card-head" style={{ marginBottom: 0 }}>
        <h2>All our items and markets, latest 52 weeks</h2>
        <div className="seg" role="group" aria-label="Whose result">
          {([["ours", "Our view"], ["retailer", "Retailer view"], ["joint", "Joint"]] as [View, string][]).map(([v, l]) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{l}</button>
          ))}
        </div>
      </div>
      <div className="kpis">
        <Kpi testId="kpi-portfolio-net" label={head.label} value={money(head.value)} delta={head.note} deltaValue={head.value} />
        <Kpi label="Events" value={num(p.events)} delta={`${num(p.events_paying_back)} paid back · ${num(p.events_could_pay_back)} could, with better terms`} />
        <Kpi label="Median unit lift" value={pct(p.median_lift_pct, 0)} delta={`needed ${pct(p.median_breakeven_lift, 0)} to break even`} />
        <Kpi label="Trade spend" value={money(p.total_spend)} delta={`bought ${money(p.total_incremental_margin)} of extra margin`} />
        <Kpi label="Saving at break-even terms" value={money(p.saving_at_breakeven)} delta={`median break-even funding ${pct(p.median_breakeven_funded_pct, 0, false)}`} />
      </div>
    </section>
  );
}

export default function PromotionsPage() {
  const f = useApi<{ our_segments: string[]; markets: string[] }>("/api/filters");
  const co = useCompany();
  const [chosenPick, setPick] = useState<string | null>(null);
  const [chosenMarket, setMarket] = useState<string | null>(null);
  const pick = chosenPick ?? co?.start.promo.slice(0, 2).join("|") ?? "";
  const market = chosenMarket ?? co?.start.promo[2] ?? "";
  const [brand, segment] = pick.split("|");
  const banner = market.split(" - ")[0];
  const asm = useAssumptions();
  const [seasonalOn, setSeasonalOn] = useState(true);
  const { data, loading, error } = useApi<Data>(!pick ? null : `/api/promotions?${qs({ brand, segment, market })}${asm.query ? `&${asm.query}` : ""}${seasonalOn ? "" : "&seasonal=false"}`);
  const s = data?.summary ?? {};
  const cal = useMemo(() => {
    const rows = (data?.calendar ?? []).filter((c) => c.banner === banner);
    const weeks = [...new Set((data?.calendar ?? []).map((c) => c.week_ending))].sort();
    const brands = [...new Set(rows.map((c) => c.brand))].sort();
    const cell = new Map(rows.map((c) => [`${c.brand}|${c.week_ending}`, c]));
    return { weeks, brands, cell };
  }, [data, banner]);
  const a = data?.assumptions;
  return (
    <>
      <PageHead title="Promotion performance" lede="Lift against a seasonal baseline that takes out holidays, weather, regular price and distribution, with what each event needed to pay back and what the retailer made." />
      <EmptyNote />
      <PortfolioStrip />
      <h2 style={{ margin: "8px 0 10px" }}>One product line in one market</h2>
      <div className="toolbar" style={{ marginBottom: 12 }}>
        <Select label="Our product line" value={pick} options={f.data?.our_segments ?? [pick]} onChange={setPick} />
        <Select label="Market (retailer and region)" value={market} options={f.data?.markets ?? [market]} onChange={setMarket} />
        <label className="field" style={{ display: "flex", flexDirection: "row", alignItems: "center", gap: 6 }}>
          <input type="checkbox" checked={seasonalOn} data-testid="seasonal-toggle" onChange={(e) => setSeasonalOn(e.target.checked)} />
          Baseline adjusts for season, holidays and weather
        </label>
      </div>
      {!error?.startsWith(NEEDS_DATA) && <Card title="Assumptions" className="small"><AssumptionsPanel defaults={data?.defaults} values={asm.values} setValues={asm.setValues} /></Card>}
      <div style={{ height: 12 }} />
      <Status loading={loading} error={error} />
      {s.scope && <p className="small muted" style={{ margin: "0 0 8px" }} data-testid="promo-scope">Scope: {s.scope}. The portfolio figure for all items and markets is on the landing page and in the Monday report. Baseline: {s.baseline_method}.</p>}
      <div className="grid g5" style={{ marginBottom: 16 }}>
        <Kpi testId="kpi-switching" label="Where the extra units came from"
             value={s.own_switch_rate !== undefined ? `${pct(1 - s.own_switch_rate - (s.comp_switch_rate ?? 0), 0, false)} new` : "…"}
             delta={s.own_switch_rate !== undefined ? `${pct(s.own_switch_rate, 0, false)} from our other items, ${pct(s.comp_switch_rate ?? 0, 0, false)} from competitors` : undefined} />
        <Kpi label="Average lift" value={pct(s.avg_lift_pct, 0)} delta={`${num(s.events)} events in 2 years`} />
        <Kpi label="Lift needed to break even (median)" value={pct(s.median_breakeven_lift, 0)}
             delta={a ? `at ${(a.trade_funded_pct * 100).toFixed(0)}% of the discount funded by us` : undefined} />
        <Kpi testId="kpi-roi" label="Events that paid back" value={`${num(s.events_paying_back)} of ${num(s.events)}`}
             delta={`ROI ${pct(s.avg_roi, 0)} overall; ${money(s.total_spend)} spend`} deltaValue={s.avg_roi} />
        <Kpi testId="kpi-retailer" label="The retailer's side" value={s.retailer_gain !== undefined ? money(s.retailer_gain) : "…"}
             deltaValue={s.retailer_gain}
             delta={`${num(s.win_win_events ?? 0)} of ${num(s.events)} events had a funding share where both sides gain`} />
      </div>
      <div className="grid g2">
        <Card title="Weekly units vs baseline" className="span2"
              note={a ? `Baseline = median of the ${a.baseline_window_weeks} previous clean weeks: no promo, not in the ${a.post_promo_weeks} weeks after one, and no competitor promo in the same segment and market. Incremental = actual − baseline in promo weeks.` : undefined}>
          <Legend items={[{ name: "Promo week", colour: C.ours }, { name: "Regular week", colour: C.comp2 }, { name: "Baseline", colour: C.ink }]} />
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <ComposedChart data={data?.series ?? []} margin={{ top: 8, right: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} width={60} tickFormatter={(v) => num(v)} />
                <Tooltip formatter={(v: number) => num(v)} />
                <Bar dataKey="units" name="Units" isAnimationActive={false}>
                  {(data?.series ?? []).map((r) => <Cell key={r.week_ending} fill={r.on_promo ? C.ours : C.comp2} />)}
                </Bar>
                <Line dataKey="baseline" name="Baseline" stroke={C.ink} dot={false} strokeWidth={1.6} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Promo events" className="span2"
              note={a ? `ROI = (incremental margin − margin lost in the ${a.post_promo_weeks}-week dip − spend) / spend. Spend = our ${(a.trade_funded_pct * 100).toFixed(0)}% share of the discount on every promo unit + a $${a.promo_fixed_fee.toLocaleString("en-CA")} fee per event. Margin: ${(a.gross_margin_pct * 100).toFixed(0)}% of net price after a ${(a.retailer_margin_pct * 100).toFixed(0)}% retailer margin. These are assumptions (growthlens/config.py); the break-even columns show how sensitive each event is to them. Net of our items = lift after the units our other items lost (measured across all events, growthlens/switching.py). Retailer gain = their margin on the category's extra units, less the part of the discount they pay. Both gain if we fund = the range of funding shares where neither side loses. Small grey ranges under lift and ROI are rough 95% ranges from how noisy this series is around its baseline, including the baseline's own error.` : undefined}>
          <div className="table-wrap">
            <table data-testid="promo-table">
              <thead><tr><th>Start</th><th className="n">Weeks</th><th className="n">Discount</th><th className="n">Units</th><th className="n">Baseline</th><th className="n">Incremental</th><th className="n">Lift</th><th className="n">Net of our items</th><th className="n">Break-even lift</th><th className="n">Post dip</th><th className="n">Spend</th><th className="n">ROI</th><th className="n">Break-even funding</th><th className="n">Retailer gain</th><th className="n">Both gain if we fund</th></tr></thead>
              <tbody>
                {(data?.events ?? []).slice().reverse().map((e) => (
                  <tr key={e.event}>
                    <td>{e.start}{e.holiday && <div className="small muted">{e.holiday}</div>}</td><td className="n">{e.weeks}</td><td className="n">{pct(e.depth_pct, 0, false)}</td><td className="n">{num(e.units)}</td>
                    <td className="n">{num(e.baseline)}</td><td className="n">{num(e.incremental)}</td><td className="n">{pct(e.lift_pct, 0)}{e.lift_low !== null && e.lift_high !== null && <div className="small muted">{(e.lift_low * 100).toFixed(0)} to {(e.lift_high * 100).toFixed(0)}%</div>}</td>
                    <td className="n">{pct(e.net_lift_pct, 0)}</td>
                    <td className="n">{e.breakeven_lift === null ? "n/a" : pct(e.breakeven_lift, 0)}</td>
                    <td className={`n ${tone(e.post_dip_pct)}`}>{pct(e.post_dip_pct, 0)}</td><td className="n">{money(e.spend)}</td>
                    <td className={`n ${tone(e.roi)}`}>{pct(e.roi, 0)}{e.roi_low != null && e.roi_high != null && <div className="small muted">{(e.roi_low * 100).toFixed(0)} to {(e.roi_high * 100).toFixed(0)}%</div>}</td><td className="n">{pct(e.breakeven_funded_pct, 0, false)}</td>
                    <td className={`n ${tone(e.retailer_gain)}`}>{money(e.retailer_gain)}</td>
                    <td className="n">{e.win_win ? `${pct(e.retailer_breakeven_funded_pct, 0, false)}–${pct(e.breakeven_funded_pct, 0, false)}` : <span className="muted">none</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <SqlPeek name="promo_series" note="SQL pulls the weekly series; the baseline, lift and ROI are computed in growthlens/metrics.py and unit-tested." />
        </Card>
        <Card title={`Promo calendar, ${banner}, latest 26 weeks`} className="span2" note="Cell = average discount across that brand's items on promo that week.">
          <div className="table-wrap">
            <table className="heat">
              <thead><tr><th>Brand</th>{cal.weeks.map((w) => <th key={w} style={{ fontSize: 10 }}>{w.slice(5)}</th>)}</tr></thead>
              <tbody>
                {cal.brands.map((b) => (
                  <tr key={b}>
                    <td style={{ textAlign: "left" }}>{b}</td>
                    {cal.weeks.map((w) => {
                      const c = cal.cell.get(`${b}|${w}`);
                      return <td key={w} title={c ? `${c.upcs_on_promo} items, ${(c.avg_discount * 100).toFixed(0)}% off` : "No promo"}
                                 style={{ background: c ? (co?.our_brands.includes(b) ? "#f1d5c4" : "#dfe5e8") : undefined }}>
                        {c ? `${(c.avg_discount * 100).toFixed(0)}` : ""}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}
