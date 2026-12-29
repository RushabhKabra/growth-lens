"use client";
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, PageHead, Select, Status } from "@/components/ui";
import { useApi } from "@/lib/api";
import { useCompany } from "@/lib/company";
import { AXIS, C } from "@/lib/format";

type Cal = { region: string; year: number; segments: string[]; regions: string[]; years: number[]; note: string;
  weeks: { week_ending: string; holidays: string; label: string; dates: string; kind: string; effects: Record<string, number>; tip: string; source: string }[] };
type Drivers = { segment: string; segments: string[]; method: string; n_weeks: number;
  season: { week_ending: string; index: number }[];
  holidays: { group: string; label: string; multiplier: number; low: number; high: number; m5_prior: number; source: string }[];
  weather_per_degree: { effect: number; low: number; high: number; note: string } };
type Wx = { source: string; synthetic: boolean; latest_week: string; segment: string; per_degree: { effect: number };
  recent: { region: string; week_ending: string; temp_c: number; temp_normal_c: number; temp_anomaly_c: number; effect: number }[];
  forecast: { available: boolean; reason?: string; source?: string; weeks?: { region: string; week_ending: string; temp_c: number; temp_normal_c: number; temp_anomaly_c: number; effect: number }[] } };

const pc = (x: number, d = 0) => { const s = Math.abs(x * 100).toFixed(d); return `${Number(s) === 0 ? "" : x > 0 ? "+" : "−"}${s}%`; };
const tint = (x: number) => (x >= 0.08 ? "pos" : x <= -0.06 ? "neg" : "muted");

