"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import DatasetForm, { type Look } from "@/components/DatasetForm";
import ForecastChart, { type Ahead } from "@/components/ForecastChart";
import { Card, Kpi, PageHead, Select, Status } from "@/components/ui";
import { postJSON, qs, upload, useApi } from "@/lib/api";
import { useCanEdit } from "@/lib/me";
import { AXIS, C, num, pct, tone } from "@/lib/format";

type Measure = "sales" | "units" | "price";
type Meta = {
  id: string; name: string; rows: number; used: number; files: string[]; first: string | null; last: string | null; loaded_at: string; currency: string;
  left_out: { rows: number; text: string }[]; notes: string[]; parts?: Part[]; measures: Measure[]; dims: string[]; counts: Record<string, number>;
};
type Part = { part: number; files: string[]; by: string; at: string; replaces: boolean; rows: number; first: string | null; last: string | null };
type More = {
  upload_id: string; filename: string; usable: number; first: string | null; last: string | null; have_first: string | null; have_last: string | null;
  overlap: { days: number; rows: number } | null; suggest: "add" | "replace"; stranger: boolean;
};
type List = { datasets: Meta[]; uploads: boolean; max_mb: number; fields: Record<string, string>; sure: number };
type Total = { value: number | null; now: number | null; was: number | null; change: number | null };
type Row = { name: string; value: number | null; share?: number | null; change: number | null; adds?: number | null; sale_share?: number | null };
type Guess = {
  total: { value: number; low: number; high: number; year_ago: number; change: number };
  backtest: { origins: number; total_error: number; naive_total_error: number };
};
type Outlook = { n: number; one: string; tested: number; history: { period: string; value: number | null }[]; next: Ahead[] } & Guess;
type View = {
  dataset: Meta; measure: Measure; by: string; one: string; partial: string[]; gaps: number;
  compare: { label: string; against: string; seasonal: boolean; left_out: number } | null;
  totals: Partial<Record<Measure, Total>>; trend: { period: string; value: number | null; partial: boolean }[]; breakdown: Row[];
  forecast: Outlook | null;
  forecasts: ({ name: string; why?: string } & Partial<Outlook>)[];
  few: { products: number; few: number; measure: Measure } | null;
  drivers: { was: number; price: number; volume: number; new: number; gone: number; now: number } | null;
  promotions: { share: number | null; depth: number | null; lift: number | null; lift_why: string | null; by: { name: string; share: number; depth: number | null }[] } | null;
  reach: { stores: number; measure: Measure; everywhere: number; products: number; left_out: number; gaps: { name: string; stores: number; value: number; per_store: number }[] } | null;
  weekdays: { name: string; value: number | null }[]; unusual: { period: string; value: number; usual: number; gap: number }[];
  choices: Record<string, string[]>; missing: { name: string; why: string }[];
};

const LABEL: Record<Measure, string> = { sales: "Sales", units: "Units", price: "Average price" };
const DIM: Record<string, string> = { product: "Product", brand: "Brand", category: "Category", store: "Store or retailer", region: "Region" };
const EVERYTHING = { "": "Everything", ...Object.fromEntries(Object.entries(DIM).map(([k, l]) => [k, `One ${l.toLowerCase()}`])) };
const change = (x?: number | null, digits = 1) => (x && x > 9.995 ? "over 1,000%" : pct(x, digits));
const plural = (n: number, one: string) => `${num(n)} ${one}${n === 1 ? "" : "s"}`;

/** 1,234,567 -> 1.23M. Money carries the file's own currency, or none. */
function show(x: number | null | undefined, m: Measure, currency: string): string {
  if (x === null || x === undefined) return "–";
  const sign = x < 0 ? "−" : "", a = Math.abs(x), c = m === "units" ? "" : currency;
  if (m === "price") return `${sign}${c}${a.toFixed(2)}`;
  if (a >= 1e9) return `${sign}${c}${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${sign}${c}${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${sign}${c}${Number((a / 1e3).toFixed(a < 1e5 ? 1 : 0))}K`;
  return `${sign}${c}${num(a, a < 100 ? 2 : 0)}`;
}

