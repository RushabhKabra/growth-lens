"use client";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Legend } from "@/components/ui";
import { AXIS, C } from "@/lib/format";

const BAND = "#dbe5ef";

export type Ahead = { period: string; value: number; low: number; high: number; year_ago: number | null };

/** What sold, then the forecast and the range it is likely to land in. */
export default function ForecastChart({ title, history, next, show, one = "week", testId }: {
  title: string; history: { period: string; value: number | null }[]; next: Ahead[]; show: (v: number) => string; one?: string; testId: string;
}) {
  const last = history[history.length - 1];
  const rows = [
    ...history.map((h) => ({ period: h.period, actual: h.value, ...(h === last && { forecast: h.value, band: [h.value, h.value] }) })),     // the lines meet at the latest actual
    ...next.map((f) => ({ period: f.period, forecast: f.value, band: [f.low, f.high], year_ago: f.year_ago }))];
  const before = `Same ${one} last year`;
  return (
    <>
      <div className="card-head">
        <h2>{title}</h2>
        <Legend items={[{ name: "Actual", colour: C.ours }, { name: "Forecast", colour: C.ours2 }, { name: "Likely range", colour: BAND }, { name: before, colour: C.comp2 }]} />
      </div>
      <div style={{ height: 300 }} data-testid={testId}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
            <CartesianGrid stroke={C.line} vertical={false} />
            <XAxis dataKey="period" tick={AXIS} minTickGap={40} />
            <YAxis tick={AXIS} tickFormatter={show} width={66} domain={["auto", "auto"]} />
            <Tooltip formatter={(v: number | [number, number]) => (Array.isArray(v) ? `${show(v[0])} to ${show(v[1])}` : show(v))} />
            <ReferenceLine x={last?.period} stroke={C.muted} strokeDasharray="2 3" />
            <Area dataKey="band" name="Likely range" stroke="none" fill={BAND} fillOpacity={0.9} isAnimationActive={false} />
            <Line dataKey="year_ago" name={before} stroke={C.comp2} dot={false} strokeWidth={1.5} isAnimationActive={false} />
            <Line dataKey="actual" name="Actual" stroke={C.ours} dot={false} strokeWidth={2.5} isAnimationActive={false} />
            <Line dataKey="forecast" name="Forecast" stroke={C.ours2} strokeDasharray="6 4" dot={false} strokeWidth={2.5} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
