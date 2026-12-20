export const money = (x?: number | null, digits = 1): string => {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  const a = Math.abs(x);
  const sign = x < 0 ? "−" : "";
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(digits + 1)}M`;
  if (a >= 1e4) return `${sign}$${(a / 1e3).toFixed(0)}K`;
  if (a >= 1e3) return `${sign}$${(a / 1e3).toFixed(1)}K`;
  return `${sign}$${a.toFixed(a >= 100 ? 0 : 2)}`;              // $79.40, $205, never $79.4
};
export const pct = (x?: number | null, digits = 1, sign = true): string =>
  x === null || x === undefined || Number.isNaN(x)
    ? "–"
    : `${sign && x > 0 ? "+" : ""}${(x * 100).toFixed(digits)}%`;
export const pts = (x?: number | null): string => {
  if (x === null || x === undefined) return "–";
  const r = Math.abs(x) < 0.05 ? 0 : x;
  return `${r > 0 ? "+" : ""}${r.toFixed(1)} pts`;
};
export const num = (x?: number | null, digits = 0): string =>
  x === null || x === undefined ? "–" : x.toLocaleString("en-CA", { maximumFractionDigits: digits });
export const tone = (x?: number | null) => (x === null || x === undefined ? "" : x < 0 ? "neg" : "pos");

// Chart colours mirror the CSS tokens in app/globals.css (SVG attributes need literal values).
// Ours and private label carry meaning; everyone else stays quiet.
export const C = {
  ours: "#b4532a", ours2: "#d98b4f", pl: "#2f6f8f", comp1: "#8f9a9f", comp2: "#b9c1c5",
  ink: "#1f2a30", muted: "#6b767c", line: "#e3ded6", pos: "#2c7a4b", neg: "#b23a2e",
};
export const BRAND_COLOUR: Record<string, string> = {
  "Maple Hearth": C.ours, Hearthstone: C.ours2, "Pantry Select": C.pl, Sunfield: C.comp1, "Prairie Oven": C.comp2,
};
export const colourFor = (brand: string) => BRAND_COLOUR[brand] ?? C.comp2;
export const AXIS = { fontSize: 12, fill: C.muted };
