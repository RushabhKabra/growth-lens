"use client";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import Link from "next/link";
import { Card, Kpi, Legend, PageHead, Select, Status } from "@/components/ui";
import { postJSON, qs, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";
import { AXIS, C, num, pct } from "@/lib/format";

type Gap = { name: string; per: number; others: number; gap: number };
type Sale = { brand: string; share: number; depth: number | null };
type View = {
  datasets: { id: string; name: string }[]; dataset: { id: string; name: string; currency: string; first: string; last: string } | null;
  ours: string[]; against: string; rivals: string[]; brands: string[];
  compare: { label: string; against: string; weeks: number; from: string; to: string } | null;
  total: Gap | null; by_brand: Gap[]; by_shop: (Gap & { store: string })[]; by_kind: (Gap & { kind: string })[];
  sale: { brands: Sale[]; cells: (Sale & { store: string })[]; shops: string[]; trend: { period: string; ours: number | null; others: number | null }[] } | null;
  shops: { brand: string; product: string; grams: number | null; prices: Record<string, number>; spread: number }[];
  counted: { items: number; fair: number; no_size: number; no_kind: number }; change: { name: string; change: number | null }[];
};

const ALL = "All other brands";
const gapText = (x: number) => (Math.abs(x) < 0.005 ? "Same" : `${pct(Math.abs(x), 0, false)} ${x < 0 ? "lower" : "higher"}`);
/** Lower isn't good or bad here, so the shading is blue and orange, not green and red. */
const shade = (x: number) => `rgba(${x < 0 ? "47,93,138" : "194,112,46"},${Math.min(0.32, Math.abs(x) * 0.8).toFixed(2)})`;

export default function BrandPricesPage() {
  const canEdit = useCanEdit();
  const [id, setId] = useState("");
  const [weeks, setWeeks] = useState("13");
  const [against, setAgainst] = useState("");
  const [nonce, setNonce] = useState(0);
  const [choosing, setChoosing] = useState(false);
  const { data: v, loading, error } = useApi<View>(`/api/datasets/brand-prices?${qs({ ...(id ? { id } : {}), weeks, ...(against ? { against } : {}), n: String(nonce) })}`);
  const ready = v?.dataset && v.ours.length > 0;

  return (
    <>
      <PageHead title="Brand prices" lede="What shoppers pay for our brands against other brands, in the same shops. Prices are compared per 100 g, among the same kind of product.">
        {v?.dataset && v.datasets.length > 1 && <Select label="Dataset" value={v.dataset.id} options={v.datasets.map((d) => d.id)} labels={Object.fromEntries(v.datasets.map((d) => [d.id, d.name]))} onChange={(x) => { setId(x); setAgainst(""); }} />}
        {ready && <Select label="Period" value={weeks} options={["13", "52"]} labels={{ 13: "Latest 13 weeks", 52: "Latest 52 weeks" }} onChange={setWeeks} />}
        {ready && <Select label="Compare with" value={against} options={["", ...v.rivals]} labels={{ "": ALL }} onChange={setAgainst} />}
      </PageHead>
      <Status loading={loading && !v} error={error} />
      {v && !v.dataset && <Card title="No price file yet"><p data-testid="no-prices">This page needs a price file with products, brands, shops and pack sizes. Load one on <Link href="/datasets">Your datasets</Link>.</p></Card>}
      {v?.dataset && (
        <div className="stack" aria-busy={loading}>
          {(choosing || !v.ours.length)
            ? (canEdit ? <Brands key={v.dataset.id} id={v.dataset.id} all={v.brands} ours={v.ours} onCancel={v.ours.length ? () => setChoosing(false) : undefined}
                onDone={() => { setChoosing(false); setAgainst(""); setNonce((n) => n + 1); }} />
              : canEdit === false && <Card title="Our brands"><p>An analyst or admin has to choose which brands are ours first.</p></Card>)
            : <div className="toolbar" style={{ alignItems: "center" }} data-testid="our-brands"><span>Our brands: <strong>{v.ours.join(", ")}</strong></span>
                {canEdit && <button className="secondary" onClick={() => setChoosing(true)}>Change</button>}</div>}
          {ready && <Results v={v} />}
        </div>
      )}
    </>
  );
}

function Brands({ id, all, ours, onDone, onCancel }: { id: string; all: string[]; ours: string[]; onDone: () => void; onCancel?: () => void }) {
  const [picked, setPicked] = useState<string[]>(ours);
  const [find, setFind] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const shown = [...picked, ...all.filter((b) => !picked.includes(b) && b.toLowerCase().includes(find.toLowerCase())).slice(0, 24)];
  const save = async () => {
    setBusy(true); setErr(null);
    try { await postJSON("/api/datasets/brands", { id, brands: picked }); onDone(); } catch (e) { setErr(String((e as Error).message)); setBusy(false); }
  };
  return (
    <Card title="Which brands are ours?" note="The brands seen most often come first. Search to find others.">
      <label className="field">Search<input type="search" value={find} onChange={(e) => setFind(e.target.value)} data-testid="brand-search" /></label>
      <div className="toolbar" style={{ margin: "12px 0", gap: "8px 18px" }}>
        {shown.map((b) => <label key={b} style={{ display: "inline-flex", gap: 6, alignItems: "center", minHeight: 28 }}>
          <input type="checkbox" checked={picked.includes(b)} onChange={(e) => setPicked(e.target.checked ? [...picked, b] : picked.filter((x) => x !== b))} />{b}</label>)}
      </div>
      <div className="toolbar">
        <button onClick={save} disabled={busy || !picked.length} data-testid="brands-save">{busy ? "Saving…" : "Save our brands"}</button>
        {onCancel && <button className="secondary" onClick={onCancel} disabled={busy}>Cancel</button>}
      </div>
      {err && <p className="error" role="alert">{err}</p>}
    </Card>
  );
}

function GapTable<T extends Gap>({ rows, col, cols, testId }: { rows: T[]; col: (r: T) => string; cols: string[]; testId: string }) {
  const names = [...new Set(rows.map((r) => r.name))];
  return (
    <div className="table-wrap"><table data-testid={testId}>
      <thead><tr><th>Brand</th>{cols.map((c) => <th key={c} className="n">{c}</th>)}</tr></thead>
      <tbody>{names.map((n) => <tr key={n}><td>{n}</td>{cols.map((c) => {
        const r = rows.find((x) => x.name === n && col(x) === c);
        return <td key={c} className="n" style={r ? { background: shade(r.gap) } : undefined}>{r ? gapText(r.gap) : "–"}</td>;
      })}</tr>)}</tbody>
    </table></div>
  );
}

function Results({ v }: { v: View }) {
  const money = (x: number) => `${v.dataset!.currency}${x.toFixed(2)}`;
  const them = v.against || "other brands";
  const quiet = v.ours.filter((b) => !v.by_brand.some((r) => r.name === b));
  const shops = [...new Set(v.by_shop.map((r) => r.store))].sort();
  const kinds = [...new Set(v.by_kind.map((r) => r.kind))].sort();
  const priced = [...new Set(v.shops.flatMap((r) => Object.keys(r.prices)))].sort();
  const sales = [...(v.sale?.brands ?? [])].sort((a, b) => b.share - a.share);
  const left = v.counted.items - v.counted.fair;
  const [all, setAll] = useState(false);
  return (
    <>
      <div className="kpis" data-testid="brand-kpis">
        {v.by_brand.map((r) => <Kpi key={r.name} label={`${r.name}, per 100 g`} value={money(r.per)} delta={`${gapText(r.gap)}${Math.abs(r.gap) < 0.005 ? " as" : " than"} ${them} (${money(r.others)})`} />)}
      </div>
      <p className="muted small">
        {v.compare && <>{v.compare.from} to {v.compare.to}. </>}
        These are middle prices, with sale prices included, each compared with the same kind of product in the same shop.
        {quiet.length > 0 && <> {quiet.join(" and ")} had no products to compare in this period.</>}
        {left > 0 && <> {num(left)} of our {num(v.counted.items)} listings are left out because the pack size or the kind of product isn&apos;t clear, or the price looks wrong.</>}
      </p>
      <div className="grid g2">
        {shops.length > 0 ? <Card title={`By shop, against ${them}`} className="span2" note={v.against ? "A dash means one of the two isn't sold there, or not the same kind of product." : "A dash means the brand isn't sold there, or fewer than three products from other brands are."}>
          <GapTable rows={v.by_shop} col={(r) => r.store} cols={shops} testId="gap-shops" /></Card>
          : <Card title={`By shop, against ${them}`} className="span2"><p>No shop sells both our brands and {them} in the same kind of product in this period.</p></Card>}
        {kinds.length > 0 && <Card title={`By kind of product, against ${them}`} className="span2"><GapTable rows={v.by_kind} col={(r) => r.kind} cols={kinds} testId="gap-kinds" /></Card>}

        {v.sale && sales.length > 0 && <Card title="How often each brand is on sale" note={`Share of prices that were sale prices, and the average discount. Only shops that show their sales: ${v.sale.shops.join(", ")}.`}>
          <div className="table-wrap"><table data-testid="sale-brands">
            <thead><tr><th>Brand</th><th className="n">On sale</th><th className="n">Average discount</th></tr></thead>
            <tbody>{sales.map((r) => { const mine = v.ours.includes(r.brand); return (
              <tr key={r.brand}><td>{mine ? <strong>{r.brand}</strong> : r.brand}<div className="bar-track" aria-hidden="true"><div className="bar-fill" style={{ width: `${(r.share / (sales[0].share || 1)) * 100}%`, background: mine ? C.ours : C.comp2 }} /></div></td>
                <td className="n">{pct(r.share, 0, false)}</td><td className="n">{pct(r.depth, 0, false)}</td></tr>); })}</tbody>
          </table></div></Card>}
        <Card title="Price change on a year ago" note={v.compare ? `The same products in the same shops, ${v.compare.label} against ${v.compare.against}. New and dropped products don't count.` : undefined}>
          {v.change.some((c) => c.change !== null) ? <div style={{ height: Math.max(220, v.change.length * 26) }} data-testid="price-change"><ResponsiveContainer>
            <BarChart data={v.change.filter((c) => c.change !== null).sort((a, b) => b.change! - a.change!)} layout="vertical" margin={{ left: 8, right: 24 }}>
              <CartesianGrid stroke={C.line} horizontal={false} /><XAxis type="number" tick={AXIS} tickFormatter={(x) => pct(x, 0)} />
              <YAxis type="category" dataKey="name" tick={AXIS} width={150} interval={0} /><Tooltip formatter={(x: number) => pct(x)} />
              <Bar dataKey="change" name="Price change" isAnimationActive={false}>{v.change.filter((c) => c.change !== null).sort((a, b) => b.change! - a.change!).map((c) => <Cell key={c.name} fill={v.ours.includes(c.name) ? C.ours : C.comp2} />)}</Bar>
            </BarChart></ResponsiveContainer></div> : <p>There isn&apos;t enough history to compare with.</p>}
        </Card>

        {v.sale && v.sale.trend.length > 1 && <Card title="Share of prices on sale, by week" className="span2" note="A sudden, lasting jump can also mean that a shop changed how it shows its sales.">
          <Legend items={[{ name: "Our brands", colour: C.ours }, { name: v.against || ALL, colour: C.comp1 }]} />
          <div style={{ height: 240 }} data-testid="sale-trend"><ResponsiveContainer>
            <LineChart data={v.sale.trend} margin={{ top: 8, right: 8, left: 8 }}>
              <CartesianGrid stroke={C.line} vertical={false} /><XAxis dataKey="period" tick={AXIS} minTickGap={40} /><YAxis tick={AXIS} width={48} tickFormatter={(x) => pct(x, 0, false)} />
              <Tooltip formatter={(x: number) => pct(x, 0, false)} />
              <Line dataKey="others" name={v.against || ALL} stroke={C.comp1} strokeWidth={2} dot={false} isAnimationActive={false} />
              <Line dataKey="ours" name="Our brands" stroke={C.ours} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart></ResponsiveContainer></div></Card>}

        {v.shops.length > 0 && <Card title="The same product in different shops" className="span2" note="Average price in the period, sales included, in shops that had it for at least half of the weeks. The lowest is in bold. Widest difference first.">
          <div className="table-wrap"><table data-testid="same-product">
            <thead><tr><th>Product</th>{priced.map((s) => <th key={s} className="n">{s}</th>)}<th className="n">Highest over lowest</th></tr></thead>
            <tbody>{(all ? v.shops : v.shops.slice(0, 12)).map((r) => { const low = Math.min(...Object.values(r.prices)); return (
              <tr key={`${r.brand}${r.product}${r.grams}`}><td>{r.product}<div className="muted small">{r.brand}{r.grams ? `, ${num(r.grams)} g` : ""}</div></td>
                {priced.map((s) => { const p = r.prices[s]; return <td key={s} className="n">{p === undefined ? "–" : p < low + 0.005 ? <strong>{money(p)}</strong> : money(p)}</td>; })}
                <td className="n">{pct(r.spread, 0)}</td></tr>); })}</tbody>
          </table></div>
          {!all && v.shops.length > 12 && <button className="secondary" style={{ marginTop: 10 }} onClick={() => setAll(true)}>Show all {v.shops.length}</button>}
        </Card>}
      </div>
    </>
  );
}