export default function DatasetsPage() {
  const canEdit = useCanEdit();
  const [nonce, setNonce] = useState(0);
  const list = useApi<List>(`/api/datasets?n=${nonce}`);
  const [picked, setPicked] = useState("");
  const [look, setLook] = useState<Look | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const all = list.data?.datasets ?? [];
  const current = all.find((d) => d.id === picked) ?? all[0];

  const choose = async (file: File, maxMb: number) => {
    setErr(null); setBusy(true);
    try {
      if (file.size > maxMb * 1024 * 1024) throw new Error(`This file is larger than ${maxMb} MB. Load it from the terminal instead: make dataset FILE=path NAME="its name"`);
      setLook(await upload<Look>("/api/datasets/look", file));
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHead title="Your datasets" lede="Load any sales or price file. Growth Lens works out the columns, you check them, and it shows every analysis the data allows. Each dataset stands alone and never changes the other pages.">
        {current && !look && <Select label="Dataset" value={current.id} options={all.map((d) => d.id)} labels={Object.fromEntries(all.map((d) => [d.id, d.name]))} onChange={setPicked} />}
      </PageHead>
      <Status loading={list.loading && !list.data} error={list.error} />
      {list.data && (
        <div className="stack">
          {!list.data.uploads ? <Card title="Add a file"><p data-testid="uploads-off">Loading files is switched off in the online demo. Run Growth Lens on your own computer to load yours.</p></Card>
            : canEdit === false ? <Card title="Add a file"><p>Only an analyst or admin can load files.</p></Card>
            : canEdit && !look && <Card title="Add a file" note={`CSV, Excel or Parquet, up to ${list.data.max_mb} MB. It needs one column of numbers: units sold, sales value or a price. Dates, products, brands, stores and regions are used when they are there.`}>
              <label className="field">Choose a file
                <input type="file" accept=".csv,.tsv,.txt,.xlsx,.parquet" disabled={busy} data-testid="dataset-file"
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) choose(f, list.data!.max_mb); }} /></label>
              {busy && <p className="muted" role="status">Reading the file…</p>}
              {err && <p className="error" role="alert">{err}</p>}
            </Card>}
          {look && <DatasetForm key={look.upload_id} look={look} fields={list.data.fields} sure={list.data.sure} onCancel={() => setLook(null)}
            onDone={(id) => { setLook(null); setPicked(id); setNonce((n) => n + 1); }} />}
          {!look && current && <Dataset key={current.id} meta={current} maxMb={list.data.max_mb} canEdit={!!canEdit && list.data.uploads} onChanged={() => setNonce((n) => n + 1)} onRemoved={() => { setPicked(""); setNonce((n) => n + 1); }} />}
          {!look && !current && list.data.uploads && <p className="muted" data-testid="no-datasets">No datasets yet.</p>}
        </div>
      )}
    </>
  );
}

function Dataset({ meta, maxMb, canEdit, onChanged, onRemoved }: { meta: Meta; maxMb: number; canEdit: boolean; onChanged: () => void; onRemoved: () => void }) {
  const [measure, setMeasure] = useState<Measure>(meta.measures[0]);
  const [by, setBy] = useState(meta.dims.find((d) => d !== "product") ?? meta.dims[0] ?? "");
  const [only, setOnly] = useState("");
  const [value, setValue] = useState("");
  const [asking, setAsking] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const { data: v, loading, error } = useApi<View>(`/api/datasets/view?${qs({ id: meta.id, measure, by, ...(only && value ? { only, value } : {}), at: meta.loaded_at })}`);
  const f = (x: number | null | undefined, m: Measure = v?.measure ?? measure) => show(x, m, meta.currency);

  const remove = async () => {
    try { await postJSON("/api/datasets/remove", { id: meta.id }); onRemoved(); } catch (e) { setErr(String((e as Error).message)); }
  };

  return (
    <div data-testid="dataset" aria-busy={loading}>
      <div className="toolbar" style={{ marginBottom: 16 }}>
        <Select label="Measure" value={measure} options={meta.measures} labels={LABEL} onChange={(m) => setMeasure(m as Measure)} />
        {by && <Select label="Break down by" value={by} options={meta.dims} labels={DIM} onChange={setBy} />}
        {by && <Select label="Show" value={only} options={["", ...meta.dims]} labels={EVERYTHING} onChange={(d) => { setOnly(d); setValue(d ? v?.choices[d]?.[0] ?? "" : ""); }} />}
        {only && v && <Select label={DIM[only]} value={value} options={v.choices[only] ?? []} onChange={setValue} />}
        <a className="btn" href={`/api/datasets/report?${qs({ id: meta.id })}`} data-testid="dataset-report">Download report (PDF)</a>
        <Link className="link-more" href={`/ask?dataset=${meta.id}`} data-testid="dataset-ask">Ask about this file →</Link>
      </div>
      <Status loading={loading && !v} error={error} />
      {v && <Results v={v} f={f} />}
      {canEdit && <AddMore meta={meta} maxMb={maxMb} onChanged={onChanged} />}
      {canEdit && <div className="toolbar" style={{ marginTop: 16, alignItems: "center" }}>
        {asking ? <><span>Remove {meta.name} from Growth Lens? Your original file isn&apos;t touched.</span>
          <button onClick={remove} data-testid="dataset-remove-yes">Remove it</button><button className="secondary" onClick={() => setAsking(false)}>Keep it</button></>
          : <button className="secondary" onClick={() => setAsking(true)} data-testid="dataset-remove">Remove this dataset</button>}
        {err && <span className="error" role="alert">{err}</span>}
      </div>}
    </div>
  );
}

