"use client";
import { Card, PageHead, Status } from "@/components/ui";
import { useApi } from "@/lib/api";

type Banner = { banner: string; points: string[]; do_not_quote: string[] };

export default function TalkingPointsPage() {
  const { data, loading, error } = useApi<{ banners: Banner[]; note: string }>("/api/talking-points");
  return (
    <>
      <PageHead title="What do I say to each retailer?"
                lede="Plain sentences for a sales account manager, one card per retailer. No SQL, no statistics. Built from the same numbers as every other page." />
      <Status loading={loading} error={error} />
      <div className="grid g2" data-testid="talking-points">
        {data?.banners.map((b) => (
          <Card key={b.banner} title={b.banner}
                note={b.do_not_quote.length ? <><strong>Don&apos;t quote:</strong> {b.do_not_quote.join("; ")}</> : "Nothing from this retailer is on the don't-quote list this week."}>
            <ul>{b.points.map((p) => <li key={p} style={{ marginBottom: 6 }}>{p}</li>)}</ul>
          </Card>
        ))}
      </div>
      {data && <p className="small muted" style={{ marginTop: 12 }}>{data.note} The sales edition of the Monday report (PDF) carries the same sentences.</p>}
    </>
  );
}
