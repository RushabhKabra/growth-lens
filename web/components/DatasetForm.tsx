"use client";
import { useState } from "react";
import { Card } from "@/components/ui";
import { postJSON } from "@/lib/api";
import { num } from "@/lib/format";

type Options = { comma: boolean; currency: string; order: string; start: string; wide_measure: string };
export type Look = {
  upload_id: string; filename: string; rows: number; columns: string[]; shown: string[]; sample: string[][]; ask_order: boolean;
  mapping: Record<string, { column: string; confidence: number }>; options: Options;
  wide: { kind: string; columns: number; from: string; to: string } | null;
  before: { mapping: Record<string, string>; options: Options; name: string } | null;
};

const ALWAYS = ["date", "product", "product_name", "brand", "category", "store", "region", "units", "sales", "price"];

/** Step two of adding a file: what each column seems to be, with the doubtful ones marked, before anything is loaded. */
export default function DatasetForm({ look, fields, sure, onDone, onCancel }: {
  look: Look; fields: Record<string, string>; sure: number; onDone: (id: string) => void; onCancel: () => void;
}) {
  const guess = Object.fromEntries(Object.entries(look.mapping).map(([f, m]) => [f, m.column]));
  const [map, setMap] = useState<Record<string, string>>(look.before?.mapping ?? guess);
  const [opt, setOpt] = useState<Options>(look.before?.options ?? look.options);
  const [name, setName] = useState(look.filename.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const listed = Object.keys(fields).filter((f) => !(look.wide && f === "date") && (more || map[f] || ALWAYS.includes(f)));
  const unsure = (f: string) => !look.before && map[f] === look.mapping[f]?.column && (look.mapping[f]?.confidence ?? 1) < sure;
  const counted = look.wide && look.wide.kind !== "dates";
  const measured = !!look.wide || ["units", "sales", "price"].some((f) => map[f]);

  const load = async () => {
    setBusy(true); setErr(null);
    try {
      const mapping = Object.fromEntries(Object.entries(map).filter(([, c]) => c));
      const made = await postJSON<{ id: string }>("/api/datasets/add", { upload_id: look.upload_id, filename: look.filename, name, mapping, ...opt });
      onDone(made.id);
    } catch (e) { setErr(String((e as Error).message)); setBusy(false); }
  };

  return (
    <Card title={`Check the columns: ${look.filename}`} className="span3">
      <p>
        {num(look.rows)} rows{look.wide && <>, with {num(look.wide.columns)} columns of {look.wide.kind === "dates" ? "dates" : `${look.wide.kind}s`} ({look.wide.from} to {look.wide.to})</>}.{" "}
        {look.before ? <>This file has the same columns as <strong>{look.before.name}</strong>, so it is read the same way.</> : "This is what each column seems to be. Correct anything that is wrong, then load it."}
      </p>
      <div className="toolbar" style={{ margin: "12px 0" }}>
        <label className="field">Name for this dataset
          <input type="text" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} data-testid="dataset-name" /></label>
        {look.wide && <label className="field">The numbers under those columns are
          <select value={opt.wide_measure} onChange={(e) => setOpt({ ...opt, wide_measure: e.target.value })}>
            <option value="units">Units sold</option><option value="sales">Sales value</option><option value="price">Prices</option>
          </select></label>}
        {counted && <label className="field">Date of {look.wide!.from}
          <input type="date" value={opt.start} onChange={(e) => setOpt({ ...opt, start: e.target.value })} data-testid="dataset-start" /></label>}
        {look.ask_order && <label className="field">Dates like 03/04 mean
          <select value={opt.order} onChange={(e) => setOpt({ ...opt, order: e.target.value })} data-testid="dataset-order">
            <option value="month">March 4 (month first)</option><option value="day">3 April (day first)</option>
          </select></label>}
        <label className="field">Currency
          <select value={opt.currency} onChange={(e) => setOpt({ ...opt, currency: e.target.value })}>
            <option value="">None</option>{["$", "£", "€", "₹", "¥"].map((c) => <option key={c}>{c}</option>)}
          </select></label>
      </div>
      <div className="table-wrap"><table data-testid="dataset-columns">
        <thead><tr><th>What it is</th><th>Column in your file</th><th></th></tr></thead>
        <tbody>{listed.map((f) => (
          <tr key={f}><td>{fields[f]}</td>
            <td><select aria-label={`Column for ${fields[f]}`} value={map[f] ?? ""} onChange={(e) => setMap({ ...map, [f]: e.target.value })}>
              <option value="">Not in this file</option>{look.columns.map((c) => <option key={c}>{c}</option>)}
            </select></td>
            <td className="small">{unsure(f) && <span className="sev medium" style={{ textTransform: "none" }}>Please check</span>}</td></tr>))}</tbody>
      </table></div>
      {!more && <button type="button" className="secondary" style={{ marginTop: 10 }} onClick={() => setMore(true)}>Show promotion and other columns</button>}
      <h2 style={{ marginTop: 16 }}>First rows</h2>
      <div className="table-wrap"><table>
        <thead><tr>{look.shown.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{look.sample.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody>
      </table></div>
      <div className="toolbar" style={{ marginTop: 14 }}>
        <button onClick={load} disabled={busy || !measured || !name.trim() || (!!counted && !opt.start)} data-testid="dataset-load">{busy ? "Loading…" : "Load and analyse"}</button>
        <button type="button" className="secondary" onClick={onCancel} disabled={busy}>Cancel</button>
        {!measured && <span className="error">Choose the column with units sold, sales value or the price.</span>}
        {counted && !opt.start && <span className="error">Give the date of {look.wide!.from}, because the file doesn&apos;t say.</span>}
      </div>
      {err && <p className="error" role="alert">{err}</p>}
    </Card>
  );
}
