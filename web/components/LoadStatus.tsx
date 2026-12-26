"use client";
import { useEffect, useRef } from "react";
import PublishAnyway from "@/components/PublishAnyway";
import type { useLoad } from "@/lib/load";

/** How far the current load is, or why it needs somebody. */
export default function LoadStatus({ loads }: { loads: ReturnType<typeof useLoad> }) {
  const { load: l, error, start, dismiss, busy } = loads;
  const box = useRef<HTMLDivElement>(null);
  const seen = l && `${l.id} ${l.status}`;
  useEffect(() => { if (seen) box.current?.scrollIntoView({ block: "center" }); }, [seen]);      // the button that started it may be far down the page
  if (!l) return error ? <p className="error" role="alert">{error}</p> : null;
  const what = l.kind === "file" ? `Loading ${l.file}` : "Rebuilding the numbers";
  if (l.status === "running") {
    const at = l.step ? l.steps.indexOf(l.step) : -1;
    return (
      <div ref={box} className="card" data-testid="load-progress" style={{ marginBottom: 16 }}>
        <p role="status"><strong>{what}.</strong> {at < 0 ? "Waiting to start…" : `Step ${at + 1} of ${l.steps.length}: ${l.step!.toLowerCase()}…`}</p>
        <progress aria-label={what} value={Math.max(at, 0)} max={l.steps.length} style={{ width: "100%" }} />
        <p className="muted small">{l.seconds} s so far.{l.usual_seconds ? ` The last one took ${Math.round(l.usual_seconds)} s.` : ""} Started by {l.who}. You can leave this page: it carries on, and every page shows the current numbers until it is done.</p>
        {error && <p className="error" role="alert">{error}</p>}
      </div>
    );
  }
  const about = `${what}, started by ${l.who} at ${l.started_at.replace("T", " ")}.`;
  return (
    <div ref={box}>
      {l.status === "held" ? <PublishAnyway why={`${about} ${l.error}`} busy={busy} onApprove={(note) => start("/api/loads/approve", { id: l.id, note })} onLeave={dismiss} />
        : <div className="card" role="alert" data-testid="load-failed" style={{ marginBottom: 16 }}>
            <p className="error">{about} {l.error}</p>
            <button className="secondary" onClick={dismiss}>Close</button>
          </div>}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
