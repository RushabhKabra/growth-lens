"use client";
import { useState } from "react";
import { Card, EmptyNote, PageHead } from "@/components/ui";
import { postJSON } from "@/lib/api";
import { useCompany, type Company } from "@/lib/company";

type Context = Record<string, unknown> & { metric?: string; dim?: string; filters?: Record<string, string[]>; ours?: boolean; pl?: boolean };
type Answer = {
  question: string; sql: string; how: string; columns: string[]; rows: Record<string, unknown>[]; row_count: number;
  context: Context; understood: string; follow_up: boolean;
};
type Turn = { question: string; understood: string; follow_up: boolean; rows: number };

/** Example questions in this company's own names; the demo keeps ones that show its stories. */
function examples(co: Company | null): string[] {
  if (!co || co.demo) return [
    "share by brand in Quebec last 13 weeks",
    "top 5 products by sales for our brands",
    "average price of White Loaf by brand",
    "which retailer sells the most Hearthstone sourdough",
    "weekly units for Pantry Select in 2026",
    "promo weeks by brand last 26 weeks",
  ];
  const [brand, segment] = co.start.price;
  return [
    `share by brand in ${co.start.region} last 13 weeks`,
    "top 5 products by sales for our brands",
    `average price of ${segment} by brand`,
    `which retailer sells the most ${brand} ${segment}`,
    `weekly units for ${co.competitors[0] ?? brand} in ${co.next_year - 1}`,
    "promo weeks by brand last 26 weeks",
  ];
}

/** Short follow-ups that make sense after this answer (skip ones that would change nothing). */
function suggestions(ctx: Context): string[] {
  const f = ctx.filters ?? {};
  const out: string[] = [];
  if (!ctx.ours) out.push("only our brands");
  if (ctx.ours || ctx.pl || f.brand) out.push("every brand");
  if (!f.region) out.push("just Ontario", "just Quebec");
  else out.push("all regions");
  if (ctx.dim !== "banner") out.push("by retailer");
  if (ctx.dim !== "region" && !f.region) out.push("by region");
  if (ctx.metric !== "units") out.push("what about units");
  if (ctx.metric !== "dollars") out.push("what about sales");
  const t = ctx.time as { kind?: string; n?: number } | undefined;
  if (!(t?.kind === "weeks" && t.n === 13)) out.push("last 13 weeks");
  else out.push("last 4 weeks");
  return out.slice(0, 6);
}

const fmt = (v: unknown) => (typeof v === "number" ? v.toLocaleString("en-CA", { maximumFractionDigits: 2 }) : String(v ?? ""));

export default function AskPage() {
  const co = useCompany();
  const EXAMPLES = examples(co);
  const [typed, setQ] = useState<string | null>(null);
  const q = typed ?? (co ? EXAMPLES[0] : "");
  const [sql, setSql] = useState("");
  const [ans, setAns] = useState<Answer | null>(null);
  const [thread, setThread] = useState<Turn[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  /** fresh: ignore the last answer and start a new thread. */
  const run = async (question: string, opts: { fresh?: boolean; override?: string } = {}) => {
    if (!question.trim()) return;
    setBusy(true); setErr(null);
    const context = opts.fresh ? undefined : ans?.context;
    try {
      const a = await postJSON<Answer>("/api/ask", { question, sql: opts.override || undefined, context });
      setAns(a); setSql(a.sql);
      if (!opts.override) {
        const turn = { question, understood: a.understood, follow_up: a.follow_up, rows: a.row_count };
        setThread((t) => (a.follow_up ? [...t, turn] : [turn]));
        setQ("");
      }
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  const reset = () => { setAns(null); setThread([]); setSql(""); setErr(null); setQ(""); };

  return (
    <>
      <PageHead title="Assistant" lede="Ask in plain English, then follow up in a few words: 'now just Quebec', 'what about units', 'by retailer'. Every answer shows the read-only query it ran." />
      <EmptyNote />
      <div className="grid g3">
        <Card className="span2">
          <form onSubmit={(e) => { e.preventDefault(); run(q); }} className="toolbar" style={{ alignItems: "stretch" }}>
            <label className="field" style={{ flex: 1, minWidth: 260 }}>
              {ans ? "Follow up, or ask something new" : "Ask about sales, units, share, price, %ACV or promo weeks"}
              <input type="text" value={q} onChange={(e) => setQ(e.target.value)} data-testid="ask-input" style={{ minHeight: 46, fontSize: 15 }}
                     placeholder={ans ? "e.g. now just Quebec" : "e.g. share by brand in Quebec last 13 weeks"} />
            </label>
            <button type="submit" disabled={busy} data-testid="ask-submit" style={{ alignSelf: "flex-end", minHeight: 46 }}>{busy ? "Running…" : "Ask"}</button>
            {ans && <button type="button" className="secondary" onClick={reset} style={{ alignSelf: "flex-end", minHeight: 46 }} data-testid="ask-new">New question</button>}
          </form>
          {err && <p className="error" role="alert" style={{ marginTop: 8 }}>{err}</p>}
          {thread.length > 0 && (
            <ol className="thread" data-testid="ask-thread" aria-label="This conversation">
              {thread.map((t, i) => (
                <li key={i} aria-current={i === thread.length - 1 ? "step" : undefined}>
                  <span className="you">{t.follow_up ? "Then" : "You asked"}</span> “{t.question}”
                  <div className="small muted">Understood as {t.understood} · {t.rows} rows</div>
                </li>
              ))}
            </ol>
          )}
        </Card>
        <Card title="Try asking">
          <ul className="list-clean" style={{ listStyle: "none", padding: 0 }}>{EXAMPLES.map((e) => (
            <li key={e}><button className="secondary" style={{ width: "100%", justifyContent: "flex-start", textAlign: "left", fontWeight: 500 }} onClick={() => run(e, { fresh: true })}>{e}</button></li>))}</ul>
        </Card>
        {ans && (
          <>
            <Card title={`Answer · ${ans.row_count} rows`} className="span2">
              <p className="small" data-testid="ask-understood" style={{ marginTop: -4 }}><span className="muted">Understood as</span> <strong>{ans.understood || "your edited query"}</strong></p>
              <div className="table-wrap" style={{ maxHeight: 420, overflowY: "auto" }}>
                <table data-testid="ask-result">
                  <thead><tr>{ans.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>{ans.rows.map((r, i) => <tr key={i}>{ans.columns.map((c) => <td key={c} className={typeof r[c] === "number" ? "n" : ""}>{fmt(r[c])}</td>)}</tr>)}</tbody>
                </table>
              </div>
              {ans.context?.metric && (
                <div className="chips" style={{ marginTop: 14, borderTop: "1px solid var(--c-line)", paddingTop: 12 }} data-testid="ask-followups">
                  <span className="small muted">Follow up:</span>
                  {suggestions(ans.context).map((f) => (
                    <button key={f} type="button" disabled={busy} onClick={() => run(f)}>{f}</button>
                  ))}
                </div>
              )}
            </Card>
            <Card title="Query that ran" className="span2" note={`${ans.how}. Guarded: one SELECT, known tables only, read-only connection, 500-row cap.`}>
              <textarea rows={7} value={sql} onChange={(e) => setSql(e.target.value)} aria-label="SQL" data-testid="ask-sql" />
              <div className="toolbar" style={{ marginTop: 8 }}>
                <button className="secondary" onClick={() => run(ans.question, { override: sql })} disabled={busy}>Run edited SQL</button>
              </div>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