export default function CalendarPage() {
  const co = useCompany();
  const [chosenRegion, setRegion] = useState<string | null>(null);
  const [chosenYear, setYear] = useState<string | null>(null);
  const [chosenSegment, setSegment] = useState<string | null>(null);
  const region = chosenRegion ?? co?.start.region ?? "";
  const year = chosenYear ?? (co ? String(co.next_year) : "");
  const segment = chosenSegment ?? co?.start.segment ?? "";
  const cal = useApi<Cal>(!region ? null : `/api/calendar?region=${encodeURIComponent(region)}&year=${year}`);
  const drv = useApi<Drivers>(!segment ? null : `/api/drivers?segment=${encodeURIComponent(segment)}`);
  const wx = useApi<Wx>("/api/weather");
  const latest = wx.data?.recent.filter((r) => r.week_ending.startsWith(wx.data!.latest_week));
  return (
    <>
      <PageHead title="Holidays and weather"
                lede="A planning calendar for any year to 2035, what our own sales say each holiday and each degree of weather is worth, and this week's weather against normal." />
      <div className="toolbar">
        <Select label="Region" value={region} options={cal.data?.regions ?? [region]} onChange={setRegion} />
        <Select label="Year" value={year} options={cal.data?.years.map(String) ?? [year]} onChange={setYear} />
      </div>
      <Status loading={cal.loading} error={cal.error} />
      {cal.data && (
        <Card title={`Holiday weeks to plan for, ${region} ${year}`} note={cal.data.note}>
          <div className="table-wrap">
            <table data-testid="planning-calendar">
              <thead><tr><th>Week ending</th><th>Holiday</th>{cal.data.segments.map((s) => <th key={s} className="n" style={{ whiteSpace: "normal", minWidth: 64 }}>{s}</th>)}</tr></thead>
              <tbody>{cal.data.weeks.map((w) => (
                <tr key={w.week_ending + w.label}>
                  <td style={{ whiteSpace: "nowrap" }}>{w.week_ending}</td>
                  <td style={{ minWidth: 240 }}>{w.holidays}<div className="small muted">{w.dates}{w.kind === "retail event" ? " · retail event" : ""}</div>
                    <div className="small">{w.tip}</div></td>
                  {cal.data!.segments.map((s) => <td key={s} className={`n ${tint(w.effects[s])}`}>{pc(w.effects[s])}</td>)}
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
      )}
      <div style={{ height: 16 }} />
      <div className="grid g2">
        <Card title="What moves this segment when nothing is on promo"
              note={drv.data ? <>{drv.data.method} {drv.data.n_weeks.toLocaleString()} clean item-market-weeks.</> : null}>
          <div className="toolbar"><Select label="Segment" value={segment} options={drv.data?.segments ?? [segment]} onChange={setSegment} /></div>
          <Status loading={drv.loading} error={drv.error} />
          {drv.data && (
            <>
              <p data-testid="weather-effect">Weather: <strong>{pc(drv.data.weather_per_degree.effect, 1)}</strong> per °C above normal in warm weeks
                <span className="muted small"> (range {pc(drv.data.weather_per_degree.low, 1)} to {pc(drv.data.weather_per_degree.high, 1)})</span></p>
              <div style={{ height: 180 }}>
                <ResponsiveContainer>
                  <LineChart data={drv.data.season} margin={{ top: 8, right: 8 }}>
                    <CartesianGrid stroke={C.line} vertical={false} />
                    <XAxis dataKey="week_ending" tick={AXIS} minTickGap={50} tickFormatter={(v: string) => v.slice(5)} />
                    <YAxis tick={AXIS} domain={["auto", "auto"]} tickFormatter={(v: number) => v.toFixed(2)} width={40} />
                    <ReferenceLine y={1} stroke={C.muted} strokeDasharray="3 3" />
                    <Tooltip formatter={(v: number) => `${v.toFixed(2)}× an average week`} />
                    <Line dataKey="index" stroke={C.ours} dot={false} isAnimationActive={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="small muted">Season alone, before holidays: 1.00 = an average week.</p>
              <div className="table-wrap"><table>
                <thead><tr><th>Holiday week</th><th className="n">Our sales</th><th className="n">95% range</th><th className="n">US food (M5)</th></tr></thead>
                <tbody>{drv.data.holidays.map((h) => (
                  <tr key={h.group}><td>{h.label}</td><td className={`n ${tint(h.multiplier - 1)}`}>{pc(h.multiplier - 1)}</td>
                    <td className="n small muted">{pc(h.low - 1)} to {pc(h.high - 1)}</td><td className="n small muted">{pc(h.m5_prior - 1)}</td></tr>))}</tbody>
              </table></div>
            </>
          )}
        </Card>
        <Card title="Weather against normal" note={wx.data ? <>Source: {wx.data.source}. {wx.data.segment} effect uses the fitted {pc(wx.data.per_degree.effect, 1)} per °C.</> : null}>
          <Status loading={wx.loading} error={wx.error} />
          {wx.data?.synthetic && <p className="error" data-testid="weather-synthetic">Synthetic stand-in weather: run <code>make weather</code> on a machine with internet to load real Open-Meteo history.</p>}
          {latest && (
            <div className="table-wrap"><table data-testid="weather-latest">
              <thead><tr><th>Region, week of {wx.data!.latest_week}</th><th className="n">Mean °C</th><th className="n">Normal</th><th className="n">vs normal</th><th className="n">{wx.data!.segment} effect</th></tr></thead>
              <tbody>{latest.map((r) => (
                <tr key={r.region}><td>{r.region}</td><td className="n">{r.temp_c.toFixed(1)}</td><td className="n">{r.temp_normal_c.toFixed(1)}</td>
                  <td className="n">{r.temp_anomaly_c >= 0 ? "+" : "−"}{Math.abs(r.temp_anomaly_c).toFixed(1)} °C</td>
                  <td className="n">{r.effect === 0 ? "– (cold season)" : pc(r.effect, 1)}</td></tr>))}</tbody>
            </table></div>
          )}
          <h3 style={{ fontSize: 15, marginTop: 16 }}>Next two weeks</h3>
          {wx.data && !wx.data.forecast.available && <p className="muted" data-testid="forecast-unavailable">{wx.data.forecast.reason} It loads live when the app runs on a machine that can reach api.open-meteo.com.</p>}
          {wx.data?.forecast.available && (
            <div className="table-wrap"><table data-testid="forecast">
              <thead><tr><th>Region</th><th>Week ending</th><th className="n">Forecast °C</th><th className="n">vs normal</th><th className="n">{wx.data!.segment} effect</th></tr></thead>
              <tbody>{wx.data.forecast.weeks!.map((r) => (
                <tr key={r.region + r.week_ending}><td>{r.region}</td><td>{r.week_ending.slice(0, 10)}</td><td className="n">{r.temp_c.toFixed(1)}</td>
                  <td className="n">{r.temp_anomaly_c >= 0 ? "+" : "−"}{Math.abs(r.temp_anomaly_c).toFixed(1)} °C</td>
                  <td className="n">{r.effect === 0 ? "–" : pc(r.effect, 1)}</td></tr>))}</tbody>
            </table></div>
          )}
        </Card>
      </div>
    </>
  );
}
