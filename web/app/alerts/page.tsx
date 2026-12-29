"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Card, PageHead, Severity, Status } from "@/components/ui";
import { postJSON, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";

type Alert = {
  alert_key: string; rule_id: string; label: string; metric: string; by: string; scope: string;
  value: number; threshold: number; severity: string; message: string;
  status: string; first_week: string | null; owner: string | null; note: string | null; fired_before: boolean;
};
type Cleared = { alert_key: string; label: string; scope: string; message: string; first_week: string; cleared_week: string };
type Rule = { id: string; label: string; metric: string; by: string; weeks: number; op: string; threshold: number; high: number | null };
type AlertsData = { latest_week: string | null; alerts: Alert[]; cleared: Cleared[]; counts: Record<string, number>; rules: Rule[]; rules_file: string };

const DOLLARS = ["promo_net", "oos_lost"];
const dollars = (v: number) => `${v < 0 ? "-" : ""}$${Math.abs(Math.round(v)).toLocaleString()}`;
const fmtLimit = (metric: string, v: number | null) =>
  v === null ? "–" : metric === "sales_yoy" ? `${(v * 100).toFixed(0)}%` : DOLLARS.includes(metric) ? dollars(v) : `${v} pts`;
const fmtValue = (metric: string, v: number) =>
  metric === "sales_yoy" ? `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%` : DOLLARS.includes(metric) ? dollars(v) : `${v > 0 ? "+" : ""}${v.toFixed(1)} pts`;

/** Where to look next for each kind of alert. */
const NEXT: Record<string, { href: string; label: string }> = {
  sales_yoy: { href: "/sales", label: "Open Sales" },
  share_chg_pts: { href: "/share", label: "Open Market share" },
  price_index_chg: { href: "/pricing", label: "Open Pricing" },
  promo_net: { href: "/trade-spend", label: "Open Trade spend" },
  oos_lost: { href: "/availability", label: "Open Availability" },
};

type Tab = "all" | "high" | "new" | "acknowledged";

function AckForm({ alert, canEdit, onDone }: { alert: Alert; canEdit: boolean | null; onDone: () => void }) {
  const [owner, setOwner] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (alert.status === "acknowledged")
    return <div className="small" data-testid="ack-done"><div className="muted">Acknowledged by</div><strong>{alert.owner}</strong>{alert.note && <div>{alert.note}</div>}</div>;
  if (!canEdit) return canEdit === false ? <p className="small muted">Nobody has picked this up yet. An analyst or admin can.</p> : null;
  return (
    <form className="stack" data-testid="ack-form" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setErr(null);
      try { await postJSON("/api/alerts/ack", { alert_key: alert.alert_key, owner, note }); onDone(); }
      catch (x) { setErr(String((x as Error).message)); } finally { setBusy(false); }
    }}>
      <label className="field">Owner<input type="text" placeholder="Who is on it?" value={owner} onChange={(e) => setOwner(e.target.value)} required /></label>
      <label className="field">Note<input type="text" placeholder="What happens next" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div><button type="submit" disabled={busy}>{busy ? "Saving…" : "Acknowledge"}</button></div>
      {err && <span className="error small" role="alert">{err}</span>}
    </form>
  );
}

