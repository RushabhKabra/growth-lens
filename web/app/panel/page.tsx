"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Status } from "@/components/ui";
import { useApi } from "@/lib/api";
import { NEEDS_DATA } from "@/lib/api";
import { chartBrands, colourFor, isLead, useCompany } from "@/lib/company";
import { AXIS, C } from "@/lib/format";

type Row = { brand: string; period: string; period_end: string; penetration_pct: number; buy_rate: number; trips_per_buyer: number };
type Sw = { from_brand: string; to_brand: string; share_pct: number; comparison: string };

const METRICS: Record<string, { key: keyof Row; label: string; fmt: (v: number) => string }> = {
  "Household penetration": { key: "penetration_pct", label: "% of households buying in the period", fmt: (v) => `${v.toFixed(1)}%` },
  "Buy rate": { key: "buy_rate", label: "$ per buyer per 4 weeks", fmt: (v) => `$${v.toFixed(2)}` },
  "Trips per buyer": { key: "trips_per_buyer", label: "purchase trips per buyer per 4 weeks", fmt: (v) => v.toFixed(2) },
};

export default function PanelPage() {
  const { data, loading, error } = useApi<{ trend: Row[]; switching: Sw[] }>("/api/panel");
  const [metric, setMetric] = useState("Household penetration");
  const co = useCompany();
  const [chosen, setFrom] = useState<string | null>(null);
  const from = chosen ?? co?.our_brands[0] ?? "";
  const m = METRICS[metric];
  const brands = useMemo(() => [...new Set((data?.trend ?? []).map((r) => r.brand))], [data]);
  const charted = chartBrands(brands, co);
  const wide = useMemo(() => {
    const map = new Map<string, Record<string, number | string>>();
    for (const r of data?.trend ?? []) {
      const row = map.get(r.period) ?? { period: r.period, period_end: r.period_end };
      row[r.brand] = r[m.key] as number;
      map.set(r.period, row);
    }
    return [...map.values()];
  }, [data, m.key]);
  const sw = (data?.switching ?? []).filter((s) => s.from_brand === from);
  return (
    <>
      <PageHead title="Shoppers and switching" lede="Household panel, Total Canada: who buys, how much, how often, and where lost buyers went.">
        <Select label="Measure" value={metric} options={Object.keys(METRICS)} onChange={setMetric} />
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g3">
        {co?.missing.includes("panel") ? <div className="span2"><Status loading={false} error={`${NEEDS_DATA}The household panel file hasn't been loaded`} /></div> : <Card title={`${metric} by 4-week period`} className="span2" note={`${m.label}. Sales $ = households × penetration × buy rate, so a sales drop splits into fewer buyers or less per buyer.`}>
          <Legend items={charted.map((b) => ({ name: b, colour: colourFor(b, co) }))} />
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <LineChart data={wide} margin={{ top: 8, right: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="period_end" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} width={54} tickFormatter={(v) => m.fmt(v)} domain={["auto", "auto"]} />
                <Tooltip formatter={(v: number) => m.fmt(v)} />
                {charted.map((b) => <Line key={b} dataKey={b} stroke={colourFor(b, co)} dot={false} isAnimationActive={false} strokeWidth={isLead(b, co) ? 2.4 : 1.3} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>}
        {co?.missing.includes("switching") ? <div><Status loading={false} error={`${NEEDS_DATA}The brand-switching file hasn't been loaded`} /></div> : <Card title="Brand switching" note={sw[0]?.comparison ? `${sw[0].comparison}. Share of the brand's lost volume that went to each destination.` : undefined}>
          <Select label="Lost volume from" value={from} options={brands.length ? brands : [from]} onChange={setFrom} />
          <div className="table-wrap"><table style={{ marginTop: 10 }} data-testid="switch-table">
            <thead><tr><th>Went to</th><th className="n">Share</th><th style={{ width: "40%" }}></th></tr></thead>
            <tbody>{sw.map((s) => (
              <tr key={s.to_brand}><td>{s.to_brand}</td><td className="n">{s.share_pct.toFixed(0)}%</td>
                <td><div style={{ height: 10, width: `${s.share_pct * 2}%`, background: s.to_brand === "Left category" ? C.comp2 : colourFor(s.to_brand, co), borderRadius: 2 }} /></td></tr>))}</tbody>
          </table></div>
        </Card>}
      </div>
    </>
  );
}
