"use client";
import { useState } from "react";
import { AssumptionsPanel, useAssumptions, type Money } from "@/components/Assumptions";
import { Card, EmptyNote, Kpi, PageHead, Select, Status } from "@/components/ui";
import { NEEDS_DATA, useApi } from "@/lib/api";
import { useCompany } from "@/lib/company";
import { money, num, pct, tone } from "@/lib/format";

type Slot = { brand: string; segment: string; market: string; week_ending: string; weeks: number; holiday: string | null;
  depth: number; f_retailer: number; f_us: number; fair_funded_pct: number; net_incremental: number;
  our_margin: number; retailer_gain: number; joint_value: number };
type Plan = { year: number; slots: Slot[]; defaults: Money;
  summary: { slots: number; items_markets: number; our_margin: number; retailer_gain: number; joint_value: number;
    this_year: { events: number; our_net: number; retailer_gain: number; joint_value: number; events_destroying_value: number } };
  levers: { segment: string; break_even_fee: number; best_depth: number; best_weeks: number }[];
  rules: { depths: number[]; lengths: number[]; max_weeks_per_year: number; min_gap_weeks: number }; assumptions: Money;
  note?: string | null; promo_priors?: { week_share: number[]; source: string } };

export default function PlannerPage() {
  const next = useCompany()?.next_year;
  const [chosen, setYear] = useState<string | null>(null);
  const year = chosen ?? (next ? String(next) : "");
  const asm = useAssumptions();
  const { data, loading, error } = useApi<Plan>(!year ? null : `/api/plan?year=${year}${asm.query ? `&${asm.query}` : ""}`);
  const s = data?.summary;
  return (
    <>
      <PageHead title="Promotion planner"
                lede="Every week, item and market of the year, at discounts of 15% to 35% and events of 1 to 3 weeks, scored on what they create for us and the retailer together. Only events where both sides come out ahead make the plan." />
      <EmptyNote />
      <div className="toolbar"><Select label="Plan year" value={year} options={next ? [0, 1, 2, 3].map((n) => String(next + n)) : [year]} onChange={setYear} /></div>
      {!error?.startsWith(NEEDS_DATA) && <Card title="Assumptions"><AssumptionsPanel defaults={data?.defaults} values={asm.values} setValues={asm.setValues} /></Card>}
      <Status loading={loading} error={error} />
      {loading && <p className="small muted">The first plan after a rebuild takes about 15 seconds.</p>}
      {s && (
        <div className="grid g4" style={{ margin: "16px 0" }}>
          <Kpi testId="plan-this-year" label="This year's promotions, both sides together" value={money(s.this_year.joint_value)}
               deltaValue={s.this_year.joint_value}
               delta={`${num(s.this_year.events_destroying_value)} of ${num(s.this_year.events)} lost value: us ${money(s.this_year.our_net)}, the retailer ${money(s.this_year.retailer_gain)}`} />
          <Kpi testId="plan-events" label={`The plan for ${year}`} value={`${num(s.slots)} events`}
               delta={`${num(s.items_markets)} item-markets; everything else runs at regular price`} />
          <Kpi label="Our margin from the plan" value={money(s.our_margin)} deltaValue={s.our_margin} delta="after our share of the discount and the fee" />
          <Kpi label="The retailer's gain from the plan" value={money(s.retailer_gain)} deltaValue={s.retailer_gain} delta="at the funding share that splits the gain evenly" />
        </div>
      )}
      {data && (
        <div className="grid g2">
          <Card title={`Recommended events, ${year}`} className="span2"
                note={`Funding: the share of the discount we pay; the retailer pays the rest. Any share in the range leaves both sides ahead; the plan proposes the middle. At most ${data.rules.max_weeks_per_year} promo weeks per item and market, ${data.rules.min_gap_weeks}+ weeks apart. Assumes no competitor promotions and normal weather.${data.promo_priors ? ` Weeks 2 and 3 of an event keep ${pct(data.promo_priors.week_share[1], 0, false)} and ${pct(data.promo_priors.week_share[2], 0, false)} of week 1's lift (${data.promo_priors.source}).` : ""}`}>
            {data.slots.length === 0 ? <p data-testid="plan-empty">{data.note ?? "No event creates value for both sides under these assumptions. The table below shows what each product line would need."}</p> : (
              <div className="table-wrap">
                <table data-testid="plan-table">
                  <thead><tr><th>Starts (week ending)</th><th className="n">Weeks</th><th>Item</th><th>Market</th><th className="n">Discount</th><th className="n">We fund</th><th className="n">Extra units, net</th><th className="n">Our margin</th><th className="n">Retailer gain</th></tr></thead>
                  <tbody>{data.slots.map((r) => (
                    <tr key={r.brand + r.segment + r.market + r.week_ending}>
                      <td>{r.week_ending}{r.holiday && <div className="small muted">{r.holiday}</div>}</td><td className="n">{r.weeks}</td>
                      <td>{r.brand} {r.segment}</td><td>{r.market}</td><td className="n">{pct(r.depth, 0, false)}</td>
                      <td className="n">{pct(r.fair_funded_pct, 0, false)}<div className="small muted">{pct(r.f_retailer, 0, false)}–{pct(r.f_us, 0, false)}</div></td>
                      <td className="n">{num(r.net_incremental)}</td><td className={`n ${tone(r.our_margin)}`}>{money(r.our_margin)}</td>
                      <td className={`n ${tone(r.retailer_gain)}`}>{money(r.retailer_gain)}</td>
                    </tr>))}</tbody>
                </table>
              </div>)}
          </Card>
          <Card title="What would make each product line worth promoting?" className="span2"
                note={`Break-even fee: the most a retailer could charge per event per market for the product line's best event to still create value (today's assumption: ${money(data.assumptions.promo_fixed_fee)}). Below zero means no fee works: switching from our own items and the post-promo dip cost more than the extra sales earn.`}>
            <div className="table-wrap"><table data-testid="plan-levers">
              <thead><tr><th>Product line</th><th className="n">Break-even fee per event</th><th className="n">Best discount</th><th className="n">Best length</th></tr></thead>
              <tbody>{data.levers.map((l) => (
                <tr key={l.segment}><td>{l.segment}</td><td className={`n ${tone(l.break_even_fee - data.assumptions.promo_fixed_fee)}`}>{money(l.break_even_fee)}</td>
                  <td className="n">{pct(l.best_depth, 0, false)}</td><td className="n">{l.best_weeks} wk</td></tr>))}</tbody>
            </table></div>
          </Card>
        </div>
      )}
    </>
  );
}
