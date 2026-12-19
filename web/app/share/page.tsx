"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Status } from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, colourFor, money, pts, tone } from "@/lib/format";

type Trend = { period_4wk: number; period_end: string; brand: string; share: number };
type Change = { brand: string; manufacturer: string; is_ours: boolean; d_l52: number; share_l52: number; share_p52: number; share_chg_pts: number };
type Data = { trend: Trend[]; change: Change[]; our_change_pts: number; who_took_our_share: { brand: string; gain_pts: number; attributed_pts: number }[]; method: string };

export default function SharePage() {
  const f = useApi<{ segments: string[]; regions: string[] }>("/api/filters");
  const [segment, setSegment] = useState("All");
  const [region, setRegion] = useState("All");
  const { data, loading, error } = useApi<Data>(`/api/share?${qs({ segment, region })}`);
  const brands = useMemo(() => [...new Set((data?.trend ?? []).map((t) => t.brand))], [data]);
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
      <PageHead title="Market share" lede="Dollar share by brand, gainers and losers, and where our lost share went. Latest 52 weeks vs prior 52.">
        <Select label="Segment" value={segment} options={["All", ...(f.data?.segments ?? [])]} onChange={setSegment} />
        <Select label="Region" value={region} options={["All", ...(f.data?.regions ?? [])]} onChange={setRegion} />
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g3">
        <Card title="Dollar share by 4-week period, %" className="span2">
          <Legend items={brands.map((b) => ({ name: b, colour: colourFor(b) }))} />
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <LineChart data={wide} margin={{ top: 8, right: 8, left: 0 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="period_end" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} unit="%" width={48} />
                <Tooltip formatter={(v: number) => `${v.toFixed(1)}%`} />
                {brands.map((b) => (
                  <Line key={b} dataKey={b} stroke={colourFor(b)} dot={false} isAnimationActive={false}
                        strokeWidth={b === "Maple Hearth" || b === "Pantry Select" ? 2.4 : 1.4} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Who took our share?" note={data?.method}>
          {data && (
            <>
              <p>Our brands moved <strong className={tone(data.our_change_pts)}>{pts(data.our_change_pts)}</strong>.</p>
              {data.who_took_our_share.length ? (
                <ul className="list-clean" data-testid="who-took">
                  {data.who_took_our_share.map((w) => (
                    <li key={w.brand}><strong>{w.brand}</strong> gained {pts(w.gain_pts)}; about {pts(w.attributed_pts)} of it is ours.</li>
                  ))}
                </ul>
              ) : <p className="muted">No share lost in this cut.</p>}
              <p className="small muted" style={{ marginTop: 8 }}>The Consumer panel page has the household switching matrix.</p>
            </>
          )}
        </Card>
        <Card title="Gainers and losers" className="span2">
          <table data-testid="share-table">
            <thead><tr><th>Brand</th><th>Manufacturer</th><th className="n">Sales $ L52</th><th className="n">Share L52</th><th className="n">Share P52</th><th className="n">Change</th></tr></thead>
            <tbody>
              {(data?.change ?? []).map((r) => (
                <tr key={r.brand}>
                  <td><strong style={{ color: r.is_ours ? C.ours : undefined }}>{r.brand}</strong></td><td>{r.manufacturer}</td>
                  <td className="n">{money(r.d_l52)}</td><td className="n">{(r.share_l52 * 100).toFixed(1)}%</td>
                  <td className="n">{(r.share_p52 * 100).toFixed(1)}%</td><td className={`n ${tone(r.share_chg_pts)}`}>{pts(r.share_chg_pts)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </>
  );
}
