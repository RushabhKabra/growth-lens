"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { sectionFor } from "@/components/Nav";
import { NEEDS_DATA, useApi } from "@/lib/api";
import { useCompany } from "@/lib/company";
import { tone } from "@/lib/format";

export function PageHead({ title, lede, children }: { title: string; lede?: ReactNode; children?: ReactNode }) {
  const section = sectionFor(usePathname());
  return (
    <div className="page-head">
      <div>
        {section && section !== "Workspace" && <div className="crumb">{section}</div>}
        <h1>{title}</h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {children && <div className="toolbar">{children}</div>}
    </div>
  );
}

export function Card({ title, note, children, className = "" }: { title?: string; note?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title && <h2>{title}</h2>}
      {children}
      {note && <p className="note">{note}</p>}
    </section>
  );
}

export function Kpi({ label, value, delta, deltaValue, testId }: { label: string; value: string; delta?: string; deltaValue?: number | null; testId?: string }) {
  return (
    <div className="card kpi" data-testid={testId}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {delta && <div className={`delta ${tone(deltaValue)}`}>{delta}</div>}
    </div>
  );
}

export function Select({ label, value, options, labels, onChange }: { label: string; value: string; options: string[]; labels?: Record<string, string>; onChange: (v: string) => void }) {
  return (
    <label className="field">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o} value={o}>{labels?.[o] ?? o.replace("|", ": ")}</option>
        ))}
      </select>
    </label>
  );
}

/** Product tag picker (Products and tags page): "All" or one tag. */
export function TagSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const f = useApi<{ attributes: string[] }>("/api/filters");
  return <Select label="Product tag" value={value} options={["All", ...(f.data?.attributes ?? [])]} onChange={onChange} />;
}

export function Status({ loading, error }: { loading: boolean; error: string | null }) {
  if (error?.startsWith(NEEDS_DATA)) {
    return (
      <div className="card needs-data" role="status" data-testid="needs-data" style={{ marginBottom: 16 }}>
        <p>{error.slice(NEEDS_DATA.length)}.</p>
        <Link className="link-more" href="/hub">Sources and mapping →</Link>
      </div>
    );
  }
  if (error) return <p className="error" role="alert">Could not load: {error}. Is the API running (make dev)?</p>;
  if (loading) return <p className="muted" aria-live="polite">Loading…</p>;
  return null;
}

/** For pages that ask for nothing until a brand or retailer is picked: with no data there is nothing to pick. */
export function EmptyNote() {
  return useCompany(true)?.empty ? <Status loading={false} error={`${NEEDS_DATA}No data is loaded yet. Start on Sources and mapping`} /> : null;
}

export function Severity({ level }: { level: string }) {
  return <span className={`sev ${level}`}>{level}</span>;
}

export function Legend({ items }: { items: { name: string; colour: string }[] }) {
  return (
    <div className="legend" aria-hidden="true">
      {items.map((i) => (
        <span key={i.name}><i style={{ background: i.colour }} />{i.name}</span>
      ))}
    </div>
  );
}
