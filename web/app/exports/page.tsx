"use client";
import { useState } from "react";
import { Card, EmptyNote, PageHead } from "@/components/ui";
import { postJSON } from "@/lib/api";
import { useCanEdit } from "@/lib/me";
import { num } from "@/lib/format";

type Res = { folder: string; tables: Record<string, number> };

export default function ExportsPage() {
  const canEdit = useCanEdit();
  const [res, setRes] = useState<Res | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await postJSON<Res>("/api/powerbi")); } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHead title="Power BI and exports" lede="A star schema (3 dimensions, 4 facts) as Parquet and CSV, plus a DAX measures file, so the same model can live in Power BI.">
        {canEdit && <button onClick={run} disabled={busy} data-testid="pbi-run">{busy ? "Exporting…" : "Export star schema"}</button>}
      </PageHead>
      <EmptyNote />
      {err && <p className="error" role="alert">{err}</p>}
      <div className="grid g2">
        <Card title="Model" note="All relationships are many-to-one, single direction, from the facts to the dimensions.">
          <pre className="mono small" style={{ margin: 0 }}>{`DimProduct[UPC]        ◀── FactMarketSales, FactPOS, FactShipments
DimMarket[Market]      ◀── FactMarketSales, FactPOS, FactShipments
DimWeek[WeekEnding]    ◀── FactMarketSales, FactPOS, FactShipments
FactPanel              (brand x region x 4-week period, joins on Brand)`}</pre>
        </Card>
        <Card title="Files">
          {res ? (
            <>
              <p>Written to <span className="mono">{res.folder}/</span></p>
              <div className="table-wrap"><table data-testid="pbi-table"><thead><tr><th>Table</th><th className="n">Rows</th><th>Download</th></tr></thead>
                <tbody>{Object.entries(res.tables).map(([t, n]) => (
                  <tr key={t}><td>{t}</td><td className="n">{num(n)}</td><td><a href={`/api/files/${res.folder}/csv/${t}.csv`}>CSV</a> · <a href={`/api/files/${res.folder}/parquet/${t}.parquet`}>Parquet</a></td></tr>))}</tbody></table></div>
              <p style={{ marginTop: 10 }}><a className="btn secondary" href={`/api/files/${res.folder}/measures.dax`}>Download measures.dax</a></p>
            </>
          ) : <p className="muted">{canEdit === false ? "Only an analyst or admin can run the export." : "Run the export to create the files."} The connection guide is docs/POWERBI_GUIDE.md.</p>}
        </Card>
      </div>
    </>
  );
}
