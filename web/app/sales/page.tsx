"use client";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Status } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, money, num, pct, tone } from "@/lib/format";

type Row = { name: string; dollars_l52: number; dollars_p52: number; units_l52: number; yoy_pct: number; change: number; contribution_pct: number };
type Trend = { week_ending: string; dollars: number; dollars_ya: number | null; units: number; units_ya: number | null };

const DIMS: Record<string, string> = { Brand: "brand", Retailer: "banner", Region: "region", Segment: "segment", Product: "product", Tag: "attribute" };

export default function SalesPage() {
  const [dim, setDim] = useState("Retailer");
  const [scope, setScope] = useState("Our brands");
  const [attr, setAttr] = useState("All");
  const f = useApi<{ attributes: string[] }>("/api/filters");
  const s = scope === "Our brands" ? "ours" : "all";
  const { data, loading, error } = useApi<{ by: Row[]; trend: Trend[]; overlap_note: string | null }>(`/api/sales?${qs({ dim: DIMS[dim], scope: s, attr })}`);
  const tagged = attr === "All" ? "" : `, tagged ${attr}`;
  const rows = data?.by ?? [];
  return (
    <>
      <PageHead title="Sales" lede="Dollars, units, year-over-year change and each line's contribution to the total change. Latest 52 weeks vs prior 52.">
        <Select label="Break down by" value={dim} options={Object.keys(DIMS)} onChange={setDim} />
        <Select label="Scope" value={scope} options={["Our brands", "Whole category"]} onChange={setScope} />
        <Select label="Product tag" value={attr} options={["All", ...(f.data?.attributes ?? [])]} onChange={setAttr} />
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g2">
        <Card title={`Weekly sales, ${scope.toLowerCase()}${tagged}`} note="Year ago = same week 52 weeks earlier.">
          <Legend items={[{ name: "Latest 52 weeks", colour: C.ours }, { name: "Year ago", colour: C.comp2 }]} />
          <div style={{ height: 280 }}>
            <ResponsiveContainer>
              <LineChart data={data?.trend ?? []} margin={{ top: 8, right: 8, left: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={62} />
                <Tooltip formatter={(v: number) => money(v)} />
                <Line dataKey="dollars_ya" name="Year ago" stroke={C.comp2} dot={false} isAnimationActive={false} />
                <Line dataKey="dollars" name="Latest 52 weeks" stroke={C.ours} dot={false} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title={`Contribution to total change, by ${dim.toLowerCase()}`}
              note="Contribution = this line's $ change / total prior-year $. The bars add up to the total YoY %.">
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <BarChart data={rows.slice(0, 12)} layout="vertical" margin={{ left: 10, right: 20 }}>
                <XAxis type="number" tick={AXIS} tickFormatter={(v) => pct(v, 1)} />
                <YAxis type="category" dataKey="name" tick={AXIS} width={dim === "Product" ? 220 : 120} />
                <ReferenceLine x={0} stroke={C.muted} />
                <Tooltip formatter={(v: number) => pct(v, 2)} />
                <Bar dataKey="contribution_pct" name="Contribution" isAnimationActive={false}>
                  {rows.slice(0, 12).map((r) => <Cell key={r.name} fill={r.contribution_pct < 0 ? C.neg : C.pos} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Detail" className="span2" note={data?.overlap_note ?? undefined}>
          <div className="table-wrap">
            <table data-testid="sales-table">
              <thead><tr><th>{dim}</th><th className="n">Sales $ L52</th><th className="n">Sales $ P52</th><th className="n">YoY</th><th className="n">$ change</th><th className="n">Contribution</th><th className="n">Units L52</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.name}>
                    <td>{r.name}</td><td className="n">{money(r.dollars_l52)}</td><td className="n">{money(r.dollars_p52)}</td>
                    <td className={`n ${tone(r.yoy_pct)}`}>{pct(r.yoy_pct)}</td><td className={`n ${tone(r.change)}`}>{money(r.change)}</td>
                    <td className={`n ${tone(r.contribution_pct)}`}>{pct(r.contribution_pct, 2)}</td><td className="n">{num(r.units_l52)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <SqlPeek name="sales_by" />
        </Card>
      </div>
    </>
  );
}
