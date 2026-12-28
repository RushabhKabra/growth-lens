"use client";
import { usePathname } from "next/navigation";
import { useCompany } from "@/lib/company";

/** The line under every page: made-up demo data, or whose confidential figures these are. */
export default function DataLabel() {
  const co = useCompany(true), path = usePathname();
  if (["/datasets", "/brand-prices"].includes(path)) {
    return <footer className="synthetic" role="note" data-testid="datasets-banner">Each dataset&apos;s figures come from the file it was loaded from.</footer>;
  }
  if (!co) return null;
  return (
    <footer className="synthetic" role="note" data-testid={co.demo ? "synthetic-banner" : "company-banner"}>
      {co.demo
        ? "Synthetic demo data. Sources are NielsenIQ-style, Numerator-style, retailer POS and shipment formats generated for this demo. No real company, brand, retailer or vendor data."
        : co.label}
      {path === "/ask" && " Answers about a file you loaded come from that file."}
    </footer>
  );
}
