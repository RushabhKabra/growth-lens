"use client";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Kpi, Legend, PageHead, Select, Status } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, money, num, pct, tone } from "@/lib/format";

type Store = { banner: string; region: string; store: string; acv_weight: number; dollars_l52: number | null; weeks_l52: number | null;
  items_l13: number | null; yoy_pct: number | null; size_index: number | null; rank_in_region: number | null; stores_with_data: number;
  oos_outages: number; oos_lost: number; status: "ok" | "feed_gap" | "no_data" };
type Score = { summary: { stores: number; with_data: number; no_data: number; feed_gaps: number; dollars_l52: number; median_yoy: number | null; low_index: number };
  stores: Store[]; markets: { banner: string; region: string }[]; method: string };
type Item = { upc: string; description: string; dollars_l52: number; dollars_p52: number | null; carried: boolean; region_carry_pct: number | null;
  est_annual_if_listed: number | null; listing_gap: boolean };
type Outage = { first_week: string; last_week: string; weeks: number; description: string; kind: string; lost_dollars: number; still_out: boolean };
type Detail = { store: Store; banner: string; region: string; why: string[]; peers: { store: string; size_index: number; me: boolean }[];
  trend: { week_ending: string; dollars: number | null; dollars_ya: number | null }[]; items: Item[]; outages: Outage[]; listing_gap_sales: number };

const STATUS: Record<string, string> = { ok: "", feed_gap: "feed gap", no_data: "no data" };
const idx = (v: number | null) => (v === null ? "–" : v.toFixed(0));

