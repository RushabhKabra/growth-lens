export const money = (x?: number | null, digits = 1): string => {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  const a = Math.abs(x);
  const sign = x < 0 ? "−" : "";
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(digits + 1)}M`;
  if (a >= 1e4) return `${sign}$${(a / 1e3).toFixed(0)}K`;
  if (a >= 1e3) return `${sign}$${(a / 1e3).toFixed(1)}K`;
  return `${sign}$${a.toFixed(a >= 100 ? 0 : 2)}`;              // $79.40, $205, never $79.4
};
export const pct = (x?: number | null, digits = 1, sign = true): string => {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  const r = Number((x * 100).toFixed(digits)) || 0;           // what rounds to zero is 0.0%, never -0.0%
  return `${sign && r > 0 ? "+" : ""}${r.toFixed(digits)}%`;
};
export const pts = (x?: number | null): string => {
  if (x === null || x === undefined) return "–";
  const r = Math.abs(x) < 0.05 ? 0 : x;
  return `${r > 0 ? "+" : ""}${r.toFixed(1)} pts`;
};
export const num = (x?: number | null, digits = 0): string =>
  x === null || x === undefined ? "–" : x.toLocaleString("en-CA", { maximumFractionDigits: digits });
/** Red or green, or neither for what shows as zero: under 0.05% here, and pass 0.05 for points. */
export const tone = (x?: number | null, zero = 0.0005) => (x === null || x === undefined || Math.abs(x) < zero ? "" : x < 0 ? "neg" : "pos");

// Chart colours mirror the CSS tokens in app/globals.css (SVG attributes need literal values).
// Ours and private label carry meaning; everyone else stays quiet.
export const C = {
  ours: "#2f5d8a", ours2: "#6e93b8", pl: "#c2702e", comp1: "#8e99a1", comp2: "#b9c1c5",
  ink: "#15181c", muted: "#5d656b", line: "#e6e4de", pos: "#2e6b45", neg: "#b3261e",
};
export const AXIS = { fontSize: 12, fill: C.muted };
