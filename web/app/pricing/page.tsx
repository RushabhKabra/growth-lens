"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, EmptyNote, Legend, PageHead, Select, Status } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { chartBrands, colourFor, useCompany } from "@/lib/company";
import { AXIS, C, money, pct, tone } from "@/lib/format";

type Elasticity = { elasticity: number; ci_low: number; ci_high: number; promo_elasticity: number; promo_ci_low: number; promo_ci_high: number; n: number; r2: number };
type Data = {
  trend: { week_ending: string; brand: string; avg_price: number; base_price: number }[];
  gaps: { segment: string; our_brand: string; competitor: string; our_price: number; competitor_price: number; price_index: number }[];
  elasticity: Elasticity | null; method: string;
  margin: { change_week: string; price_change_pct: number; units_change_pct: number; margin_change_pct: number; margin_change_per_week: number; method: string } | Record<string, never>;
};

export default function PricingPage() {
  const f = useApi<{ our_segments: string[] }>("/api/filters");
  const co = useCompany();
  const [chosen, setPick] = useState<string | null>(null);
  const pick = chosen ?? co?.start.price.join("|") ?? "";
  const [brand, segment] = pick ? pick.split("|") : ["", ""];
  const { data, loading, error } = useApi<Data>(pick ? `/api/pricing?${qs({ brand, segment })}` : f.error ? "/api/pricing" : null);
  const brands = useMemo(() => [...new Set((data?.trend ?? []).map((t) => t.brand))], [data]);
  const wide = useMemo(() => {
    const m = new Map<string, Record<string, number | string>>();
    for (const t of data?.trend ?? []) {
      const r = m.get(t.week_ending) ?? { week_ending: t.week_ending };
      r[t.brand] = t.base_price;
      m.set(t.week_ending, r);
    }
    return [...m.values()];
  }, [data]);
  const noFlag = !!co?.missing.includes("promotions");
  const charted = [...new Set([...(brands.includes(brand) ? [brand] : []), ...chartBrands(brands, co)])];
  const e = data?.elasticity;
  const gaps = (data?.gaps ?? []).filter((g) => g.segment === segment && g.our_brand === brand);
  return (
    <>
      <PageHead title="Pricing" lede="Regular shelf prices, price gaps vs competitors and price elasticity with its confidence interval.">
        <Select label="Our product line" value={pick} options={f.data?.our_segments ?? [pick]} onChange={setPick} />
      </PageHead>
      <EmptyNote />
      <Status loading={loading} error={error} />
      <div className="grid g3">
        <Card title={`${noFlag ? "Average price paid" : "Regular shelf price"}, ${segment}`} className="span2" note={`${noFlag ? "Unit-weighted price across markets. The market data has no promotion flag, so deal weeks are included." : "Unit-weighted regular (non-promo) price across markets."}${co?.demo ? " The step in March 2026 is our list price increase; competitors followed with smaller moves later." : ""}`}>
          <Legend items={charted.map((b) => ({ name: b, colour: colourFor(b, co) }))} />
          <div style={{ height: 290 }}>
            <ResponsiveContainer>
              <LineChart data={wide} margin={{ top: 8, right: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} domain={["auto", "auto"]} tickFormatter={(v) => `$${v.toFixed(2)}`} width={54} />
                <Tooltip formatter={(v: number) => `$${v.toFixed(2)}`} />
                {charted.map((b) => <Line key={b} dataKey={b} stroke={colourFor(b, co)} dot={false} isAnimationActive={false} strokeWidth={b === brand ? 2.4 : 1.3} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title={`Elasticity, ${brand} ${segment}`} note={data?.method}>
          {e ? (
            <div data-testid="elasticity">
              <div className="kpi"><div className="label">Regular price elasticity</div><div className="value">{e.elasticity.toFixed(2)}</div>
                <div className="delta muted">95% CI {e.ci_low.toFixed(2)} to {e.ci_high.toFixed(2)}</div></div>
              <p style={{ marginTop: 10 }}>A 1% shelf price rise changes units by about <strong>{e.elasticity.toFixed(1)}%</strong>.
                {e.ci_high < -1 ? " Demand is elastic: price rises lose revenue." : e.ci_low > -1 ? " Demand is inelastic: price rises add revenue." : " The interval spans -1, so the revenue effect of a price rise is not clear-cut."}</p>
              <div className="kpi" style={{ marginTop: 10 }}><div className="label">Promo discount elasticity</div><div className="value">{e.promo_elasticity.toFixed(2)}</div>
                <div className="delta muted">95% CI {e.promo_ci_low.toFixed(2)} to {e.promo_ci_high.toFixed(2)}</div></div>
              <p className="small muted" style={{ marginTop: 8 }}>n = {e.n.toLocaleString("en-CA")} weekly observations, R² = {e.r2.toFixed(2)}.</p>
            </div>
          ) : <p className="muted">{noFlag ? "Not measured." : "Not enough data to fit."}</p>}
          <SqlPeek name="elasticity_input" note="SQL builds the model input; the regression is growthlens/metrics.py log_log_elasticity (statsmodels OLS)." />
        </Card>
        <Card title="Did it pay in margin dollars?" note={data?.margin && "method" in data.margin ? data.margin.method : undefined}>
          {data?.margin && "change_week" in data.margin ? (
            <div data-testid="price-margin">
              <p>Regular weeks, 26 before vs 26 after the {data.margin.change_week} increase:</p>
              <div className="table-wrap"><table><tbody>
                <tr><td>Regular shelf price</td><td className={`n ${tone(data.margin.price_change_pct)}`}>{pct(data.margin.price_change_pct)}</td></tr>
                <tr><td>Units per week</td><td className={`n ${tone(data.margin.units_change_pct)}`}>{pct(data.margin.units_change_pct)}</td></tr>
                <tr><td>Our margin per week</td><td className={`n ${tone(data.margin.margin_change_pct)}`}><strong>{pct(data.margin.margin_change_pct)}</strong></td></tr>
                <tr><td>Margin $ per week</td><td className={`n ${tone(data.margin.margin_change_per_week)}`}>{money(data.margin.margin_change_per_week)}</td></tr>
              </tbody></table></div>
            </div>
          ) : <p className="muted">{noFlag ? "Not measured: without a promotion flag, a deal looks like a price change." : "No price change in this line to compare."}</p>}
        </Card>
        <Card title="Price gaps vs competitors, latest 13 weeks" className="span2" note={`Index = our ${noFlag ? "average" : "regular"} price / competitor ${noFlag ? "average" : "regular"} price × 100, same segment and market, averaged across markets. Above 100 = we are dearer.`}>
          <div className="table-wrap"><table data-testid="gap-table">
            <thead><tr><th>Competitor</th><th className="n">Our price</th><th className="n">Their price</th><th className="n">Price index</th></tr></thead>
            <tbody>
              {gaps.map((g) => (
                <tr key={g.competitor}><td>{g.competitor}</td><td className="n">${g.our_price.toFixed(2)}</td><td className="n">${g.competitor_price.toFixed(2)}</td>
                  <td className="n"><strong style={{ color: g.price_index > 110 ? C.neg : undefined }}>{g.price_index.toFixed(0)}</strong></td></tr>
              ))}
            </tbody>
          </table></div>
        </Card>
      </div>
    </>
  );
}
