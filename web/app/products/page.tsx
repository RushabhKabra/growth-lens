"use client";
import { useEffect, useState } from "react";
import { Card, PageHead, Status } from "@/components/ui";
import { postJSON, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";

type Tag = { name: string; description: string; starter: boolean; products: number; our_products: number };
type Product = { upc: string; description: string; brand: string; segment: string; is_ours: boolean; is_private_label: boolean; tags: string[] };
type Data = { attributes: Tag[]; products: Product[]; updated_at: string | null; updated_by: string | null };

export default function ProductsPage() {
  const canEdit = useCanEdit();
  const first = useApi<Data>("/api/attributes");
  const [data, setData] = useState<Data | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const [onlyOurs, setOnlyOurs] = useState(false);
  // A change made while the first load is still running has the newer list, so don't overwrite it.
  useEffect(() => { if (first.data) setData((d) => d ?? first.data); }, [first.data]);

  async function act(path: string, body: unknown) {
    setBusy(true); setErr(null);
    try { setData(await postJSON<Data>(path, body)); return true; }
    catch (e) { setErr(String((e as Error).message ?? e)); return false; }
    finally { setBusy(false); }
  }

  const tags = data?.attributes ?? [];
  const products = (data?.products ?? []).filter((p) => !onlyOurs || p.is_ours);
  return (
    <>
      <PageHead title="Products and tags"
                lede="Tag products with your own labels, such as better-for-you or new this year. Every tag becomes a filter on Sales, Market share, Forecast, Availability, Assortment review and Trade spend, and Sales can break down by tag." />
      <Status loading={first.loading} error={first.error} />
      {err && <p className="error" role="alert">{err}</p>}
      <div className="grid g3">
        <Card title="Tags" className={canEdit === false ? "span3" : "span2"}
              note={data?.updated_at
                ? `Last changed ${data.updated_at.replace("T", " ").slice(0, 16)}${data.updated_by && /[a-z]/i.test(data.updated_by) && !data.updated_by.includes(":") ? ` by ${data.updated_by}` : ""}.`
                : `Starter tags, built from segments.${canEdit ? " Change or delete them freely." : ""}`}>
          <div className="table-wrap">
            <table data-testid="tag-list">
              <thead><tr><th>Tag</th><th>What it means</th><th className="n">Products</th><th className="n">Ours</th>{canEdit && <th></th>}</tr></thead>
              <tbody>
                {tags.map((t) => (
                  <tr key={t.name}>
                    <td><strong>{t.name}</strong>{t.starter && <> <span className="chip">starter</span></>}</td>
                    <td className="small">{t.description}</td>
                    <td className="n">{t.products}</td><td className="n">{t.our_products}</td>
                    {canEdit && <td><button className="secondary" disabled={busy} aria-label={`Delete tag ${t.name}`}
                                onClick={() => confirm(`Delete the tag "${t.name}"? Products keep their other tags.`) && act("/api/attributes/delete", { name: t.name })}>
                      Delete</button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        {canEdit !== false && <Card title="New tag">
          <form onSubmit={async (e) => { e.preventDefault(); if (await act("/api/attributes/create", { name, description: desc })) { setName(""); setDesc(""); } }}>
            <label className="field" style={{ display: "block", marginBottom: 10 }}>Name
              <input type="text" value={name} maxLength={40} required onChange={(e) => setName(e.target.value)} placeholder="New this year" style={{ width: "100%" }} />
            </label>
            <label className="field" style={{ display: "block", marginBottom: 10 }}>What it means (optional)
              <input type="text" value={desc} maxLength={200} onChange={(e) => setDesc(e.target.value)} style={{ width: "100%" }} />
            </label>
            <button type="submit" disabled={busy || !canEdit || !name.trim()}>Add tag</button>
          </form>
          <p className="small muted" style={{ marginTop: 10 }}>Then tick the products that carry it below.</p>
        </Card>}
        <Card title="Which products carry each tag" className="span3">
          <label className="small" style={{ display: "inline-flex", gap: 6, alignItems: "center", marginBottom: 10 }}>
            <input type="checkbox" checked={onlyOurs} onChange={(e) => setOnlyOurs(e.target.checked)} /> Our products only
          </label>
          <div className="table-wrap">
            <table data-testid="tag-grid">
              <thead><tr><th>Product</th><th>Brand</th><th>Segment</th>{tags.map((t) => <th key={t.name} style={{ textAlign: "center" }}>{t.name}</th>)}</tr></thead>
              <tbody>
                {products.map((p) => (
                  <tr key={p.upc}>
                    <td>{p.description}{p.is_ours && <> <span className="chip ok">ours</span></>}</td>
                    <td>{p.brand}</td><td>{p.segment}</td>
                    {tags.map((t) => {
                      const on = p.tags.includes(t.name);
                      return (
                        <td key={t.name} style={{ textAlign: "center" }}>
                          <input type="checkbox" checked={on} disabled={busy || !canEdit} aria-label={`${t.name}: ${p.description}`}
                                 onChange={() => act("/api/attributes/assign", { name: t.name, upcs: [p.upc], on: !on })} />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}
