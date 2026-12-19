import type { Metadata } from "next";
import type { ReactNode } from "react";
import Nav from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Growth Lens",
  description: "Growth intelligence workbench for a fictional Canadian bakery company. Synthetic demo data.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-CA">
      <body>
        <div className="shell">
          <Nav />
          <div className="main">
            <div className="synthetic" role="note" data-testid="synthetic-banner">
              Synthetic demo data. Sources are NielsenIQ-style, Numerator-style, retailer POS and shipment
              formats generated for this demo. No real company, brand, retailer or vendor data.
            </div>
            <main className="page">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
