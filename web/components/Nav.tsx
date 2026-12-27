"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useCompany } from "@/lib/company";
import type { Me } from "@/lib/me";

type NavItem = { href: string; label: string; count?: "alerts" | "issues"; needs?: "prices" };

/** The product's modules, grouped by job. PageHead reads this for its breadcrumb. */
export const GROUPS: { name: string; links: NavItem[] }[] = [
  { name: "Workspace", links: [
    { href: "/", label: "Home" },
    { href: "/ask", label: "Assistant" },
    { href: "/products", label: "Products and tags" },
    { href: "/datasets", label: "Your datasets" },
    { href: "/brand-prices", label: "Brand prices", needs: "prices" },      // shown once a price file is loaded
  ] },
  { name: "Monitor", links: [
    { href: "/alerts", label: "Alerts", count: "alerts" },
    { href: "/quality", label: "Data health", count: "issues" },
    { href: "/availability", label: "Availability" },
  ] },
  { name: "Performance", links: [
    { href: "/sales", label: "Sales" },
    { href: "/forecast", label: "Forecast" },
    { href: "/share", label: "Market share" },
    { href: "/stores", label: "Stores" },
    { href: "/pricing", label: "Pricing" },
    { href: "/panel", label: "Shoppers and switching" },
  ] },
  { name: "Promotions", links: [
    { href: "/promotions", label: "Performance" },
    { href: "/trade-spend", label: "Trade spend" },
    { href: "/planner", label: "Promotion planner" },
  ] },
  { name: "Growth", links: [
    { href: "/opportunities", label: "Distribution gaps" },
    { href: "/assortment", label: "Assortment review" },
    { href: "/premium", label: "Premium" },
    { href: "/calendar", label: "Holidays and weather" },
  ] },
  { name: "Share", links: [
    { href: "/reports", label: "Weekly report" },
    { href: "/talking-points", label: "Retailer talking points" },
    { href: "/exports", label: "Power BI and exports" },
    { href: "/hub", label: "Sources and mapping" },
  ] },
];

export function sectionFor(path: string): string | null {
  for (const g of GROUPS) if (g.links.some((l) => l.href === path)) return g.name;
  return null;
}

/** Who is signed in, with a sign-out button. Shows nothing when accounts are off (local use). */
function Account({ path }: { path: string }) {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    fetch("/api/auth/me", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then(setMe).catch(() => setMe(null));
  }, [path]);
  if (!me?.user) return null;
  async function signOut() {
    await fetch("/api/auth/logout", { method: "POST" });
    window.location.assign("/login");
  }
  return (
    <div className="account" data-testid="account">
      <div>{me.user} <span className="muted">({me.role})</span></div>
      <button type="button" onClick={signOut}>Sign out</button>
    </div>
  );
}

function Brand() {
  const co = useCompany(true);
  return (
    <Link href="/" className="brand" aria-label="Growth Lens home">
      <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
        <rect width="28" height="28" rx="7" fill="#2F5D8A" />
        <circle cx="13" cy="13" r="6" fill="none" stroke="#fff" strokeWidth="2.2" />
        <path d="M17.5 17.5 L22 22" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" />
      </svg>
      <span>
        <span className="brand-name" style={{ display: "block" }}>Growth Lens</span>
        <span className="sub">{co?.name ?? "\u00a0"}</span>
      </span>
    </Link>
  );
}

/** Firing alerts and open data issues, for the sidebar badges. Missing counts just hide the badge. */
function useCounts(path: string) {
  const [c, setC] = useState<{ alerts?: number; high?: number; issues?: number; prices?: boolean }>({});
  useEffect(() => {
    let live = true;
    Promise.all([
      fetch("/api/alerts", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch("/api/overview", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch("/api/datasets", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
    ]).then(([a, o, d]) => {
      if (!live) return;
      const firing = a?.alerts as { severity: string }[] | undefined;
      setC({ alerts: firing?.length, high: firing?.filter((x) => x.severity === "high").length, issues: o?.dq_total, prices: d?.brand_prices });
    });
    return () => { live = false; };
  }, [path]);
  return c;
}

export default function Nav() {
  const path = usePathname();
  const counts = useCounts(path);
  const [open, setOpen] = useState(false);          // phones only: the links are always visible on wide screens
  useEffect(() => setOpen(false), [path]);
  if (path === "/login") {
    return <nav className="nav" aria-label="Main"><Brand /></nav>;
  }
  return (
    <nav className="nav" aria-label="Main" onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      <div className="nav-bar">
        <Brand />
        <button type="button" className="menu-btn" aria-expanded={open} aria-controls="nav-links" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Menu"}
        </button>
      </div>
      <div id="nav-links" className={`nav-links ${open ? "open" : ""}`}>
      {GROUPS.map((g) => (
        <div key={g.name}>
          <div className="group">{g.name}</div>
          {g.links.filter((l) => !l.needs || counts[l.needs] || path === l.href).map((l) => {
            const n = l.count === "alerts" ? counts.alerts : l.count === "issues" ? counts.issues : undefined;
            const hot = l.count === "alerts" && (counts.high ?? 0) > 0;
            return (
              <Link key={l.href} href={l.href} className="item" aria-current={path === l.href ? "page" : undefined} onClick={() => setOpen(false)}>
                <span>{l.label}</span>
                {n ? <span className={`count ${hot ? "hot" : ""}`} aria-label={`${n} open`}>{n}</span> : null}
              </Link>
            );
          })}
        </div>
      ))}
      <Account path={path} />
      </div>
    </nav>
  );
}
