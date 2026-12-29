"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Status } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { chartBrands, colourFor, isLead, useCompany } from "@/lib/company";
import { AXIS, C, money, pts, tone } from "@/lib/format";

type Trend = { period_4wk: number; period_end: string; brand: string; share: number };
type Change = { brand: string; manufacturer: string; is_ours: boolean; d_l52: number; share_l52: number; share_p52: number; share_chg_pts: number };
type Sw = { from_brand: string; to_brand: string; share_pct: number; comparison: string };
type Data = { trend: Trend[]; change: Change[]; our_change_pts: number; switching: Sw[]; gainers: { brand: string; gain_pts: number }[]; lfl_excluded_market_weeks: number; method: string };

export default function SharePage() {
  const co = useCompany();
  const lead = co?.our_brands[0];
  const f = useApi<{ segments: string[]; regions: string[]; attributes: string[] }>("/api/filters");
  const [attr, setAttr] = useState("All");
  const [segment, setSegment] = useState("All");
  const [region, setRegion] = useState("All");
  const { data, loading, error } = useApi<Data>(`/api/share?${qs({ segment, region, attr })}`);
  const brands = useMemo(() => [...new Set((data?.trend ?? []).map((t) => t.brand))], [data]);
  const charted = chartBrands(brands, co);
  const wide = useMemo(() => {
    const m = new Map<number, Record<string, number | string>>();
    for (const t of data?.trend ?? []) {
      const row = m.get(t.period_4wk) ?? { period_end: t.period_end };
      row[t.brand] = t.share * 100;
      m.set(t.period_4wk, row);
    }
    return [...m.values()];
  }, [data]);
  return (
    <>
      <PageHead title="Market share" lede="Dollar share by brand, gainers and losers, and where our lost volume went. Latest 52 weeks vs prior 52, like-for-like.">
        <Select label="Segment" value={segment} options={["All", ...(f.data?.segments ?? [])]} onChange={setSegment} />
        <Select label="Region" value={region} options={["All", ...(f.data?.regions ?? [])]} onChange={setRegion} />
        <Select label="Product tag" value={attr} options={["All", ...(f.data?.attributes ?? [])]} onChange={setAttr} />
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g3">
        <Card title="Dollar share by 4-week period, %" className="span2">
          <Legend items={charted.map((b) => ({ name: b, colour: colourFor(b, co) }))} />
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <LineChart data={wide} margin={{ top: 8, right: 8, left: 0 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="period_end" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} unit="%" width={48} />
                <Tooltip formatter={(v: number) => `${v.toFixed(1)}%`} />
                {charted.map((b) => (
                  <Line key={b} dataKey={b} stroke={colourFor(b, co)} dot={false} isAnimationActive={false}
                        strokeWidth={isLead(b, co) ? 2.4 : 1.4} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Who took our share?" note={data?.method}>
          {data && (
            <>
              <p>Our brands moved <strong className={tone(data.our_change_pts, 0.05)}>{pts(data.our_change_pts)}</strong> of dollar share.
                {data.gainers.length ? <> Gaining: {data.gainers.map((g) => `${g.brand} ${pts(g.gain_pts)}`).join(", ")}.</> : null}</p>
              <p className="small" style={{ marginTop: 8 }}>{co?.missing.includes("switching") ? "Where our lost volume went needs a brand-switching file, which hasn't been loaded."
                : `Where ${lead}'s lost volume went (household panel):`}</p>
              <div className="table-wrap"><table data-testid="who-took">
                <tbody>{data.switching.filter((w) => w.from_brand === lead).map((w) => (
                  <tr key={w.to_brand}><td>{w.to_brand}</td><td className="n">{w.share_pct.toFixed(0)}%</td></tr>))}</tbody>
              </table></div>
              {data.lfl_excluded_market_weeks > 0 && <p className="small muted" style={{ marginTop: 8 }}>{data.lfl_excluded_market_weeks} market-weeks left out because their prior-year week is missing.</p>}
            </>
          )}
        </Card>
        <Card title="Gainers and losers" className="span2">
          <div className="table-wrap"><table data-testid="share-table">
            <thead><tr><th>Brand</th><th>Manufacturer</th><th className="n">Sales $ L52</th><th className="n">Share L52</th><th className="n">Share P52</th><th className="n">Change</th></tr></thead>
            <tbody>
              {(data?.change ?? []).map((r) => (
                <tr key={r.brand}>
                  <td><strong style={{ color: r.is_ours ? C.ours : undefined }}>{r.brand}</strong></td><td>{r.manufacturer}</td>
                  <td className="n">{money(r.d_l52)}</td><td className="n">{(r.share_l52 * 100).toFixed(1)}%</td>
                  <td className="n">{(r.share_p52 * 100).toFixed(1)}%</td><td className={`n ${tone(r.share_chg_pts, 0.05)}`}>{pts(r.share_chg_pts)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <SqlPeek name="share_change" />
        </Card>
      </div>
    </>
  );
}
