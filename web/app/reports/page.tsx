"use client";
import { useState } from "react";
import { Card, EmptyNote, PageHead } from "@/components/ui";
import { postJSON, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";

type Meta = { week?: string; pdf?: string; xlsx?: string; sales_pdf?: string; headlines?: string[]; commentary?: string; generated_at?: string };

export default function ReportsPage() {
  const canEdit = useCanEdit();
  const [nonce, setNonce] = useState(0);
  const latest = useApi<Meta>(`/api/report/latest?n=${nonce}`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { await postJSON("/api/report"); setNonce((n) => n + 1); } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  const m = latest.data;
  return (
    <>
      <PageHead title="Weekly report" lede="One click (or a schedule) builds the PDF and Excel report: headline insights, charts, promo scorecard, opportunities, data quality, and a required Assumptions & limitations section.">
        {canEdit && <button onClick={run} disabled={busy} data-testid="report-run">{busy ? "Building…" : "Build this week's report"}</button>}
      </PageHead>
      <EmptyNote />
      {err && <p className="error" role="alert">{err}</p>}
      <div className="grid g3">
        <Card title={m?.week ? `Week ending ${m.week}` : "No report yet"} className="span2" note={m?.generated_at ? `Generated ${m.generated_at.replace("T", " ")}. ${m.commentary}` : undefined}>
          {m?.headlines ? <ul className="list-clean" data-testid="report-headlines">{m.headlines.map((h) => <li key={h}>{h}</li>)}</ul> : <p className="muted">{canEdit === false ? "Nobody has built this week's report yet. An analyst or admin can." : "Build the report to see headlines."}</p>}
          {m?.pdf && (
            <div className="toolbar" style={{ marginTop: 14 }}>
              <a className="btn" href={`/api/files/${m.pdf}`}>Download PDF</a>
              <a className="btn secondary" href={`/api/files/${m.xlsx}`}>Download Excel</a>
              {m.sales_pdf && <a className="btn secondary" data-testid="sales-pdf" href={`/api/files/${m.sales_pdf}`}>Sales edition (PDF)</a>}
            </div>
          )}
        </Card>
        <Card title="How the numbers stay honest">
          <ul className="list-clean small">
            <li>Every number is computed in Python and SQL from the model.</li>
            <li>Commentary is filled from templates. An AI model is off by default; if switched on, it may only rephrase, and any new number makes us discard its text.</li>
            <li>The Assumptions & limitations section is always included.</li>
          </ul>
          {canEdit && <><h2 style={{ marginTop: 14 }}>Schedule it</h2>
          <p className="small">Run <span className="mono">make weekly</span> from cron or launchd every Monday at 7:00. Examples are in <span className="mono">ops/</span>.</p></>}
        </Card>
      </div>
    </>
  );
}
