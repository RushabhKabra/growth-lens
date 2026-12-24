import type { Metadata } from "next";
import type { ReactNode } from "react";
import Nav from "@/components/Nav";
import Topbar from "@/components/Topbar";
import DataLabel from "@/components/DataLabel";
import Waking from "@/components/Waking";
import "./globals.css";

export const metadata: Metadata = {
  title: "Growth Lens",
  description: "Growth intelligence workbench for consumer brands.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-CA">
      <body>
        <Waking />
        <div className="shell">
          <Nav />
          <div className="main">
            <Topbar />
            <main className="page">{children}</main>
            <DataLabel />
          </div>
        </div>
      </body>
    </html>
  );
}
