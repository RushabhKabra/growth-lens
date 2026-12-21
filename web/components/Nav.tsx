"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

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

type Me = { mode: string; user: string | null; role: string | null };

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

export default function Nav() {
  const path = usePathname();
  if (path === "/login") {
    return (
      <nav className="nav" aria-label="Main">
        <div className="brand">Growth Lens</div>
        <div className="sub">Maple Hearth Bakeries (fictional)</div>
      </nav>
    );
  }
  return (
    <nav className="nav" aria-label="Main">
      <div className="brand">Growth Lens</div>
      <div className="sub">Maple Hearth Bakeries (fictional)</div>
      <Account path={path} />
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