/** Newer files for a dataset that is already loaded: what they hold, then what to do with days that are there already. */
function AddMore({ meta, maxMb, onChanged }: { meta: Meta; maxMb: number; onChanged: () => void }) {
  const [found, setFound] = useState<More | null>(null);
  const [how, setHow] = useState<"add" | "replace">("add");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const parts = meta.parts ?? [], last = parts[parts.length - 1];
  const span = (a: string | null, b: string | null) => (a ? (a === b ? a : `${a} to ${b}`) : "no dates");

  const run = async (label: string, work: () => Promise<void>) => {
    setBusy(label); setErr(null);
    try { await work(); } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(""); }
  };
  const check = (file: File) => run("Reading the file…", async () => {
    setFound(null);
    if (file.size > maxMb * 1024 * 1024) throw new Error(`This file is larger than ${maxMb} MB. Add it from the terminal instead: make dataset-more FILE=path TO="${meta.name}"`);
    const m = await upload<More>(`/api/datasets/more/look?${qs({ id: meta.id })}`, file);
    setFound(m); setHow(m.suggest);
  });
  const add = () => run("Adding…", async () => {
    await postJSON("/api/datasets/more", { id: meta.id, upload_id: found!.upload_id, filename: found!.filename, how: found!.overlap ? how : "add" });
    setFound(null); onChanged();
  });
  const undo = () => run("Taking it out…", async () => { await postJSON("/api/datasets/undo", { id: meta.id }); setAsking(false); onChanged(); });

  if (!parts.length) return <div style={{ marginTop: 16 }}><Card title="Add newer data"><p data-testid="more-old">This dataset was loaded before files could be added to it. Load its file again as a new dataset, then you can add to that one.</p></Card></div>;
  return (
    <div style={{ marginTop: 16 }}>
      <Card title="Add newer data" note="Use a file with the same columns, such as next week's export. It is read the same way as the first one.">
        {!found && <label className="field">Choose a file to add to {meta.name}
          <input type="file" accept=".csv,.tsv,.txt,.xlsx,.parquet" disabled={!!busy} data-testid="more-file"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) check(f); }} /></label>}
        {found && <div data-testid="more-found">
          <p><strong>{found.filename}</strong> has {num(found.usable)} usable rows, {span(found.first, found.last)}. {meta.name} has {span(found.have_first, found.have_last)}.</p>
          {found.stranger && <p className="error">Almost nothing in this file is in {meta.name} already. Check that it&apos;s the right file.</p>}
          {found.overlap && <fieldset style={{ border: 0, padding: 0, margin: "10px 0" }}>
            <legend>{num(found.overlap.rows)} rows are already there for {found.first ? `the same ${found.overlap.days === 1 ? "day" : `${num(found.overlap.days)} days`} in the same shops` : "the same shops"}. What should happen to them?</legend>
            <label style={{ display: "block", marginTop: 6 }}><input type="radio" name="how" checked={how === "replace"} onChange={() => setHow("replace")} data-testid="more-replace" /> Replace them with this file{found.suggest === "replace" && " (suggested: it has the same products)"}</label>
            <label style={{ display: "block", marginTop: 6 }}><input type="radio" name="how" checked={how === "add"} onChange={() => setHow("add")} data-testid="more-add" /> Keep both and add them up{found.suggest === "add" && " (suggested: it has different products)"}</label>
          </fieldset>}
          <div className="toolbar"><button onClick={add} disabled={!!busy} data-testid="more-go">{busy || "Add to this dataset"}</button>
            <button className="secondary" onClick={() => setFound(null)} disabled={!!busy}>Cancel</button></div>
        </div>}
        {busy && !found && <p className="muted" role="status">{busy}</p>}
        {parts.length > 1 && <>
          <div className="table-wrap" style={{ marginTop: 12 }}><table data-testid="more-files">
            <thead><tr><th>File</th><th>Dates</th><th className="n">Rows</th><th>Added</th></tr></thead>
            <tbody>{parts.map((p) => <tr key={p.part}><td>{p.files.join(", ")}</td><td>{span(p.first, p.last)}</td><td className="n">{num(p.rows)}</td><td>{p.at.slice(0, 10)}{p.replaces && ", replaced earlier rows"}</td></tr>)}</tbody></table></div>
          {!found && <div className="toolbar" style={{ marginTop: 10, alignItems: "center" }}>
            {asking ? <><span>Take {last.files.join(", ")} out again?{last.replaces && " The rows it replaced come back."}</span>
              <button onClick={undo} disabled={!!busy} data-testid="more-undo-yes">Take it out</button><button className="secondary" onClick={() => setAsking(false)} disabled={!!busy}>Keep it</button></>
              : <button className="secondary" onClick={() => setAsking(true)} data-testid="more-undo">Undo the last file</button>}
          </div>}
        </>}
        {err && <p className="error" role="alert">{err}</p>}
      </Card>
    </div>
  );
}

