"use client";
import { useEffect, useState } from "react";
import { Card, PageHead, Status } from "@/components/ui";
import PublishAnyway from "@/components/PublishAnyway";
import { Held, postJSON, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";
import { useCompany } from "@/lib/company";
import { num } from "@/lib/format";

type Proposal = { source_type: string; mapping: Record<string, { column: string; confidence: number }>; missing_required: string[]; unmapped_columns: string[] };
type Preview = { upload_id: string; filename: string; rows: number; columns: string[]; sample: Record<string, string>[]; proposal: Proposal; saved_mapping_found: boolean };
type Check = { rows: number; usable: number; problems: { rows: number; text: string; examples: string[] }[]; hold: string[]; approvable: boolean };
type Sources = {
  setup: { company: string; products: number; problem: string | null; product_list: string } | null;
  uploads: boolean;
  loads: { file: string; source_type: string; rows: number; reused_saved_mapping: boolean }[];
  mappings: { source_type: string; signature: string; columns: string[]; saved_at: string; mapping: Proposal["mapping"] }[];
  schemas: Record<string, string[]>; required: Record<string, string[]>;
};

export default function HubPage() {
  const co = useCompany(true);
  const canEdit = useCanEdit();
  const [nonce, setNonce] = useState(0);
  const src = useApi<Sources>(`/api/hub/sources?n=${nonce}`);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [type, setType] = useState("");
  const [map, setMap] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const upload = async (file: File) => {
    setErr(null); setMsg(null); setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/hub/preview", { method: "POST", body: fd });
      if (!r.ok) throw new Error((await r.json()).detail);
      const p: Preview = await r.json();
      setPreview(p);
      setType(p.proposal.source_type);
      setMap(Object.fromEntries(Object.entries(p.proposal.mapping).map(([f, m]) => [f, m.column])));
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };

  // Say what loading would use and leave out, and again whenever a column choice changes.
  const [check, setCheck] = useState<Check | null>(null);
  const [approved, setApproved] = useState(false);
  const [checkErr, setCheckErr] = useState<string | null>(null);
  const ready = !!preview && !!type && (src.data?.required[type] ?? ["?"]).every((f) => map[f]);
  useEffect(() => {
    setCheck(null); setCheckErr(null); setApproved(false); setHeld(null);
    if (!ready || !preview) return;
    let live = true;
    const mapping = Object.fromEntries(Object.entries(map).filter(([, c]) => c));
    postJSON<Check>("/api/hub/check", { upload_id: preview.upload_id, filename: preview.filename, source_type: type, mapping })
      .then((r) => { if (live) setCheck(r); }, (e) => { if (live) setCheckErr(String((e as Error).message)); });
    return () => { live = false; };
  }, [ready, preview, type, map]);

  const [held, setHeld] = useState<string | null>(null);
  const commit = async (note = "") => {
    if (!preview) return;
    setBusy(true); setErr(null);
    try {
      const mapping = Object.fromEntries(Object.entries(map).filter(([, c]) => c));
      const r = await postJSON<{ saved_to: string; pipeline: { issues: number } }>("/api/hub/commit", { upload_id: preview.upload_id, filename: preview.filename, source_type: type, mapping, approve_gap: approved, approve_note: note });
      setHeld(null);
      setMsg(`Loaded into ${r.saved_to}. Mapping saved for next time. Pipeline re-ran: ${r.pipeline.issues} issues in the log.`);
      setPreview(null); setNonce((n) => n + 1);
    } catch (e) { if (e instanceof Held) setHeld(e.message); else setErr(String((e as Error).message)); } finally { setBusy(false); }
  };

  const fields = src.data?.schemas[type] ?? [];
  const required = new Set(src.data?.required[type] ?? []);
  const missing = [...required].filter((f) => !map[f]);

  return (
    <>
      <PageHead title="Sources and mapping" lede="Upload a CSV or Excel file. Growth Lens guesses the source type, maps its columns to one model (product, geography, retailer, week, measures), and remembers the mapping for the next file with the same layout." />
      <Status loading={src.loading} error={src.error} />
      {src.data?.setup && (
        <Card title={`Getting ${src.data.setup.company} started`}>
          <ol data-testid="hub-setup" style={{ margin: 0, paddingLeft: 20 }}>
            <li>{src.data.setup.problem ? <span className="error">{src.data.setup.problem}</span>
              : src.data.setup.products ? <>The product list has {num(src.data.setup.products)} products.</>
              : <>Fill in the product list: one row per product, yours and the competitors&apos;. It is at <span className="mono">{src.data.setup.product_list}</span>.</>}</li>
            <li>Load the market data here first. Every page is built on it.</li>
            <li>Then load whatever else you have: store sales, shipments, household panel, brand switching. Pages that need a missing file say so.</li>
          </ol>
        </Card>
      )}
      <div className="grid g2" style={{ marginTop: src.data?.setup ? 16 : 0 }}>
        {src.data?.uploads === false ? (
          <Card title="Add a file"><p data-testid="uploads-off">Loading files is switched off in the online demo. Run Growth Lens on your own computer to load yours.</p></Card>
        ) : canEdit === false ? (
          <Card title="Add a file"><p>Only an analyst or admin can load files.</p></Card>
        ) : <Card title="Add a file" note={co?.demo && <>Try <span className="mono">data/samples/lakeshore_on_resend_2025-12-27.csv</span>: the POS week that was missing, resent in a different layout.</>}>
          <label className="field">Choose a .csv or .xlsx file
            <input type="file" accept=".csv,.xlsx" data-testid="hub-file" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} disabled={busy} />
          </label>
          {busy && <p className="muted">Working…</p>}
          {err && <p className="error" role="alert">{err}</p>}
          {msg && <p className="pos" role="status" data-testid="hub-msg">{msg}</p>}
        </Card>}
        <Card title="Loaded in the current model">
          <div className="table-wrap"><table>
            <thead><tr><th>File</th><th>Type</th><th className="n">Rows</th><th>Mapping</th></tr></thead>
            <tbody>{(src.data?.loads ?? []).map((l) => (
              <tr key={l.file}><td className="small">{l.file}</td><td>{l.source_type}</td><td className="n">{num(l.rows)}</td>
                <td className="small">{l.reused_saved_mapping ? "saved mapping" : "auto-mapped"}</td></tr>))}</tbody>
          </table></div>
        </Card>
        {preview && (
          <Card title={`Map columns: ${preview.filename}`} className="span2"
                note={preview.saved_mapping_found ? "A saved mapping matched this layout." : "New layout: auto-mapped by name similarity. Check each field, then load."}>
            <p>{num(preview.rows)} rows. Detected as <strong data-testid="hub-type">{preview.proposal.source_type}</strong>.</p>
            <div className="toolbar" style={{ marginBottom: 10 }}>
              <label className="field">Source type
                <select value={type} onChange={(e) => { setType(e.target.value); setMap({}); }}>
                  {Object.keys(src.data?.schemas ?? {}).map((t) => <option key={t}>{t}</option>)}
                </select>
              </label>
            </div>
            <div className="table-wrap"><table>
              <thead><tr><th>Model field</th><th>File column</th><th>Confidence</th></tr></thead>
              <tbody>
                {fields.map((f) => (
                  <tr key={f}>
                    <td className="mono">{f}{required.has(f) && <span className="muted"> (required)</span>}</td>
                    <td>
                      <select aria-label={`Column for ${f}`} value={map[f] ?? ""} onChange={(e) => setMap({ ...map, [f]: e.target.value })}>
                        <option value="">(not in file)</option>
                        {preview.columns.map((c) => <option key={c}>{c}</option>)}
                      </select>
                    </td>
                    <td className="small">{preview.proposal.source_type === type && preview.proposal.mapping[f] ? preview.proposal.mapping[f].confidence.toFixed(2) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            {ready && (
              <div data-testid="hub-check" role="status" style={{ marginTop: 14 }}>
                <h2>Before you load</h2>
                {checkErr ? <p className="error">{checkErr}</p> : !check ? <p className="muted">Checking the rows…</p> : <>
                  <p className={check.usable === 0 ? "error" : undefined}>
                    <strong>{num(check.usable)} of {num(check.rows)} rows can be used.</strong>
                    {check.usable === check.rows ? " Nothing will be left out." : ""}</p>
                  {check.problems.length > 0 && <ul>{check.problems.map((p) => (
                    <li key={p.text}>{num(p.rows)} rows {p.text}.{p.examples.length > 0 && <span className="muted"> For example: {p.examples.join(", ")}.</span>}</li>))}</ul>}
                  {check.hold.length > 0 && <div data-testid="hub-hold">
                    {check.hold.map((h) => <p className="error" key={h}><strong>Not ready to load.</strong> {h}.</p>)}
                    {check.approvable && <label><input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} /> The dates are right, load it anyway</label>}
                  </div>}
                </>}
              </div>
            )}
            <h2 style={{ marginTop: 14 }}>First rows</h2>
            <div className="table-wrap">
              <table><thead><tr>{preview.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{preview.sample.map((r, i) => <tr key={i}>{preview.columns.map((c) => <td key={c}>{String(r[c])}</td>)}</tr>)}</tbody></table>
            </div>
            {held && <div style={{ marginTop: 14 }}><PublishAnyway why={held} busy={busy} onApprove={commit} /></div>}
            <div className="toolbar" style={{ marginTop: 12 }}>
              <button onClick={() => commit()} disabled={busy || missing.length > 0 || check?.usable === 0 || (!!check?.hold.length && !approved)} data-testid="hub-commit">Save mapping and load</button>
              <button className="secondary" onClick={() => setPreview(null)}>Cancel</button>
              {missing.length > 0 && <span className="error">Map the required fields: {missing.join(", ")}</span>}
            </div>
          </Card>
        )}
        <Card title="Saved mappings" className="span2" note="Stored as JSON in the data folder's mappings/, keyed by a hash of the column names.">
          <div className="table-wrap"><table>
            <thead><tr><th>Type</th><th>Layout</th><th>Fields mapped</th><th>Saved</th></tr></thead>
            <tbody>{(src.data?.mappings ?? []).map((m) => (
              <tr key={m.signature}><td>{m.source_type}</td><td className="small">{m.columns.join(", ")}</td>
                <td className="n">{Object.keys(m.mapping).length}</td><td className="small" style={{ whiteSpace: "nowrap" }}>{m.saved_at?.replace("T", " ")}</td></tr>))}</tbody>
          </table></div>
        </Card>
      </div>
    </>
  );
}