export default function StoresPage() {
  const [banner, setBanner] = useState("All");
  const [region, setRegion] = useState("All");
  const [store, setStore] = useState<string | null>(null);
  useEffect(() => { const s = new URLSearchParams(window.location.search).get("store"); if (s) setStore(s); }, []);
  const { data, loading, error } = useApi<Score>(`/api/stores?${qs({ banner, region })}`);
  const d = useApi<Detail>(store ? `/api/stores/${encodeURIComponent(store)}` : null);
  const banners = [...new Set((data?.markets ?? []).map((m) => m.banner))];
  const regions = [...new Set((data?.markets ?? []).filter((m) => banner === "All" || m.banner === banner).map((m) => m.region))];
  const s = data?.summary;
  const pick = (id: string) => { setStore(id); history.replaceState(null, "", `?store=${id}`); setTimeout(() => document.getElementById("store-detail")?.scrollIntoView({ behavior: "smooth" }), 50); };
  return (
    <>
      <PageHead title="Stores" lede="Every store of the retailers that send store POS: our sales, how each does for its size, what it carries and what it ran out of. Pick a store for the reasons.">
        <Select label="Retailer" value={banner} options={["All", ...banners]} onChange={(v) => { setBanner(v); setRegion("All"); }} />
        <Select label="Region" value={region} options={["All", ...regions]} onChange={setRegion} />
      </PageHead>
      <Status loading={loading} error={error} />
      {s && (
        <div className="grid g4">
          <Kpi label="Stores" value={num(s.stores)} delta={`${s.with_data} with data, ${s.no_data} with no sales of ours`} />
          <Kpi label="Our sales, latest 52 weeks" value={money(s.dollars_l52)} delta="stores with data" />
          <Kpi label="Typical store against a year ago" value={pct(s.median_yoy)} deltaValue={s.median_yoy} delta="median, like-for-like weeks" />
          <Kpi testId="stores-low" label="Selling below their size" value={num(s.low_index)} delta="size index under 90" />
        </div>
      )}
      <div className="grid g3" style={{ marginTop: 16 }}>
        <Card title="Store scorecard" className="span3" note={data?.method}>
          <div className="table-wrap">
            <table data-testid="store-table">
              <thead><tr><th>Store</th><th>Market</th><th className="n">Sales L52</th><th className="n">YoY</th><th className="n">Size index</th>
                <th className="n">Rank</th><th className="n">Items</th><th className="n">Out-of-stocks</th><th></th></tr></thead>
              <tbody>
                {data?.stores.map((r) => (
                  <tr key={r.store} className={store === r.store ? "selected" : ""}>
                    <td>{r.store}{r.status !== "ok" && <> <span className="chip">{STATUS[r.status]}</span></>}</td>
                    <td>{r.banner} {r.region}</td>
                    <td className="n">{r.dollars_l52 === null ? "–" : money(r.dollars_l52)}</td>
                    <td className={`n ${tone(r.yoy_pct)}`}>{r.yoy_pct === null ? "–" : pct(r.yoy_pct)}</td>
                    <td className={`n ${r.size_index !== null && r.size_index < 90 ? "neg" : ""}`}>{idx(r.size_index)}</td>
                    <td className="n">{r.rank_in_region === null ? "–" : `${r.rank_in_region} of ${r.stores_with_data}`}</td>
                    <td className="n">{r.items_l13 === null ? "–" : `${r.items_l13} of 10`}</td>
                    <td className="n">{r.oos_outages ? `${r.oos_outages} · ${money(r.oos_lost)}` : "–"}</td>
                    <td><button className="secondary" onClick={() => pick(r.store)} aria-label={`Open store ${r.store}`}>Open</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <SqlPeek name="store_scorecard" />
        </Card>
      </div>
      {store && (
        <section id="store-detail" data-testid="store-detail" style={{ marginTop: 24 }}>
          <h2 style={{ marginBottom: 4 }}>Store {store}{d.data && <span className="muted" style={{ fontWeight: 400 }}> · {d.data.banner} {d.data.region}</span>}</h2>
          <Status loading={d.loading} error={d.error} />
          {d.data && (() => {
            const x = d.data, me = x.store;
            return (
              <>
                <div className="grid g4" style={{ marginTop: 12 }}>
                  <Kpi label="Our sales, latest 52 weeks" value={me.dollars_l52 === null ? "No data" : money(me.dollars_l52)} />
                  <Kpi label="Against a year ago" value={me.yoy_pct === null ? "–" : pct(me.yoy_pct)} deltaValue={me.yoy_pct} delta="like-for-like weeks" />
                  <Kpi testId="store-index" label="Size index" value={idx(me.size_index)}
                       delta={me.rank_in_region ? `${me.rank_in_region} of ${me.stores_with_data} in ${x.region}` : "no sales of ours"} />
                  <Kpi label="Listing gaps" value={money(x.listing_gap_sales)} delta="a year, items most stores here sell" />
                </div>
                <div className="grid g2" style={{ marginTop: 16 }}>
                  <Card title="Why this store does as it does">
                    {x.why.length ? <ul data-testid="store-why">{x.why.map((w) => <li key={w} style={{ marginBottom: 8 }}>{w}</li>)}</ul>
                      : <p className="muted" data-testid="store-why">Carries what its peers carry, no out-of-stocks this year: it sells about what its size predicts.</p>}
                  </Card>
                  <Card title={`Size index, ${x.banner} ${x.region} stores`} note="100 = sells what its size predicts. This store is highlighted.">
                    <div style={{ height: 220 }}>
                      <ResponsiveContainer>
                        <BarChart data={x.peers} margin={{ top: 8, right: 8, left: 0 }}>
                          <XAxis dataKey="store" tick={false} />
                          <YAxis tick={AXIS} width={40} domain={[0, "auto"]} />
                          <ReferenceLine y={100} stroke={C.muted} strokeDasharray="4 3" />
                          <Tooltip formatter={(v: number) => v.toFixed(0)} />
                          <Bar dataKey="size_index" name="Size index" isAnimationActive={false}>
                            {x.peers.map((p) => <Cell key={p.store} fill={p.me ? C.ours : C.comp2} />)}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </Card>
                  <Card title="Weekly sales of our items" note="Gaps are weeks the store sent no data, not zero sales." className="span2">
                    <Legend items={[{ name: "Latest 52 weeks", colour: C.ours }, { name: "Year ago", colour: C.comp2 }]} />
                    <div style={{ height: 240 }}>
                      <ResponsiveContainer>
                        <LineChart data={x.trend} margin={{ top: 8, right: 8, left: 8 }}>
                          <CartesianGrid stroke={C.line} vertical={false} />
                          <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                          <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={56} />
                          <Tooltip formatter={(v: number) => money(v)} />
                          <Line dataKey="dollars_ya" name="Year ago" stroke={C.comp2} dot={false} isAnimationActive={false} />
                          <Line dataKey="dollars" name="Latest 52 weeks" stroke={C.ours} dot={false} strokeWidth={2} isAnimationActive={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </Card>
                  <Card title="Our items here" className="span2" note="Carried = sold in the latest 13 weeks. Listing gap = not carried here but sold in at least half the region's stores; value = what a store this size sells of it.">
                    <div className="table-wrap">
                      <table data-testid="store-items">
                        <thead><tr><th>Item</th><th>Here</th><th className="n">Sales L52</th><th className="n">YoY</th><th className="n">Stores in region carrying</th><th className="n">Worth a year if listed</th></tr></thead>
                        <tbody>{x.items.map((i) => (
                          <tr key={i.upc}>
                            <td>{i.description}</td>
                            <td>{i.carried ? "Carried" : i.listing_gap ? <span className="chip">listing gap</span> : "Not carried"}</td>
                            <td className="n">{money(i.dollars_l52)}</td>
                            <td className="n">{i.dollars_p52 ? pct(i.dollars_l52 / i.dollars_p52 - 1) : "–"}</td>
                            <td className="n">{i.region_carry_pct === null ? "–" : pct(i.region_carry_pct, 0, false)}</td>
                            <td className="n">{i.listing_gap && i.est_annual_if_listed ? money(i.est_annual_if_listed) : "–"}</td>
                          </tr>))}</tbody>
                      </table>
                    </div>
                  </Card>
                  {!!x.outages.length && (
                    <Card title="Possible out-of-stocks here, all weeks" className="span2">
                      <div className="table-wrap"><table data-testid="store-outages">
                        <thead><tr><th>Weeks</th><th>Item</th><th className="n">Weeks out</th><th className="n">Sales lost</th></tr></thead>
                        <tbody>{x.outages.map((o) => (
                          <tr key={o.first_week + o.description}><td>{o.first_week === o.last_week ? o.first_week : `${o.first_week} to ${o.last_week}`}
                            {o.still_out && <> <span className="chip">still out</span></>}</td>
                            <td>{o.description}</td><td className="n">{o.weeks}</td><td className="n">{money(o.lost_dollars)}</td></tr>))}</tbody>
                      </table></div>
                    </Card>
                  )}
                </div>
              </>
            );
          })()}
        </section>
      )}
    </>
  );
}
