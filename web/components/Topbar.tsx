"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApi } from "@/lib/api";

type Feed = { label: string; status: string };

/** Search (opens the Assistant), the data week, and whether every feed arrived. */
export default function Topbar() {
  const path = usePathname();
  const o = useApi<{ latest_week: string }>("/api/overview");
  const q = useApi<{ feeds: Feed[] }>("/api/quality");
  if (path === "/login" || path === "/datasets" || path === "/brand-prices") return null;       // the week and the feeds are about the company, not a dataset
  const late = (q.data?.feeds ?? []).filter((f) => f.status !== "on time" && f.status !== "missing");
  return (
    <header className="topbar">
      <Link href="/ask" className="search" data-testid="topbar-search">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M11 11 L14.5 14.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
        Ask about sales, share, pricing or promotions…
      </Link>
      {o.data?.latest_week && <span className="pill" data-testid="topbar-week">Data to week ending {o.data.latest_week}</span>}
      {q.data && (
        <Link href="/quality" className={`pill ${late.length ? "warn" : "ok"}`} data-testid="topbar-feeds">
          <span className="dot" aria-hidden="true" />
          {late.length ? `${late.length} feed${late.length > 1 ? "s" : ""} late` : "All feeds on time"}
        </Link>
      )}
    </header>
  );
}
