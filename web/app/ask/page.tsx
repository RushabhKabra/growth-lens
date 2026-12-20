"use client";
import { useState } from "react";
import { Card, PageHead } from "@/components/ui";
import { postJSON } from "@/lib/api";

type Answer = { question: string; sql: string; how: string; columns: string[]; rows: Record<string, unknown>[]; row_count: number };

const EXAMPLES = [
  "share by brand in Quebec last 13 weeks",
  "top 5 products by sales for our brands",
  "average price of White Loaf by brand",
  "which retailer sells the most Hearthstone sourdough",
  "weekly units for Pantry Select in 2026",
  "promo weeks by brand last 26 weeks",
];

const fmt = (v: unknown) => (typeof v === "number" ? v.toLocaleString("en-CA", { maximumFractionDigits: 2 }) : String(v ?? ""));

export default function AskPage() {
  const [q, setQ] = useState(EXAMPLES[0]);
  const [sql, setSql] = useState("");
  const [ans, setAns] = useState<Answer | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (question: string, override?: string) => {
    setBusy(true); setErr(null);
    try {
      const a = await postJSON<Answer>("/api/ask", { question, sql: override || undefined });
      setAns(a); setSql(a.sql);
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHead title="Ask a question, see the SQL" lede="Your question becomes one read-only SQL query over the DuckDB model. The SQL is always shown, and you can edit it and run it again." />
      <div className="grid g3">
        <Card title="Question" className="span2">
          <form onSubmit={(e) => { e.preventDefault(); run(q); }} className="toolbar">
            <label className="field" style={{ flex: 1, minWidth: 260 }}>Ask about sales, units, share, price, %ACV or promo weeks
              <input type="text" value={q} onChange={(e) => setQ(e.target.value)} data-testid="ask-input" />
            </label>
            <button type="submit" disabled={busy} data-testid="ask-submit">{busy ? "Running…" : "Ask"}</button>
          </form>
          {err && <p className="error" role="alert" style={{ marginTop: 8 }}>{err}</p>}
        </Card>
        <Card title="Try one">
          <ul className="list-clean">{EXAMPLES.map((e) => (
            <li key={e}><button className="secondary" style={{ minHeight: 30, padding: "3px 9px", fontSize: 13 }} onClick={() => { setQ(e); run(e); }}>{e}</button></li>))}</ul>
        </Card>
        {ans && (
          <>
            <Card title="SQL that ran" className="span2" note={`${ans.how}. Guarded: one SELECT, known tables only, read-only connection, 500-row cap.`}>
              <textarea rows={7} value={sql} onChange={(e) => setSql(e.target.value)} aria-label="SQL" data-testid="ask-sql" />
              <div className="toolbar" style={{ marginTop: 8 }}>
                <button className="secondary" onClick={() => run(ans.question, sql)} disabled={busy}>Run edited SQL</button>
              </div>
            </Card>
            <Card title={`Result, ${ans.row_count} rows`} className="span2">
              <div className="table-wrap" style={{ maxHeight: 420, overflowY: "auto" }}>
                <table data-testid="ask-result">
                  <thead><tr>{ans.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>{ans.rows.map((r, i) => <tr key={i}>{ans.columns.map((c) => <td key={c} className={typeof r[c] === "number" ? "n" : ""}>{fmt(r[c])}</td>)}</tr>)}</tbody>
                </table>
              </div>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
