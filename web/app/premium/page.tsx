"use client";
import { Card, PageHead, Status } from "@/components/ui";
import { useApi } from "@/lib/api";
import { money, pct } from "@/lib/format";

type Data = { brand: string; segments: { segment: string; l52: number; yoy: number | null }[]; acv_by_region: Record<string, string | number>[]; regions: string[] };

export default function PremiumPage() {
  const { data, loading, error } = useApi<Data>("/api/premium");
  return (
    <>
      <PageHead title="Premium"
                lede={`${data ? `Premium first: ${data.brand}, our` : "Our"} premium brand, by segment: like-for-like sales growth over the latest 52 weeks, and how widely each segment is stocked by region (%ACV, latest 13 weeks).`} />
      <Status loading={loading} error={error} />
      {data && (
        <div className="grid g2">
          <Card title="Sales growth, latest 52 vs prior 52 weeks" note="Like-for-like: market-weeks present in both years only.">
            <div className="table-wrap"><table data-testid="premium-growth"><thead><tr><th>Segment</th><th className="n">Sales, L52</th><th className="n">Growth</th></tr></thead>
              <tbody>{data.segments.map((s) => (<tr key={s.segment}><td>{s.segment}</td><td className="n">{money(s.l52)}</td><td className={`n ${(s.yoy ?? 0) >= 0 ? "pos" : "neg"}`}>{pct(s.yoy)}</td></tr>))}</tbody></table></div>
          </Card>
          <Card title="How widely is it stocked? (%ACV)" note="Low %ACV where the segment is growing = the listing ask. The ranked list with dollars is on 'Where can we grow?'.">
            <div className="table-wrap"><table><thead><tr><th>Segment</th>{data.regions.map((r) => <th key={r} className="n">{r}</th>)}</tr></thead>
              <tbody>{data.acv_by_region.map((row) => (<tr key={String(row.segment)}><td>{row.segment}</td>
                {data.regions.map((r) => <td key={r} className="n">{typeof row[r] === "number" ? (row[r] as number).toFixed(0) : "–"}</td>)}</tr>))}</tbody></table></div>
          </Card>
        </div>
      )}
      <p style={{ marginTop: 12 }}><a href="/opportunities">The ranked listing gaps, in year-1 net margin →</a></p>
    </>
  );
}
