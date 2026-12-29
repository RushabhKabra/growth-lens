"use client";
import { useState } from "react";
import { Card, PageHead, Status } from "@/components/ui";
import { call, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";

type Banner = { banner: string; points: string[]; do_not_quote: string[] };

/** Building takes about 10 seconds on the free host, so the button says so instead of looking dead. */
function DeckButton({ banner }: { banner: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const build = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await call(`/api/deck?banner=${encodeURIComponent(banner)}`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "The deck could not be built");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await r.blob());
      a.download = r.headers.get("content-disposition")?.match(/filename="(.+?)"/)?.[1] ?? "buyer-deck.pptx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <button className="secondary" data-testid="deck-download" onClick={build} disabled={busy}>{busy ? "Building the deck…" : "Download buyer deck (.pptx)"}</button>
      <span className="small muted" style={{ marginLeft: 10 }} role="status">{busy ? "This takes about 10 seconds." : "9 slides, opens in Keynote. Buyer-safe numbers only."}</span>
      {err && <p className="error" role="alert">{err}</p>}
    </>
  );
}

export default function TalkingPointsPage() {
  const canEdit = useCanEdit();
  const { data, loading, error } = useApi<{ banners: Banner[]; note: string }>("/api/talking-points");
  return (
    <>
      <PageHead title="Retailer talking points"
                lede="Plain sentences for a sales account manager, one card per retailer. No SQL, no statistics. Built from the same numbers as every other page." />
      <Status loading={loading} error={error} />
      <div className="grid g2" data-testid="talking-points">
        {data?.banners.map((b) => (
          <Card key={b.banner} title={b.banner}
                note={b.do_not_quote.length ? <><strong>Don&apos;t quote:</strong> {b.do_not_quote.join("; ")}</> : "Nothing from this retailer is on the don't-quote list this week."}>
            <ul>{b.points.map((p) => <li key={p} style={{ marginBottom: 6 }}>{p}</li>)}</ul>
            {canEdit && <div style={{ marginTop: 12 }}>
              <DeckButton banner={b.banner} />
            </div>}
          </Card>
        ))}
      </div>
      {data && <p className="small muted" style={{ marginTop: 12 }}>{data.note} The sales edition of the Monday report (PDF) carries the same sentences.</p>}
    </>
  );
}
