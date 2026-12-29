"use client";
import { Card, PageHead, Status } from "@/components/ui";
import { useApi } from "@/lib/api";
import { C, money } from "@/lib/format";

type Row = { description: string; market: string; acv: number; target_acv: number; acv_gap: number; velocity: number; median_velocity: number; price_index: number | null; upside_annual: number; year1_net_margin: number; margin_upside_annual: number; why: string };

export default function OpportunitiesPage() {
  const { data, loading, error } = useApi<{ rows: Row[]; method: string }>("/api/opportunities");
  const rows = data?.rows ?? [];
  const total = rows.reduce((a, r) => a + r.upside_annual, 0);
  const totalNet = rows.reduce((a, r) => a + r.year1_net_margin, 0);
  const max = Math.max(1, ...rows.map((r) => r.year1_net_margin));
  return (
    <>
      <PageHead title="Distribution gaps" lede="Our item × retailer-region distribution gaps, ranked by what closing them would earn us in year 1 after the retailer's margin and a listing fee. Inputs: %ACV gap, velocity and price gap, latest 13 weeks." />
      <Status loading={loading} error={error} />
      <Card title={`Top ${rows.length} opportunities: ${money(total)} a year in retail sales, about ${money(totalNet)} of year-1 net margin to us`} note={<>{data?.method} Use it to rank gaps, not as a forecast.</>}>
        <div className="table-wrap">
          <table data-testid="opp-table">
            <thead><tr><th>#</th><th>Item</th><th>Market</th><th className="n">%ACV</th><th className="n">Target</th><th className="n">Velocity $/pt/wk</th><th className="n">Price index</th><th className="n">Retail sales upside / yr</th><th className="n">Year-1 net margin</th><th>Why</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.description + r.market}>
                  <td>{i + 1}</td><td>{r.description}</td><td>{r.market}</td>
                  <td className="n">{r.acv.toFixed(0)}</td><td className="n">{r.target_acv.toFixed(0)}</td>
                  <td className="n">{r.velocity.toFixed(1)}</td>
                  <td className="n" style={{ color: (r.price_index ?? 0) > 110 ? C.neg : undefined }}>{r.price_index?.toFixed(0) ?? "–"}</td>
                  <td className="n">{money(r.upside_annual)}</td>
                  <td className={`n ${r.year1_net_margin < 0 ? "neg" : ""}`}><strong>{money(r.year1_net_margin)}</strong>
                    <div style={{ height: 6, marginTop: 4, marginLeft: "auto", width: `${(100 * Math.max(0, r.year1_net_margin)) / max}%`, background: C.ours, borderRadius: 2 }} /></td>
                  <td className="small" style={{ minWidth: 220 }}>{r.why}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
