"use client";
import { useCompany } from "@/lib/company";

/** The line under every page: made-up demo data, or whose confidential figures these are. */
export default function DataLabel() {
  const co = useCompany(true);
  if (!co) return null;
  return (
    <footer className="synthetic" role="note" data-testid={co.demo ? "synthetic-banner" : "company-banner"}>
      {co.demo
        ? "Synthetic demo data. Sources are NielsenIQ-style, Numerator-style, retailer POS and shipment formats generated for this demo. No real company, brand, retailer or vendor data."
        : co.label}
    </footer>
  );
}
