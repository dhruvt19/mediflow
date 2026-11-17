import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "MediFlow",
  description: "MediFlow — AI-assisted healthcare workflow operations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
