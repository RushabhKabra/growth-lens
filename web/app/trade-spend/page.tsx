"use client";
import { AssumptionsPanel, useAssumptions, type Money } from "@/components/Assumptions";
import { useState } from "react";
import { Card, Kpi, PageHead, Status, TagSelect } from "@/components/ui";
import { NEEDS_DATA, useApi } from "@/lib/api";
import { money, num, pct, tone } from "@/lib/format";

type Row = { events: number; paying_back: number; spend: number; incremental_margin: number; net: number; saving_at_breakeven: number; retailer_gain: number; win_win: number; segment?: string; market?: string };
type Data = {
  summary: { scope: string; events: number; events_paying_back: number; total_spend: number; total_incremental_margin: number; net_after_spend: number; saving_at_breakeven: number; median_breakeven_funded_pct: number; funded_pct: number; retailer_gain: number; win_win_events: number; own_units_lost: number; median_net_lift_pct: number; net_after_spend_low?: number; net_after_spend_high?: number; events_could_pay_back?: number };
  pnl: { by_segment: Row[]; by_market: Row[] }; assumptions: Money; defaults: Money;
};

function PnlTable({ rows, by }: { rows: Row[]; by: "segment" | "market" }) {
  return (
    <div className="table-wrap">
      <table data-testid={`pnl-${by}`}>
        <thead><tr><th>{by === "segment" ? "Segment" : "Market"}</th><th className="n">Events</th><th className="n">Paid back</th><th className="n">Spend</th><th className="n">Extra margin</th><th className="n">Net</th><th className="n">Saving at break-even</th><th className="n">Retailer gain</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r[by]}><td>{r[by]}</td><td className="n">{num(r.events)}</td><td className="n">{num(r.paying_back)}</td>
            <td className="n">{money(r.spend)}</td><td className="n">{money(r.incremental_margin)}</td>
            <td className={`n ${tone(r.net)}`}><strong>{money(r.net)}</strong></td><td className="n">{money(r.saving_at_breakeven)}</td>
            <td className={`n ${tone(r.retailer_gain)}`}>{money(r.retailer_gain)}</td></tr>))}</tbody>
      </table>
    </div>
  );
}

export default function TradeSpendPage() {
  const a = useAssumptions();
  const [attr, setAttr] = useState("All");
  const query = [a.query, attr !== "All" ? `attr=${encodeURIComponent(attr)}` : ""].filter(Boolean).join("&");
  const { data, loading, error } = useApi<Data>(`/api/trade-spend${query ? `?${query}` : ""}`);
  const s = data?.summary;
  return (
    <>
      <PageHead title="Trade spend"
                lede="Every promotion for our items in every market, latest 52 weeks, priced under the assumptions below. Change them to see how the answer moves.">
        <TagSelect value={attr} onChange={setAttr} />
      </PageHead>
      {!error?.startsWith(NEEDS_DATA) && <Card title="Assumptions"><AssumptionsPanel defaults={data?.defaults} values={a.values} setValues={a.setValues} /></Card>}
      <Status loading={loading} error={error} />
      {data && !s?.events && <p className="muted" data-testid="ts-empty">None of our promoted items carry the tag {attr}.</p>}
      {!!s?.events && (
        <div className="grid g5" style={{ margin: "16px 0" }}>
          <Kpi testId="ts-spend" label="Trade spend (our share of discounts + fees)" value={money(s.total_spend)} delta={`${num(s.events)} events, ${num(s.events_paying_back)} paid back`} />
          <Kpi label="Extra margin it bought" value={money(s.total_incremental_margin)} delta="incremental units × our unit margin, less the dip" />
          <Kpi testId="ts-net" label="Net" value={money(s.net_after_spend)} deltaValue={s.net_after_spend} delta={`${s.net_after_spend < 0 ? "spend exceeded the margin it bought" : "margin exceeded spend"}${s.net_after_spend_low != null && s.net_after_spend_high != null ? `; range ${money(s.net_after_spend_low)} to ${money(s.net_after_spend_high)}, ${num(s.events_could_pay_back ?? 0)} events could pay back at the top of their lift range` : ""}`} />
          <Kpi testId="ts-retailer" label="The retailer's side" value={money(s.retailer_gain)} deltaValue={s.retailer_gain}
               delta={`${num(s.win_win_events)} of ${num(s.events)} events had a funding share where both gain; ${num(s.own_units_lost)} units came from our other items`} />
          <Kpi label="Saving if each event were funded at break-even" value={money(s.saving_at_breakeven)}
               delta={`median break-even funding ${pct(s.median_breakeven_funded_pct, 0, false)} vs ${pct(s.funded_pct, 0, false)} assumed`} />
        </div>
      )}
      <div className="grid g2">
        <Card title="By segment" note="Sorted with the biggest losses first.">{!!s?.events && <PnlTable rows={data!.pnl.by_segment} by="segment" />}</Card>
        <Card title="By market" note="Saving at break-even funding: what our share of the discount would cost less if each event were funded at the share where it breaks even. It is the number to take into a funding negotiation, not a forecast.">{!!s?.events && <PnlTable rows={data!.pnl.by_market} by="market" />}</Card>
      </div>
    </>
  );
}