export default function AlertsPage() {
  const canEdit = useCanEdit();
  const [nonce, setNonce] = useState(0);
  const { data, loading, error } = useApi<AlertsData>(`/api/alerts?n=${nonce}`);
  const [tab, setTab] = useState<Tab>("all");
  const [picked, setPicked] = useState<string | null>(null);
  const all = data?.alerts ?? [];
  const match = (a: Alert, t: Tab) => t === "all" || (t === "high" ? a.severity === "high" : t === "new" ? a.status === "new" : a.status === t);
  const rows = all.filter((a) => match(a, tab));
  useEffect(() => { if (!picked && all.length) setPicked(all[0].alert_key); }, [all, picked]);
  const sel = all.find((a) => a.alert_key === picked) ?? rows[0];
  const rule = data?.rules.find((r) => r.id === sel?.rule_id);
  const pick = (key: string) => {
    setPicked(key);
    // When the detail panel sits under the list (narrow windows), bring it into view.
    requestAnimationFrame(() => {
      const el = document.querySelector("[data-testid=alert-detail]");
      if (el && el.getBoundingClientRect().top > window.innerHeight * 0.6) {
        const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        el.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
      }
    });
  };
  const tabs: [Tab, string][] = [["all", "All"], ["high", "High"], ["new", "New"], ["acknowledged", "Acknowledged"]];

  return (
    <>
      <PageHead title="Alerts"
                lede={data?.latest_week ? `Checked on every data load · data to week ending ${data.latest_week} · ${data.rules.length} rules across retailers and segments` : "Rules on our sales, share, price index and promotion results, against the same weeks a year ago."}>
        <a className="btn secondary" href="#rules">Rules</a>
      </PageHead>
      <Status loading={loading} error={error} />

      <div className="tabs" role="tablist" aria-label="Filter alerts">
        {tabs.map(([t, label]) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>
            {label}<span className="n">{all.filter((a) => match(a, t)).length}</span>
          </button>
        ))}
        {data?.counts && <span className="small muted" style={{ marginLeft: "auto", alignSelf: "center" }} data-testid="alert-counts">Register: {Object.entries(data.counts).map(([k, v]) => `${v} ${k}`).join(", ")}</span>}
      </div>

      <div className="row" style={{ marginBottom: 16, alignItems: "flex-start" }}>
        <section className="card wide" style={{ padding: 0, overflow: "hidden" }}>
          {data && rows.length === 0 && <p className="muted" style={{ padding: 20 }}>{all.length === 0 ? "Nothing is firing this week." : "No alert in this view."}</p>}
          {rows.length > 0 && (
            <div className="table-wrap">
              <table className="phone-cards" data-testid="alert-table">
                <thead><tr><th>Severity</th><th>What changed</th><th>Status</th><th>Owner</th></tr></thead>
                <tbody>
                  {rows.map((a) => (
                    <tr key={a.alert_key} className={`clickable ${sel?.alert_key === a.alert_key ? "selected" : ""}`} tabIndex={0}
                        aria-selected={sel?.alert_key === a.alert_key}
                        onClick={() => pick(a.alert_key)} onKeyDown={(e) => e.key === "Enter" && pick(a.alert_key)}>
                      <td><Severity level={a.severity} /></td>
                      <td className="lead"><strong style={{ fontWeight: 600 }}>{a.scope}</strong> · {a.message.replace(`${a.scope}: `, "")}<div className="small muted">{a.label}</div></td>
                      <td><span className={`chip ${a.status === "acknowledged" ? "ok" : ""}`}>{a.status}</span></td>
                      <td className="small muted" data-label="Owner">{a.owner ?? "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {sel && (
          <aside className="card side detail stack" aria-label="Alert detail" data-testid="alert-detail">
            <div style={{ display: "flex", gap: 8 }}><Severity level={sel.severity} /><span className={`chip ${sel.status === "acknowledged" ? "ok" : ""}`}>{sel.status}</span></div>
            <h2 className="big" style={{ margin: "10px 0 0" }}>{sel.scope}</h2>
            <p>{sel.message}</p>
            <div className="grid g2" style={{ gap: 10 }}>
              <div className="stat-box"><div className="small muted">Now</div><div className="big neg">{fmtValue(sel.metric, sel.value)}</div></div>
              <div className="stat-box"><div className="small muted">Fires at</div><div className="big">{rule ? `${rule.op} ${fmtLimit(rule.metric, rule.threshold)}` : fmtLimit(sel.metric, sel.threshold)}</div></div>
            </div>
            <p className="small muted">{sel.label}{rule ? ` · ${rule.weeks} weeks against a year ago` : ""}{sel.first_week ? ` · first fired week ending ${sel.first_week}` : ""}</p>
            <div style={{ borderTop: "1px solid var(--c-line)", paddingTop: 14 }}>
              <AckForm key={sel.alert_key} alert={sel} canEdit={canEdit} onDone={() => setNonce((n) => n + 1)} />
            </div>
            <div className="chips">
              {NEXT[sel.metric] && <Link className="btn secondary" href={NEXT[sel.metric].href}>{NEXT[sel.metric].label}</Link>}
              <Link className="btn secondary" href="/ask">Ask why</Link>
            </div>
          </aside>
        )}
      </div>

      <div className="row">
        <div id="rules" className="wide">
          <Card title="Rules" note={data && canEdit ? <>Edit the thresholds in <span className="mono">{data.rules_file}</span>; the next check uses them.</> : undefined}>
            <div className="table-wrap">
              <table data-testid="alert-rules">
                <thead><tr><th>Rule</th><th className="n">Weeks</th><th className="n">Fires</th><th className="n">High</th></tr></thead>
                <tbody>{(data?.rules ?? []).map((r) => (
                  <tr key={r.id}><td>{r.label}</td><td className="n">{r.weeks}</td>
                    <td className="n">{r.op} {fmtLimit(r.metric, r.threshold)}</td><td className="n">{fmtLimit(r.metric, r.high)}</td></tr>))}</tbody>
              </table>
            </div>
          </Card>
        </div>
        <div className="side">
          <Card title="Recently cleared">
            {(data?.cleared.length ?? 0) > 0
              ? <ul className="list-clean small">{data!.cleared.map((c) => <li key={c.alert_key}><span className="pos">cleared {c.cleared_week}</span>: {c.message}</li>)}</ul>
              : <p className="small muted">Nothing has cleared yet.</p>}
          </Card>
        </div>
      </div>
    </>
  );
}