function WholeForecast({ o, what, f }: { o: Outlook; what: string; f: (x: number) => string }) {
  return (
    <section className="card span2" data-testid="dataset-forecast">
      <ForecastText id="dataset-forecast" o={o} what={what} f={f} />
      <p className="muted small">It takes the same {o.one}s last year, moves them by the growth in the latest {o.n} {o.one}s, and softens the ups and downs. It doesn&apos;t know about planned promotions, price changes or holidays that move, such as Easter. The test only covers the latest {o.tested} {o.one}s, so other times of the year may go differently.</p>
    </section>
  );
}

function ForecastText({ id, o, what, f }: { id: string; o: Outlook; what: string; f: (x: number) => string }) {
  const { total: t, backtest: b } = o;
  const worse = b.total_error >= b.naive_total_error;
  const off = (x: number) => pct(x, 1, false);
  return (
    <>
      <ForecastChart testId={`${id}-chart`} title={`${what}: the next ${o.n} ${o.one}s`} history={o.history} next={o.next} one={o.one} show={f} />
      <p><strong>{f(t.value)}</strong> expected in total, likely between {f(t.low)} and {f(t.high)}. That is {pct(t.change)} on the same {o.one}s last year ({f(t.year_ago)}).</p>
      <p className={worse ? "neg" : ""} data-testid={`${id}-trust`}>Tested on {b.origins} past starting points, the {o.n}-{o.one} total was {off(b.total_error)} off on average. Repeating last year&apos;s figures was {off(b.naive_total_error)} off{worse ? ", so last year is the better guide here." : "."}</p>
    </>
  );
}

type Forecasted = View["forecasts"][number];
/** Column title, and what it sorts by. */
const COLUMNS: [string, (r: Forecasted) => string | number | undefined][] = [
  ["", (r) => r.name], ["Forecast", (r) => r.total?.value], ["Likely range", (r) => r.total?.low],
  ["vs last year", (r) => r.total?.change], ["Error", (r) => r.backtest?.total_error], ["\"Last year\" error", (r) => r.backtest?.naive_total_error]];

