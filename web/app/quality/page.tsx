"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Legend, PageHead, Select, Severity, Status } from "@/components/ui";
import SqlPeek from "@/components/SqlPeek";
import { postJSON, qs, useApi } from "@/lib/api";
import { AXIS, C, num } from "@/lib/format";

type Issue = { check_name: string; source: string; severity: string; entity: string; week_ending: string | null; detail: string; rows_affected: number; action: string };
type Stream = { banner: string; region: string; has_pos_feed: boolean; pos_flags: number; syn_flags: number; flagged_weeks: number; pos_to_ship_norm: number | null; syn_to_ship_norm: number | null };
type Point = { week_ending: string; syn_units: number | null; pos_units: number | null; ship_units: number | null; flag_pos_vs_ship: boolean | null; flag_syn_vs_pos: boolean | null };
type Data = { issues: Issue[]; streams: Stream[]; methods_note: string; run: { run_id: string }[]; loads: { file: string; source_type: string; rows: number }[] };

export default function QualityPage() {
  const [nonce, setNonce] = useState(0);
  const { data, loading, error } = useApi<Data>(`/api/quality?n=${nonce}`);
  const [sev, setSev] = useState("All");
  const [stream, setStream] = useState<{ banner: string; region: string }>({ banner: "Lakeshore Foods", region: "Quebec" });
  const pts = useApi<Point[]>(`/api/quality/stream?${qs(stream)}`);
  const [running, setRunning] = useState(false);
  const issues = (data?.issues ?? []).filter((i) => sev === "All" || i.severity === sev);
  const flagged = useMemo(() => (pts.data ?? []).filter((p) => p.flag_pos_vs_ship || p.flag_syn_vs_pos).map((p) => p.week_ending), [pts.data]);
  const rerun = async () => {
    setRunning(true);
    try { await postJSON("/api/pipeline/run"); setNonce((n) => n + 1); } finally { setRunning(false); }
  };
  return (
    <>
      <PageHead title="Why don't the numbers agree?"
                lede="Rule checks on every load (nulls, duplicates, gaps, UPC and SKU matching, outliers, units vs cases) and a weekly cross-check of POS, syndicated and shipments. Each run writes a methods note.">
        <button onClick={rerun} disabled={running}>{running ? "Running…" : "Re-run pipeline and checks"}</button>
      </PageHead>
      <Status loading={loading} error={error} />
      <div className="grid g3">
        <Card title="Discrepancy log" className="span2" note={data?.run?.[0] ? `Run ${data.run[0].run_id}. Auto-fixes are listed with the rule applied; nothing is changed silently.` : undefined}>
          <div className="toolbar" style={{ marginBottom: 8 }}>
            <Select label="Severity" value={sev} options={["All", "high", "medium", "low"]} onChange={setSev} />
          </div>
          <div className="table-wrap">
            <table data-testid="issue-table">
              <thead><tr><th>Severity</th><th>Check</th><th>Where</th><th>Week</th><th>What we found</th><th>Action</th></tr></thead>
              <tbody>
                {issues.map((i, k) => (
                  <tr key={k}><td><Severity level={i.severity} /></td><td className="mono">{i.check_name}</td><td>{i.entity}<div className="small muted">{i.source}</div></td>
                    <td>{i.week_ending ?? ""}</td><td>{i.detail}</td><td className="small">{i.action}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Sources in the last load">
          <table>
            <thead><tr><th>File</th><th>Type</th><th className="n">Rows</th></tr></thead>
            <tbody>{(data?.loads ?? []).map((l) => <tr key={l.file}><td className="small">{l.file}</td><td>{l.source_type}</td><td className="n">{num(l.rows)}</td></tr>)}</tbody>
          </table>
        </Card>
        <Card title="Reconciliation by stream" note="Click a row to drill down. Normal ratio = each stream's median, because shipments run a little above sales (stales and returns).">
          <table>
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
          </table>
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
        <Card title="Methods note (written automatically each run)" className="span2">
          <div className="methods" data-testid="methods-note">{data?.methods_note}</div>
          <SqlPeek name="20_facts" note="Every cleaning rule, each leaving a flag column. The reconciliation itself is in growthlens/quality.py." />
        </Card>
      </div>
    </>
  );
}
