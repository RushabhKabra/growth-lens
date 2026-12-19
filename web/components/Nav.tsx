"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const GROUPS: { name: string; links: { href: string; label: string; tag?: string }[] }[] = [
  { name: "Start", links: [{ href: "/", label: "Overview" }] },
  {
    name: "Data",
    links: [
      { href: "/hub", label: "Data hub" },
      { href: "/quality", label: "Quality & reconciliation" },
    ],
  },
  {
    name: "Analysis",
    links: [
      { href: "/sales", label: "Sales performance" },
      { href: "/share", label: "Market share" },
      { href: "/pricing", label: "Pricing" },
      { href: "/promotions", label: "Promotions" },
      { href: "/panel", label: "Consumer panel", tag: "v2" },
      { href: "/opportunities", label: "Growth opportunities", tag: "v2" },
    ],
  },
  {
    name: "Output",
    links: [
      { href: "/reports", label: "Weekly report" },
      { href: "/ask", label: "Ask in plain English", tag: "v2" },
      { href: "/exports", label: "Power BI export", tag: "v2" },
    ],
  },
];

export default function Nav() {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="Main">
      <div className="brand">Growth Lens</div>
      <div className="sub">Maple Hearth Bakeries (fictional)</div>
      {GROUPS.map((g) => (
        <div key={g.name}>
          <div className="group">{g.name}</div>
          {g.links.map((l) => (
            <Link key={l.href} href={l.href} aria-current={path === l.href ? "page" : undefined}>
              {l.label}
              {l.tag && <span className="tag">{l.tag}</span>}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}