/** One forecast per product, store or other part: sort by any column, open a row for its own chart. */
function Forecasts({ v, one, f }: { v: View; one: Outlook; f: (x: number | null | undefined) => string }) {
  const [sort, setSort] = useState<{ col: number; down: boolean } | null>(null);          // null: largest first, as it arrives
  const [picked, setPicked] = useState("");
  const chart = useRef<HTMLDivElement>(null);
  useEffect(() => { if (picked) chart.current?.scrollIntoView({ block: "nearest" }); }, [picked]);
  const dim = DIM[v.by], open = v.forecasts.find((r) => r.name === picked && r.total);
  const rows = !sort ? v.forecasts : [...v.forecasts].sort((a, b) => {
    const [x, y] = [a, b].map(COLUMNS[sort.col][1]);
    if (x === undefined || y === undefined) return Number(x === undefined) - Number(y === undefined);        // no forecast: always last
    return (typeof x === "string" ? x.localeCompare(String(y), undefined, { numeric: true }) : x - Number(y)) * (sort.down ? -1 : 1);
  });
  return (
    <Card title={`Next ${one.n} ${one.one}s by ${dim.toLowerCase()}`} className="span2"
      note={`${v.dataset.counts[v.by] > v.forecasts.length ? `Showing the largest ${v.forecasts.length} of ${num(v.dataset.counts[v.by])}. ` : ""}The errors are how far off past ${one.n}-${one.one} totals were. Where the forecast's error is red, last year's figure was as close or closer. Each row is forecast on its own, so the rows may not add up exactly to the total above.`}>
      {open && <div ref={chart} data-testid="row-forecast" style={{ marginBottom: 16, scrollMarginTop: 12 }}>
        <ForecastText id="row-forecast" o={open as Outlook} what={open.name} f={f} />
        <button className="secondary" onClick={() => setPicked("")}>Close chart</button>
      </div>}
      <p className="muted small">Choose a row to see its chart, or a column title to sort.</p>
      <div className="table-wrap"><table data-testid="dataset-forecasts">
        <thead><tr>{COLUMNS.map(([title], i) => (
          <th key={title} className={i ? "n" : ""} aria-sort={sort?.col === i ? (sort.down ? "descending" : "ascending") : undefined}>
            <button className="sort" onClick={() => setSort({ col: i, down: sort?.col === i ? !sort.down : i > 0 })}>{title || dim}<span aria-hidden="true">{sort?.col === i ? (sort.down ? " ↓" : " ↑") : " ↕"}</span></button></th>))}</tr></thead>
        <tbody>{rows.map((r) => !r.total || !r.backtest
          ? <tr key={r.name}><td>{r.name}</td><td colSpan={5} className="muted small">No forecast: {r.why}.</td></tr>
          : <tr key={r.name} className={`clickable ${r === open ? "selected" : ""}`} tabIndex={0} aria-selected={r === open}
              onClick={() => setPicked(r.name)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setPicked(r.name); } }}>
              <td>{r.name}</td><td className="n">{f(r.total.value)}</td><td className="n muted">{f(r.total.low)} to {f(r.total.high)}</td>
              <td className={`n ${tone(r.total.change)}`}>{change(r.total.change)}</td>
              <td className={`n ${r.backtest.total_error < r.backtest.naive_total_error ? "" : "neg"}`}>{pct(r.backtest.total_error, 0, false)}</td>
              <td className="n muted">{pct(r.backtest.naive_total_error, 0, false)}</td></tr>)}</tbody>
      </table></div>
    </Card>
  );
}

