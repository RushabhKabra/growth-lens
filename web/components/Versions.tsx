"use client";
import { useState } from "react";
import { Card } from "@/components/ui";
import { postJSON, useApi } from "@/lib/api";
import { num } from "@/lib/format";

type Version = { id: string; live: boolean; built_at: string; latest_week: string; issues: number; files: unknown[] };

/** The last few versions of the numbers, and a way back to one. */
export default function Versions({ canEdit, nonce, onChange }: { canEdit: boolean; nonce: number; onChange: () => void }) {
  const { data } = useApi<Version[]>(`/api/versions?n=${nonce}`);
  const [pick, setPick] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const use = async (id: string) => {
    setBusy(true); setErr(null); setMsg(null);
    try {
      const r = await postJSON<{ put_aside: string[]; brought_back: string[] }>("/api/versions/use", { id, note });
      setMsg("This version is live now." + (r.put_aside.length ? ` Put aside in the data folder's held/: ${r.put_aside.join(", ")}.` : "")
        + (r.brought_back.length ? ` Back in use: ${r.brought_back.join(", ")}.` : ""));
      setPick(null); setNote(""); onChange();
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  return (
    <Card title="Versions" className="span2" note="Each load makes a new version, and the last five are kept. Going back puts the files loaded since then aside. It doesn't delete them.">
      <div className="table-wrap"><table data-testid="versions">
        <thead><tr><th>Built</th><th>Data to</th><th className="n">Files</th><th className="n">Issues</th><th></th></tr></thead>
        <tbody>{(data ?? []).map((v) => (
          <tr key={v.id}><td>{v.built_at.replace("T", " ")}</td><td>{v.latest_week}</td><td className="n">{num(v.files.length)}</td><td className="n">{num(v.issues)}</td>
            <td>{v.live ? <span className="chip ok">live</span> : canEdit && pick !== v.id &&
              <button className="secondary" style={{ minHeight: 28, padding: "2px 8px", fontSize: 12 }} onClick={() => setPick(v.id)}>Go back to this</button>}
              {pick === v.id && (
                <form className="stack" onSubmit={(e) => { e.preventDefault(); use(v.id); }}>
                  <input type="text" aria-label="Why" placeholder="Why" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} required />
                  <div className="toolbar">
                    <button type="submit" disabled={busy || !note.trim()}>{busy ? "Working…" : "Make it live"}</button>
                    <button type="button" className="secondary" onClick={() => setPick(null)}>Cancel</button>
                  </div>
                </form>)}</td></tr>))}</tbody>
      </table></div>
      {msg && <p className="pos" role="status">{msg}</p>}
      {err && <p className="error" role="alert">{err}</p>}
    </Card>
  );
}
