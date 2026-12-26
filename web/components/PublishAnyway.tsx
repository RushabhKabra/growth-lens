"use client";
import { useState } from "react";

/** Shown when new numbers were built but look wrong: the reason, and a way to go ahead that leaves a note in the log. */
export default function PublishAnyway({ why, busy, onApprove, onLeave }: { why: string; busy: boolean; onApprove: (note: string) => void; onLeave: () => void }) {
  const [note, setNote] = useState("");
  return (
    <form className="card" role="alert" data-testid="held" style={{ marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); onApprove(note); }}>
      <p className="error">{why}</p>
      <p>If the new numbers are right, for example because the vendor restated its history, say so and publish them.</p>
      <div className="toolbar">
        <label className="field">Why they are right
          <input type="text" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} required /></label>
        <button type="submit" className="secondary" disabled={busy || !note.trim()}>{busy ? "Publishing…" : "Publish anyway"}</button>
        <button type="button" className="secondary" onClick={onLeave}>Keep the old numbers</button>
      </div>
    </form>
  );
}
