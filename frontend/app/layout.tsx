import type { Metadata } from "next";
import Link from "next/link";

import "./globals.css";

export const metadata: Metadata = {
  title: "MediFlow",
  description: "MediFlow — AI-assisted healthcare workflow platform (Phase 1 foundation).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="app-shell-header">
          <Link href="/" className="brand">
            MediFlow
          </Link>
        </header>
        {children}
      </body>
    </html>
  );
}
