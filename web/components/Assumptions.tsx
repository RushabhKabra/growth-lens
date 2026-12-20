"use client";
import { useEffect, useState } from "react";

export type Money = { trade_funded_pct: number; gross_margin_pct: number; retailer_margin_pct: number; promo_fixed_fee: number };

const FIELDS: { key: keyof Money; label: string; pct: boolean; step: number; max: number }[] = [
  { key: "trade_funded_pct", label: "Share of the discount we fund", pct: true, step: 5, max: 100 },
  { key: "gross_margin_pct", label: "Our gross margin", pct: true, step: 1, max: 90 },
  { key: "retailer_margin_pct", label: "Retailer margin", pct: true, step: 1, max: 60 },
  { key: "promo_fixed_fee", label: "Fee per event per market ($)", pct: false, step: 50, max: 20000 },
];

/** What-if inputs for the money assumptions (Council 3, finance). Empty = defaults from config.py. */
export function useAssumptions() {
  const [values, setValues] = useState<Partial<Money>>({});
  const query = Object.entries(values).filter(([, v]) => v !== undefined)
    .map(([k, v]) => `${k === "trade_funded_pct" ? "funded_pct" : k}=${v}`).join("&");
  return { values, setValues, query };
}

export function AssumptionsPanel({ defaults, values, setValues }: { defaults?: Money; values: Partial<Money>; setValues: (v: Partial<Money>) => void }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!defaults) return;
    const d: Record<string, string> = {};
    for (const f of FIELDS) {
      const v = values[f.key] ?? defaults[f.key];
      d[f.key] = f.pct ? String(Math.round(v * 100)) : String(v);
    }
    setDraft(d);
  }, [defaults, values]);
  if (!defaults) return null;
  const changed = Object.keys(values).length > 0;
  return (
    <form className="toolbar" data-testid="assumptions" onSubmit={(e) => {
      e.preventDefault();
      const next: Partial<Money> = {};
      for (const f of FIELDS) {
        const n = Number(draft[f.key]);
        if (Number.isFinite(n)) {
          const v = f.pct ? n / 100 : n;
          if (Math.abs(v - defaults[f.key]) > 1e-9) next[f.key] = v;
        }
      }
      setValues(next);
    }}>
      {FIELDS.map((f) => (
        <label className="field" key={f.key}>{f.label}
          <input type="number" min={0} max={f.max} step={f.step} style={{ width: 130 }} value={draft[f.key] ?? ""}
                 aria-label={f.label} data-testid={`a-${f.key}`}
                 onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
        </label>
      ))}
      <button type="submit">Recalculate</button>
      {changed && <button type="button" className="secondary" onClick={() => setValues({})}>Back to defaults</button>}
      <span className="small muted">{changed ? "What-if: not the defaults in config.py." : "Defaults from growthlens/config.py."}</span>
    </form>
  );
}
