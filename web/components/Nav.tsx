"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const GROUPS: { name: string; links: { href: string; label: string }[] }[] = [
  {
    // The 5-minute demo runs top to bottom through this group (Council 1).
    name: "Demo path",
    links: [
      { href: "/", label: "This week's story" },
      { href: "/quality", label: "1. Why don't the numbers agree?" },
      { href: "/share", label: "2. Who is taking our share?" },
      { href: "/promotions", label: "3. Which promotions pay back?" },
      { href: "/premium", label: "4. Where do we grow?" },
      { href: "/reports", label: "5. Monday report" },
      { href: "/ask", label: "6. Ask a question (SQL shown)" },
    ],
  },
  {
    name: "Also built",
    links: [
      { href: "/sales", label: "How are we selling?" },
      { href: "/pricing", label: "Did the price increase hurt?" },
      { href: "/trade-spend", label: "What is trade spend buying?" },
      { href: "/planner", label: "What should we promote next year?" },
      { href: "/calendar", label: "When do holidays and weather move sales?" },
      { href: "/talking-points", label: "What do I say to each retailer?" },
      { href: "/panel", label: "Who buys, and who switched?" },
      { href: "/opportunities", label: "Where can we grow?" },
      { href: "/hub", label: "Load and map files" },
      { href: "/exports", label: "Export to Power BI" },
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
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}
