"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Severity, Status } from "@/components/ui";
import PublishAnyway from "@/components/PublishAnyway";
import SqlPeek from "@/components/SqlPeek";
import Versions from "@/components/Versions";
import { useCompany } from "@/lib/company";
import { Held, postJSON, qs, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";
import { AXIS, C, num } from "@/lib/format";

type Issue = { issue_key: string; check_name: string; source: string; severity: string; entity: string; week_ending: string | null; detail: string; rows_affected: number; action: string; status: string; owner: string | null; note: string | null; first_seen: string };
type Feed = { source: string; label: string; status: string; files: number; last_week_loaded?: string; last_arrival?: string; next_due?: string; days_late?: number };
type Resolved = { issue_key: string; check_name: string; entity: string; week_ending: string | null; resolved_at: string };
type Stream = { banner: string; region: string; has_pos_feed: boolean; pos_flags: number; syn_flags: number; flagged_weeks: number; pos_to_ship_norm: number | null; syn_to_ship_norm: number | null };
type Point = { week_ending: string; syn_units: number | null; pos_units: number | null; ship_units: number | null; flag_pos_vs_ship: boolean | null; flag_syn_vs_pos: boolean | null };
type Data = { issues: Issue[]; streams: Stream[]; methods_note: string; run: { run_id: string }[]; loads: { file: string; source_type: string; rows: number }[]; feeds: Feed[]; register: Record<string, number>; resolved: Resolved[]; as_of: string };

function AckForm({ issue, canEdit, onDone }: { issue: Issue; canEdit: boolean | null; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [owner, setOwner] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (issue.status === "acknowledged") return <div className="small"><strong>{issue.owner}</strong>{issue.note && <div className="muted">{issue.note}</div>}</div>;
  if (!canEdit) return null;
  if (!open) return <button className="secondary" style={{ minHeight: 28, padding: "2px 8px", fontSize: 12 }} onClick={() => setOpen(true)}>Acknowledge</button>;
  return (
    <form className="stack" style={{ minWidth: 160 }} onSubmit={async (e) => {
      e.preventDefault();
      try { await postJSON("/api/quality/ack", { issue_key: issue.issue_key, owner, note }); onDone(); } catch (x) { setErr(String((x as Error).message)); }
    }}>
      <input type="text" placeholder="Owner" aria-label="Owner" value={owner} onChange={(e) => setOwner(e.target.value)} required />
      <input type="text" placeholder="Note (optional)" aria-label="Note" value={note} onChange={(e) => setNote(e.target.value)} />
      <button type="submit" style={{ minHeight: 28, padding: "2px 8px", fontSize: 12 }}>Save</button>
      {err && <span className="error small">{err}</span>}
    </form>
  );
}

export default function QualityPage() {
  const canEdit = useCanEdit();
  // The online demo refuses a rebuild, for admins too (OFF_IN_PUBLIC_DEMO in api/main.py).
  const hub = useApi<{ uploads: boolean }>(canEdit ? "/api/hub/sources" : null);
  const canRun = canEdit && (hub.data?.uploads || !!hub.error);
  const [nonce, setNonce] = useState(0);
  const { data, loading, error } = useApi<Data>(`/api/quality?n=${nonce}`);
  const [sev, setSev] = useState("All");
  const co = useCompany();
  const [chosen, setStream] = useState<{ banner: string; region: string } | null>(null);
  const stream = chosen ?? { banner: co?.start.stream[0] ?? "", region: co?.start.stream[1] ?? "" };
  const pts = useApi<Point[]>(stream.banner ? `/api/quality/stream?${qs(stream)}` : null);
  const [running, setRunning] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [stat, setStat] = useState("All");
  const issues = (data?.issues ?? []).filter((i) => (sev === "All" || i.severity === sev) && (stat === "All" || i.status === stat));
  const flagged = useMemo(() => (pts.data ?? []).filter((p) => p.flag_pos_vs_ship || p.flag_syn_vs_pos).map((p) => p.week_ending), [pts.data]);
  const [held, setHeld] = useState<string | null>(null);
  const rerun = async (note = "") => {
    setRunning(true);
    setFailed(null);
    try { await postJSON("/api/pipeline/run", { approve_note: note }); setHeld(null); setNonce((n) => n + 1); }
    catch (e) { if (e instanceof Held) setHeld(e.message); else setFailed(e instanceof Error ? e.message : String(e)); }
    finally { setRunning(false); }
  };
  return (
    <>
      <PageHead title="Data health"
                lede="Every load is checked (nulls, duplicates, gaps, UPC and SKU matching, outliers, units vs cases) and POS, syndicated and shipments are cross-checked weekly before any number reaches a report.">
        {canRun && <button onClick={() => rerun()} disabled={running}>{running ? "Running…" : "Re-run pipeline and checks"}</button>}
      </PageHead>
      {held && <PublishAnyway why={held} busy={running} onApprove={rerun} />}
      {failed && <p className="error" role="alert">{failed}</p>}
      <Status loading={loading} error={error} />
      {data && (
        <div className="kpis feeds" style={{ marginBottom: 16 }} data-testid="feed-cards">
          {data.feeds.map((f) => (
            <div key={f.source} className="card">
              <div className="feed"><strong>{f.label}</strong><span className={`chip ${f.status === "on time" ? "ok" : ""}`} style={f.status === "on time" ? undefined : { background: "#fdf1e4", color: "#8a4a12" }}>{f.status}{f.days_late ? `, ${f.days_late} days` : ""}</span></div>
              <div className="small muted" style={{ marginTop: 8 }}>{f.files} file(s) · to week ending {f.last_week_loaded ?? "–"}<br />next due {f.next_due ?? "–"}</div>
            </div>
          ))}
        </div>
      )}
      <div className="grid g3">
        <Card title="Issues" className="span2" note={data?.run?.[0] ? `Run ${data.run[0].run_id}. Auto-fixes are listed with the rule applied; nothing is changed silently.` : undefined}>
          <div className="toolbar" style={{ marginBottom: 8 }}>
            <Select label="Severity" value={sev} options={["All", "high", "medium", "low"]} onChange={setSev} />
            <Select label="Status" value={stat} options={["All", "new", "recurring", "acknowledged"]} onChange={setStat} />
            {data?.register && <span className="small muted" data-testid="register-counts">Register: {Object.entries(data.register).map(([k, v]) => `${v} ${k}`).join(", ")}</span>}
          </div>
          <div className="table-wrap">
            <table className="phone-cards" data-testid="issue-table">
              <thead><tr><th>Severity</th><th>Status</th><th>Check</th><th>Where</th><th>Week</th><th>What we found</th><th>Action</th><th>Owner</th></tr></thead>
              <tbody>
                {issues.map((i, k) => (
                  <tr key={k}><td><Severity level={i.severity} /></td><td><span className="chip">{i.status}</span><div className="small muted">since {i.first_seen?.slice(0, 10)}</div></td>
                    <td className="mono">{i.check_name}</td><td className="lead">{i.entity}<div className="small muted">{i.source}</div></td>
                    <td data-label={i.week_ending ? "Week" : undefined}>{i.week_ending ?? ""}</td><td className="lead">{i.detail}</td><td className="lead small" data-label="Action">{i.action}</td>
                    <td className="lead"><AckForm issue={i} canEdit={canEdit} onDone={() => setNonce((n) => n + 1)} /></td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Feed status" note={data ? `As of ${data.as_of}. Due dates use each vendor's usual delay after the period ends (an assumption, in config.py).` : undefined}>
          <div className="table-wrap"><table data-testid="feed-status">
            <thead><tr><th>Source</th><th>Last week</th><th>Next due</th><th>Status</th></tr></thead>
            <tbody>{(data?.feeds ?? []).map((f) => (
              <tr key={f.source}><td>{f.label}<div className="small muted">{f.files} file(s), last arrived {f.last_arrival ?? "never"}</div></td>
                <td>{f.last_week_loaded ?? "–"}</td><td>{f.next_due ?? "–"}</td>
                <td><span className={f.status === "on time" ? "pos" : "neg"}>{f.status}{f.days_late ? `, ${f.days_late} days` : ""}</span></td></tr>))}</tbody>
          </table></div>
        </Card>
        <Card title="Sources in the last load" note="When two files hold the same key, the newer file wins: a resend replaces the earlier rows.">
          <div className="table-wrap"><table>
            <thead><tr><th>File</th><th>Type</th><th className="n">Rows</th></tr></thead>
            <tbody>{(data?.loads ?? []).map((l) => <tr key={l.file}><td className="small">{l.file}</td><td>{l.source_type}</td><td className="n">{num(l.rows)}</td></tr>)}</tbody>
          </table></div>
        </Card>
        <Versions canEdit={!!canRun} nonce={nonce} onChange={() => setNonce((n) => n + 1)} />
        <Card title="Reconciliation by stream" note="Click a row to drill down. Normal ratio = each stream's median, because shipments run a little above sales (stales and returns).">
          <div className="table-wrap"><table>
            <thead><tr><th>Banner and region</th><th className="n">POS / ship</th><th className="n">Flagged weeks</th></tr></thead>
            <tbody>
              {(data?.streams ?? []).map((s) => {
                const sel = s.banner === stream.banner && s.region === stream.region;
                return (
                  <tr key={s.banner + s.region} className={`clickable ${sel ? "selected" : ""}`} tabIndex={0}
                      onClick={() => setStream({ banner: s.banner, region: s.region })}
                      onKeyDown={(e) => e.key === "Enter" && setStream({ banner: s.banner, region: s.region })}>
                    <td>{s.banner} - {s.region}{!s.has_pos_feed && <div className="small muted">no POS feed</div>}</td>
                    <td className="n">{s.pos_to_ship_norm ? s.pos_to_ship_norm.toFixed(2) : "–"}</td>
                    <td className="n">{s.flagged_weeks || ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
        </Card>
        <Card title={`Drill-down: ${stream.banner} - ${stream.region}, our units by source`} className="span2"
              note={flagged.length ? `${flagged.length} flagged week(s), shaded.` : "No flagged weeks for this stream."}>
          <Legend items={[{ name: "Shipments", colour: C.ink }, { name: "Syndicated", colour: C.pl }, { name: "POS", colour: C.ours }]} />
          <div style={{ height: 280 }}>
            <ResponsiveContainer>
              <LineChart data={pts.data ?? []} margin={{ top: 8, right: 8 }}>
                <CartesianGrid stroke={C.line} vertical={false} />
                <XAxis dataKey="week_ending" tick={AXIS} minTickGap={40} />
                <YAxis tick={AXIS} width={60} tickFormatter={(v) => num(v)} />
                <Tooltip formatter={(v: number) => num(v)} />
                {flagged.map((w) => <ReferenceLine key={w} x={w} stroke={C.neg} strokeOpacity={0.18} strokeWidth={8} />)}
                <Line dataKey="ship_units" name="Shipments" stroke={C.ink} dot={false} isAnimationActive={false} />
                <Line dataKey="syn_units" name="Syndicated" stroke={C.pl} dot={false} isAnimationActive={false} />
                <Line dataKey="pos_units" name="POS" stroke={C.ours} dot={false} strokeWidth={2} isAnimationActive={false} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Resolved recently" note="Issues that were in the register and are gone in the latest run.">
          {(data?.resolved ?? []).length ? (
            <ul className="list-clean small" data-testid="resolved">{data!.resolved.map((r) => <li key={r.issue_key}><span className="mono">{r.check_name}</span> {r.entity} {r.week_ending ?? ""} <span className="muted">resolved {r.resolved_at.slice(0, 10)}</span></li>)}</ul>
          ) : <p className="muted small">Nothing resolved yet.</p>}
        </Card>
        <Card title="Methods note (written automatically each run)" className="span2">
          <div className="methods" data-testid="methods-note">{data?.methods_note}</div>
          <SqlPeek name="20_facts" note="Every cleaning rule, each leaving a flag column. The reconciliation itself is in growthlens/quality.py." />
        </Card>
      </div>
    </>
  );
}