function Results({ v, f }: { v: View; f: (x: number | null | undefined, m?: Measure) => string }) {
  const { dataset: meta, measure, compare } = v;
  const added = measure !== "price";                       // units and sales add up; prices only average
  const biggest = v.breakdown[0]?.value || 1;
  const about = [
    compare && !compare.seasonal && "There isn't a full year to compare with, so the season may explain part of a change.",
    compare && compare.left_out > 0 && `${plural(compare.left_out, v.one)} with missing data left out of both sides of the comparison.`,
    compare && !added && "Price changes compare the same products in the same places.",
    v.few && `${num(v.few.few)} of ${num(v.few.products)} products make 80% of ${LABEL[v.few.measure].toLowerCase()}.`,
  ].filter(Boolean).join(" ");
  return (
    <>
      <div className="kpis">
        {meta.measures.map((m) => <Kpi key={m} testId={`total-${m}`} label={m === "price" ? "Average price" : `Total ${LABEL[m].toLowerCase()}`} value={f(v.totals[m]?.value, m)}
          delta={compare && v.totals[m]?.change != null ? `${change(v.totals[m]!.change)} ${compare.label} vs ${compare.against}` : undefined} deltaValue={m === "price" ? null : v.totals[m]?.change} />)}
        <Kpi label="Rows used" value={num(meta.used)} delta={meta.first ? `${meta.first} to ${meta.last}` : "No dates in the file"} />
      </div>
      {about && <p className="muted small" style={{ marginTop: 10 }}>{about}</p>}

      <div className="grid g2" style={{ marginTop: 16 }}>
        {v.trend.length > 1 && <Card title={`${LABEL[measure]} by ${v.one}`} className="span2" note={[
          !added && "This average also moves when products come and go, so use the like-for-like change above to judge prices.",
          v.partial.length > 0 && `Days are missing in ${v.partial.join(", ")}.`, v.gaps > 0 && `${plural(v.gaps, v.one)} in between without complete data.`].filter(Boolean).join(" ") || undefined}>
          <div style={{ height: 280 }} data-testid="dataset-trend"><ResponsiveContainer>
            <LineChart data={v.trend} margin={{ top: 8, right: 8, left: 8 }}>
              <CartesianGrid stroke={C.line} vertical={false} />
              <XAxis dataKey="period" tick={AXIS} minTickGap={40} />
              <YAxis tick={AXIS} tickFormatter={(x) => f(x)} width={66} domain={added ? [0, "auto"] : ["auto", "auto"]} />
              <Tooltip formatter={(x: number) => f(x)} />
              <Line dataKey="value" name={LABEL[measure]} stroke={C.ours} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart></ResponsiveContainer></div>
        </Card>}

        {v.forecast && <WholeForecast o={v.forecast} what={LABEL[measure]} f={f} />}

        {v.forecast && v.forecasts.length > 0 && <Forecasts key={v.measure + v.by} v={v} one={v.forecast} f={f} />}

        {v.breakdown.length > 0 && <Card title={`${LABEL[measure]} by ${DIM[v.by].toLowerCase()}`} className="span2" note={[
          compare && `Figures are for the ${compare.label}.`, meta.counts[v.by] > v.breakdown.length && `Showing ${v.breakdown.length} of ${num(meta.counts[v.by])}.`,
          !added && "An average mixes different products and sizes, so the change says more than the level."].filter(Boolean).join(" ") || undefined}>
          <div className="table-wrap"><table data-testid="dataset-breakdown">
            <thead><tr><th>{DIM[v.by]}</th><th className="n">{LABEL[measure]}</th>{added && <th className="n">Share</th>}
              {compare && <th className="n">Change</th>}{compare && added && <th className="n">Adds to total</th>}{!added && v.promotions && <th className="n">On sale</th>}</tr></thead>
            <tbody>{v.breakdown.map((r) => (
              <tr key={r.name}><td>{r.name}{added && <div className="bar-track" aria-hidden="true"><div className="bar-fill" style={{ width: `${Math.max(0, (r.value ?? 0) / biggest) * 100}%`, background: C.ours2 }} /></div>}</td>
                <td className="n">{f(r.value)}</td>{added && <td className="n">{pct(r.share, 1, false)}</td>}
                {compare && <td className={`n ${added ? tone(r.change) : ""}`}>{r.change === null && added && r.value ? "New" : change(r.change)}</td>}
                {compare && added && <td className={`n ${tone(r.adds)}`}>{pct(r.adds, 2)}</td>}{!added && v.promotions && <td className="n">{pct(r.sale_share, 0, false)}</td>}</tr>))}</tbody>
          </table></div>
        </Card>}

        {v.drivers && compare && <Card title="What moved sales" note={`Price and volume are for products sold in both periods. The parts add up to the total change.${meta.dims.some((d) => d === "store" || d === "region")
          ? " Here a product has one average price across all places, so selling more of it where it is cheaper counts as a lower price. The average price at the top compares the same places, so the two can differ." : ""}`}>
          <table data-testid="dataset-drivers"><tbody>
            <tr><td>Sales, {compare.against}</td><td className="n">{f(v.drivers.was, "sales")}</td></tr>
            {([["Higher or lower prices", "price"], ["More or fewer units", "volume"], ["New products", "new"], ["Products no longer sold", "gone"]] as const).map(([l, k]) =>
              <tr key={k}><td>{l}</td><td className={`n ${tone(v.drivers![k])}`}>{v.drivers![k] > 0 ? "+" : ""}{f(v.drivers![k], "sales")}</td></tr>)}
            <tr><td><strong>Sales, {compare.label}</strong></td><td className="n"><strong>{f(v.drivers.now, "sales")}</strong></td></tr>
          </tbody></table>
        </Card>}

        {v.promotions && <Card title="Promotions" note={v.promotions.lift_why ?? "Units on promotion against the same product in the same place off promotion. Holidays and stock can explain part of it, so it isn't proof."}>
          <p data-testid="dataset-promo"><strong>{pct(v.promotions.share, 0, false)}</strong> of rows are on promotion{v.promotions.depth !== null && <>, at <strong>{pct(v.promotions.depth, 0, false)}</strong> off on average</>}.
            {v.promotions.lift !== null && <> They sell <strong>{pct(Math.abs(v.promotions.lift), 0, false)}</strong> {v.promotions.lift < 0 ? "less" : "more"} than off promotion.</>}</p>
          {v.promotions.by.length > 1 && <div className="table-wrap"><table>
            <thead><tr><th>{DIM[v.by]}</th><th className="n">On promotion</th><th className="n">Average discount</th></tr></thead>
            <tbody>{v.promotions.by.slice(0, 10).map((r) => <tr key={r.name}><td>{r.name}</td><td className="n">{pct(r.share, 0, false)}</td><td className="n">{pct(r.depth, 0, false)}</td></tr>)}</tbody></table></div>}
        </Card>}

        {v.reach && <Card title="Where products are sold" note={v.reach.gaps.length > 0 ? "Strong sellers that fewer than half the stores have. Some may be another chain's own brand." : undefined}>
          <p>{num(v.reach.everywhere)} of {num(v.reach.products)} products are in at least 90% of the {num(v.reach.stores)} stores.{v.reach.left_out > 0 && ` Not counted: ${plural(v.reach.left_out, "product")} sold in fewer than 5 stores.`}</p>
          {v.reach.gaps.length > 0 && <div className="table-wrap"><table>
            <thead><tr><th>Product</th><th className="n">Stores</th><th className="n">{LABEL[v.reach.measure]} per store</th></tr></thead>
            <tbody>{v.reach.gaps.map((r) => <tr key={r.name}><td>{r.name}</td><td className="n">{num(r.stores)}</td><td className="n">{f(r.per_store, v.reach!.measure)}</td></tr>)}</tbody></table></div>}
        </Card>}

        {v.weekdays.length > 0 && <Card title={`${LABEL[meta.measures[0]]} on an average day`} note={v.weekdays.some((d) => d.value === null) ? "A day of the week with almost no data is left empty." : undefined}>
          <div style={{ height: 220 }}><ResponsiveContainer>
            <BarChart data={v.weekdays.map((d) => ({ ...d, name: d.name.slice(0, 3) }))} margin={{ top: 8, right: 8, left: 8 }}>
              <CartesianGrid stroke={C.line} vertical={false} /><XAxis dataKey="name" tick={AXIS} />
              <YAxis tick={AXIS} width={66} tickFormatter={(x) => f(x, meta.measures[0])} /><Tooltip formatter={(x: number) => f(x, meta.measures[0])} />
              <Bar dataKey="value" name={LABEL[meta.measures[0]]} fill={C.ours} isAnimationActive={false} />
            </BarChart></ResponsiveContainer></div>
        </Card>}

        {v.unusual.length > 0 && <Card title={`Unusual ${v.one}s`} note="Far from the ones around them. Worth checking for a holiday, a promotion or a problem in the data.">
          <div className="table-wrap"><table><thead><tr><th>Date</th><th className="n">{LABEL[measure]}</th><th className="n">Usual</th><th className="n">Gap</th></tr></thead>
            <tbody>{v.unusual.map((u) => <tr key={u.period}><td>{u.period}</td><td className="n">{f(u.value)}</td><td className="n">{f(u.usual)}</td><td className={`n ${tone(u.gap)}`}>{pct(u.gap, 0)}</td></tr>)}</tbody></table></div>
        </Card>}

        <Card title="How the file was read">
          <p>{num(meta.used)} of {num(meta.rows)} rows used, from {meta.files.join(", ")}.</p>
          <ul className="list-clean" data-testid="dataset-notes">
            {meta.left_out.map((x) => <li key={x.text}>Left out: {num(x.rows)} rows that {x.text}.</li>)}
            {meta.notes.map((n) => <li key={n}>{n}</li>)}
            {meta.left_out.length + meta.notes.length === 0 && <li>Nothing was left out.</li>}
          </ul>
        </Card>
        {v.missing.length > 0 && <Card title="Not shown for this file">
          <ul className="list-clean" data-testid="dataset-missing">{v.missing.map((m) => <li key={m.name}><strong>{m.name}:</strong> {m.why}.</li>)}</ul>
        </Card>}
      </div>
    </>
  );
}
