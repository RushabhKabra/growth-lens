"use client";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Kpi, PageHead, Select, Status, TagSelect } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { qs, useApi } from "@/lib/api";
import { AXIS, C, money, num } from "@/lib/format";

type Outage = { banner: string; region: string; store: string; upc: string; description: string; segment: string;
  first_week: string; last_week: string; weeks: number; kind: string; lost_units: number; lost_dollars: number; still_out: boolean };
type Item = { banner: string; region: string; upc: string; description: string; outages: number; stores: number; weeks_out: number; lost_dollars: number };
type Repeat = { banner: string; region: string; store: string; description: string; outages: number; weeks_out: number; lost_dollars: number; last_week: string };
type Data = {
  latest_week: string; coverage: { retailers: string[]; not_covered: string[]; stores: number };
  summary: { out_now: number; outages_13: number; lost_13: number; outages_52: number; lost_52: number; chronic: number };
  out_now: Outage[]; events: Outage[]; by_item: Item[]; chronic: Repeat[];
  weekly: { week_ending: string; lost_dollars: number; store_items: number }[]; method: string;
};

const KIND: Record<string, string> = { empty: "Empty shelf", low: "Near-empty", mixed: "Empty, then low" };
const when = (a: string, b: string) => (a === b ? a : `${a} to ${b}`);

export default function AvailabilityPage() {
  const [banner, setBanner] = useState("All");
  const [attr, setAttr] = useState("All");
  const { data, loading, error } = useApi<Data>(`/api/availability?${qs({ banner, attr })}`);
  const s = data?.summary;
  const cov = data?.coverage;
  return (
    <>
      <PageHead title="Availability"
                lede="Possible out-of-stocks from store POS: an item that stopped selling in a store that kept selling everything else. Each one with the sales it likely cost.">
        <Select label="Retailer" value={banner} options={["All", ...(cov?.retailers ?? [])]} onChange={setBanner} />
        <TagSelect value={attr} onChange={setAttr} />
      </PageHead>
      <Status loading={loading} error={error} />
      {cov && <p className="small muted" data-testid="oos-coverage">
        Store POS covers {cov.retailers.join(" and ")} ({cov.stores} stores). {cov.not_covered.join(" and ")} don&apos;t send store data, so
        their shelves can&apos;t be checked here; falling %ACV on Distribution gaps is the nearest signal. Data to week ending {data?.latest_week}.
      </p>}
      {s && (
        <div className="grid g4">
          <Kpi testId="oos-now" label="Out now" value={num(s.out_now)} delta={s.out_now ? "store-items in the latest week" : "nothing out in the latest week"} />
          <Kpi label="Lost sales, latest 13 weeks" value={money(s.lost_13)} delta={`${s.outages_13} outage${s.outages_13 === 1 ? "" : "s"}`} />
          <Kpi testId="oos-lost-52" label="Lost sales, latest 52 weeks" value={money(s.lost_52)} delta={`${s.outages_52} outages`} />
          <Kpi label="Repeat problems" value={num(s.chronic)} delta="store-items out 3+ times this year" />
        </div>
      )}
      <div className="grid g2" style={{ marginTop: 16 }}>
        <Card title="Out in the latest week" note="Call the store or the rep first: these are losing sales now.">
          {data && !data.out_now.length && <p className="muted">Nothing is out in the latest week.</p>}
          {!!data?.out_now.length && (
            <div className="table-wrap"><table data-testid="oos-out-now">
              <thead><tr><th>Store</th><th>Item</th><th className="n">Weeks out</th><th className="n">Lost so far</th></tr></thead>
              <tbody>{data.out_now.map((o) => (
                <tr key={o.store + o.upc}><td>{o.banner} <a href={`/stores?store=${o.store}`}>{o.store}</a><div className="small muted">{o.region}</div></td>
                  <td>{o.description}<div className="small muted">{KIND[o.kind]}, since {o.first_week}</div></td>
                  <td className="n">{o.weeks}</td><td className="n">{money(o.lost_dollars)}</td></tr>))}</tbody>
            </table></div>
          )}
        </Card>
        <Card title="Sales lost each week, latest 52 weeks" note="Expected minus actual sales in flagged store-item weeks.">
          <div style={{ height: 220 }}>
            <ResponsiveContainer>
              <BarChart data={data?.weekly ?? []} margin={{ top: 8, right: 8, left: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} tickFormatter={(v) => money(v)} width={56} />
                <Tooltip formatter={(v: number) => money(v)} />
                <Bar dataKey="lost_dollars" name="Lost sales" fill={C.neg} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Repeat problems" note="The same item out in the same store 3 or more times in 52 weeks usually means an ordering or shelf-space problem, not bad luck.">
          {data && !data.chronic.length && <p className="muted">No store-item has been out 3 or more times this year.</p>}
          {!!data?.chronic.length && (
            <div className="table-wrap"><table data-testid="oos-chronic">
              <thead><tr><th>Store</th><th>Item</th><th className="n">Outages</th><th className="n">Weeks out</th><th className="n">Lost</th></tr></thead>
              <tbody>{data.chronic.map((r) => (
                <tr key={r.store + r.description}><td>{r.banner} <a href={`/stores?store=${r.store}`}>{r.store}</a><div className="small muted">{r.region}</div></td><td>{r.description}</td>
                  <td className="n">{r.outages}</td><td className="n">{r.weeks_out}</td><td className="n">{money(r.lost_dollars)}</td></tr>))}</tbody>
            </table></div>
          )}
        </Card>
        <Card title="By item and market, latest 52 weeks">
          <div className="table-wrap">
            <table data-testid="oos-by-item">
              <thead><tr><th>Item</th><th>Market</th><th className="n">Outages</th><th className="n">Stores</th><th className="n">Lost</th></tr></thead>
              <tbody>{data?.by_item.map((r) => (
                <tr key={r.banner + r.region + r.upc}><td>{r.description}</td><td>{r.banner} {r.region}</td>
                  <td className="n">{r.outages}</td><td className="n">{r.stores}</td><td className="n">{money(r.lost_dollars)}</td></tr>))}</tbody>
            </table>
          </div>
        </Card>
        <Card title="Every outage, latest 52 weeks" className="span2" note={data?.method}>
          <div className="table-wrap">
            <table data-testid="oos-events">
              <thead><tr><th>Weeks</th><th>Store</th><th>Item</th><th>What we saw</th><th className="n">Units lost</th><th className="n">Sales lost</th></tr></thead>
              <tbody>{data?.events.map((o) => (
                <tr key={o.store + o.upc + o.first_week}><td>{when(o.first_week, o.last_week)}{o.still_out && <> <span className="chip">still out</span></>}</td>
                  <td>{o.banner} <a href={`/stores?store=${o.store}`}>{o.store}</a><div className="small muted">{o.region}</div></td><td>{o.description}</td><td>{KIND[o.kind]}</td>
                  <td className="n">{num(o.lost_units)}</td><td className="n">{money(o.lost_dollars)}</td></tr>))}</tbody>
            </table>
          </div>
          <SqlPeek name="oos_store_weeks" />
        </Card>
      </div>
    </>
  );
}
