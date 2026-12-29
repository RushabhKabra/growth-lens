"use client";
import { useState } from "react";
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, EmptyNote, Kpi, Legend, PageHead, Select, Status, TagSelect } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { useCompany } from "@/lib/company";
import { AXIS, C, money, num, pct, tone } from "@/lib/format";

type Item = { upc: string; description: string; brand: string; segment: string; is_ours: boolean; dollars_l52: number; yoy_pct: number | null;
  acv: number; per_point: number; per_point_rank: number; items: number; seg_share: number; at_risk: boolean; verdict: string;
  we_keep_pct: number; cut_cost_us: number | null; category_loss: number; gain_if_cut: number | null };
type Review = { banner: string; banners: string[]; lines: string[]; items: Item[]; method: string; switching_known: boolean;
  summary: { our_items: number; at_risk: number; defend: number; sales_at_risk: number; cost_if_all_cut: number; openings: number; gain_from_openings: number } };

const VERDICT: Record<string, string> = { defend: "Defend", watch: "Watch: growing", grow: "Grow distribution", keep: "Keep" };

export default function AssortmentPage() {
  const co = useCompany();
  const [chosen, setBanner] = useState<string | null>(null);
  const banner = chosen ?? co?.start.banner ?? "";
  const [attr, setAttr] = useState("All");
  const { data, loading, error } = useApi<Review>(banner ? `/api/assortment?${qs({ banner, attr })}` : null);
  const s = data?.summary;
  const ours = data?.items.filter((i) => i.is_ours) ?? [];
  const openings = data?.items.filter((i) => !i.is_ours && i.at_risk).sort((a, b) => (b.gain_if_cut ?? 0) - (a.gain_if_cut ?? 0)) ?? [];
  const bars = data?.items.map((i) => ({ name: i.description, per_point: i.per_point, ours: i.is_ours, risk: i.at_risk })) ?? [];
  const firstAtRisk = bars.find((b) => b.risk)?.name;
  return (
    <>
      <PageHead title="Assortment review" lede="Retailers trim the shelf from the items that earn least per point of distribution. Which of ours are exposed, what a cut would cost us, and which competitor items are weak enough to argue against.">
        <Select label="Retailer" value={banner} options={data?.banners ?? [banner]} onChange={setBanner} />
        <TagSelect value={attr} onChange={setAttr} />
      </PageHead>
      <EmptyNote />
      <Status loading={loading} error={error} />
      {s && (
        <div className="grid g4">
          <Kpi testId="asst-risk" label="Our items at risk of a cut" value={`${s.at_risk} of ${s.our_items}`} delta={`${s.defend} falling, bottom quarter at ${banner}`} />
          <Kpi label="Their sales, latest 52 weeks" value={money(s.sales_at_risk)} delta="our items at risk" />
          <Kpi label="Cost to us if all were cut" value={money(s.cost_if_all_cut)} delta={data?.switching_known ? "a year, after what our other items keep" : "a year at most: no brand-switching file is loaded"} />
          <Kpi testId="asst-openings" label="Weak competitor items" value={num(s.openings)} delta={data?.switching_known ? `about ${money(s.gain_from_openings)} a year to us if cut` : "gain to us not known without a brand-switching file"} />
        </div>
      )}
      {data && (
        <div className="grid g2" style={{ marginTop: 16 }}>
          <Card title="What to say at the category review" className="span2">
            <ul data-testid="asst-lines">{data.lines.map((l) => <li key={l} style={{ marginBottom: 8 }}>{l}</li>)}</ul>
          </Card>
          <Card title={`Sales per point of distribution, every item at ${banner}`} note="Dollars a week per %ACV point, latest 52 weeks. From the dashed line down: the bottom quarter, at risk of a cut (solid bars).">
            <Legend items={[{ name: "Ours", colour: C.ours }, { name: "Competitors", colour: C.comp2 }]} />
            <div style={{ height: 26 * bars.length + 40 }}>
              <ResponsiveContainer>
                <BarChart data={bars} layout="vertical" margin={{ top: 4, right: 16, left: 8 }}>
                  <XAxis type="number" tick={AXIS} tickFormatter={(v) => money(v)} />
                  <YAxis type="category" dataKey="name" tick={{ ...AXIS, fontSize: 11 }} width={230} interval={0} />
                  <ReferenceLine y={firstAtRisk} stroke={C.muted} strokeDasharray="4 3" ifOverflow="extendDomain" />
                  <Tooltip formatter={(v: number) => `${money(v)} a week per point`} />
                  <Bar dataKey="per_point" name="Sales per point" isAnimationActive={false}>
                    {bars.map((b) => <Cell key={b.name} fill={b.ours ? C.ours : C.comp2} fillOpacity={b.risk ? 1 : 0.55} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <div>
            <Card title="Our items" note="Defend = bottom quarter and not growing. Cost of a cut = its sales less what moves to our other items.">
              <div className="table-wrap">
                <table data-testid="asst-ours">
                  <thead><tr><th>Item</th><th className="n">Rank</th><th className="n">%ACV</th><th className="n">YoY</th><th>Call</th><th className="n">Cost of a cut</th></tr></thead>
                  <tbody>{ours.map((i) => (
                    <tr key={i.upc}>
                      <td>{i.description}</td>
                      <td className="n">{i.per_point_rank} of {i.items}</td>
                      <td className="n">{i.acv.toFixed(0)}</td>
                      <td className={`n ${tone(i.yoy_pct)}`}>{pct(i.yoy_pct)}</td>
                      <td>{i.verdict === "keep" ? "Keep" : <span className={`chip ${i.verdict === "grow" ? "ok" : ""}`}>{VERDICT[i.verdict]}</span>}</td>
                      <td className="n">{money(i.cut_cost_us)}{i.we_keep_pct > 0 && <div className="muted" style={{ fontSize: 12, whiteSpace: "normal" }}>we keep {pct(i.we_keep_pct, 0, false)}</div>}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            </Card>
            <div style={{ marginTop: 16 }}>
              <Card title="Competitor items worth arguing against" note="Bottom-quarter competitor items. Gain = what we would pick up a year if the retailer cut it.">
                {openings.length ? (
                  <div className="table-wrap"><table data-testid="asst-openings-table">
                    <thead><tr><th>Item</th><th className="n">Rank</th><th className="n">Sales L52</th><th className="n">Gain to us</th></tr></thead>
                    <tbody>{openings.map((i) => (
                      <tr key={i.upc}><td>{i.description}</td><td className="n">{i.per_point_rank} of {i.items}</td>
                        <td className="n">{money(i.dollars_l52)}</td><td className="n pos">{money(i.gain_if_cut)}</td></tr>))}</tbody>
                  </table></div>
                ) : <p className="muted">No competitor item in the bottom quarter here.</p>}
              </Card>
            </div>
          </div>
          <Card title="How this is worked out" className="span2"><p className="muted">{data.method}</p><SqlPeek name="assortment" /></Card>
        </div>
      )}
    </>
  );
}
