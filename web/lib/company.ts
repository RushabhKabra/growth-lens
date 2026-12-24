"use client";
import { useApi } from "@/lib/api";
import { C } from "@/lib/format";

/** Whose data this is, from /api/filters (growthlens/company.py). Pages take names and starting points from here. */
export type Company = {
  name: string; demo: boolean; label: string; empty?: boolean;           // empty: no data loaded yet, only the first four are set
  our_brands: string[]; private_label_brands: string[]; competitors: string[]; premium_brand: string | null;
  next_year: number; missing: string[];
  start: { price: string[]; promo: string[]; banner: string; region: string; segment: string; stream: string[] };
};

/** null while loading, and when nothing is loaded yet unless `whenEmpty`. */
export function useCompany(whenEmpty = false): Company | null {
  const c = useApi<{ company: Company }>("/api/filters").data?.company ?? null;
  return c?.empty && !whenEmpty ? null : c;
}

/** Our lead brand and private label stand out; the rest stay quiet. */
export const colourFor = (brand: string, co: Company | null): string => {
  const ours = co?.our_brands.indexOf(brand) ?? -1;
  if (ours >= 0) return ours === 0 ? C.ours : C.ours2;
  if (co?.private_label_brands.includes(brand)) return C.pl;
  return co?.competitors[0] === brand ? C.comp1 : C.comp2;
};
export const isLead = (brand: string, co: Company | null): boolean =>
  brand === co?.our_brands[0] || !!co?.private_label_brands.includes(brand);

/** A chart can't show every brand of a real market: ours, private label, then the biggest competitors. */
export const chartBrands = (brands: string[], co: Company | null, most = 8): string[] => {
  if (brands.length <= most) return brands;
  const first = [...(co?.our_brands ?? []), ...(co?.private_label_brands ?? []), ...(co?.competitors ?? [])];
  const keep = new Set(first.filter((b) => brands.includes(b)).slice(0, most));
  return brands.filter((b) => keep.has(b));
};

/** "Acme English Muffins 6 pk" -> "English Muffins 6 pk" */
export const withoutBrand = (description: string, co: Company | null): string => {
  const b = [...(co?.our_brands ?? [])].sort((x, y) => y.length - x.length).find((x) => description.startsWith(`${x} `));
  return b ? description.slice(b.length + 1) : description;
};
