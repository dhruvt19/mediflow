import type { Metadata } from "next";
import Link from "next/link";

import { getCurrentUser } from "@/lib/session";

import "./globals.css";

export const metadata: Metadata = {
  title: "MediFlow",
  description:
    "MediFlow — deterministic, manually-driven healthcare workflow platform (Phase 2).",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const user = await getCurrentUser();

  return (
    <html lang="en">
      <body>
        <header className="app-shell-header">
          <Link href="/" className="brand">
            MediFlow
          </Link>
          {user && (
            <nav className="main-nav">
              <Link href="/dashboard">Dashboard</Link>
              <Link href="/dashboard/patients">Patients</Link>
              <Link href="/dashboard/encounters">Encounters</Link>
              <Link href="/dashboard/appointments">Appointments</Link>
              {user.role === "admin" && <Link href="/dashboard/audit">Audit Trail</Link>}
            </nav>
          )}
        </header>
        {children}
      </body>
    </html>
  );
}
