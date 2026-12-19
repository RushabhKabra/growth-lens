"use client";
import { useMemo, useState } from "react";
import { Bar, CartesianGrid, Cell, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Kpi, Legend, PageHead, Select, Status } from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, money, num, pct, tone } from "@/lib/format";

type Ev = { event: number; start: string; weeks: number; depth_pct: number; units: number; baseline: number; incremental: number; lift_pct: number; post_dip_pct: number | null; spend: number; roi: number };
type Data = {
  series: { week_ending: string; units: number; baseline: number; on_promo: boolean }[];
  events: Ev[];
  summary: { events?: number; avg_lift_pct?: number; avg_post_dip_pct?: number; total_incremental?: number; total_spend?: number; avg_roi?: number };
  calendar: { week_ending: string; banner: string; brand: string; upcs_on_promo: number; avg_discount: number }[];
  assumptions: Record<string, number>;
};

export default function PromotionsPage() {
  const f = useApi<{ our_segments: string[]; banners: string[] }>("/api/filters");
  const [pick, setPick] = useState("Maple Hearth|Hamburger Buns");
  const [banner, setBanner] = useState("Northway Grocers");
  const [brand, segment] = pick.split("|");
  const { data, loading, error } = useApi<Data>(`/api/promotions?${qs({ brand, segment, banner })}`);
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
      <PageHead title="Promotions" lede="Baseline vs incremental sales, lift, post-promo dip and promo ROI for one product line at one retailer.">
        <Select label="Our product line" value={pick} options={f.data?.our_segments ?? [pick]} onChange={setPick} />
        <Select label="Retailer" value={banner} options={f.data?.banners ?? [banner]} onChange={setBanner} />
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi label="Promo events (2 years)" value={num(s.events)} />
        <Kpi label="Average lift" value={pct(s.avg_lift_pct, 0)} />
        <Kpi label="Average post-promo dip" value={pct(s.avg_post_dip_pct, 0)} deltaValue={s.avg_post_dip_pct} delta="week after each promo vs baseline" />
        <Kpi testId="kpi-roi" label="Promo ROI, all events" value={pct(s.avg_roi, 0)} deltaValue={s.avg_roi}
             delta={`${money(s.total_spend)} spend for ${num(s.total_incremental)} extra units`} />
      </div>
      <div className="grid g2">
        <Card title="Weekly units vs baseline" className="span2"
              note={a ? `Baseline = median of the ${a.baseline_window_weeks} previous clean weeks (no promo, not the week after one). Incremental = actual − baseline in promo weeks.` : undefined}>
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
              note={a ? `ROI = (incremental margin − margin lost in the dip − spend) / spend. Spend = discount on every promo unit + $${a.promo_fixed_fee.toLocaleString("en-CA")} fee. Margin assumption: ${(a.gross_margin_pct * 100).toFixed(0)}% of net price after a ${(a.retailer_margin_pct * 100).toFixed(0)}% retailer margin.` : undefined}>
          <div className="table-wrap">
            <table data-testid="promo-table">
              <thead><tr><th>Start</th><th className="n">Weeks</th><th className="n">Discount</th><th className="n">Units</th><th className="n">Baseline</th><th className="n">Incremental</th><th className="n">Lift</th><th className="n">Post dip</th><th className="n">Spend</th><th className="n">ROI</th></tr></thead>
              <tbody>
                {(data?.events ?? []).slice().reverse().map((e) => (
                  <tr key={e.event}>
                    <td>{e.start}</td><td className="n">{e.weeks}</td><td className="n">{pct(e.depth_pct, 0, false)}</td><td className="n">{num(e.units)}</td>
                    <td className="n">{num(e.baseline)}</td><td className="n">{num(e.incremental)}</td><td className="n">{pct(e.lift_pct, 0)}</td>
                    <td className={`n ${tone(e.post_dip_pct)}`}>{pct(e.post_dip_pct, 0)}</td><td className="n">{money(e.spend)}</td>
                    <td className={`n ${tone(e.roi)}`}>{pct(e.roi, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
                                 style={{ background: c ? (b === "Maple Hearth" || b === "Hearthstone" ? "#f1d5c4" : "#dfe5e8") : undefined }}>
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
