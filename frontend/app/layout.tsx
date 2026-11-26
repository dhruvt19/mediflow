import type { Metadata, Viewport } from "next";

// Self-hosted variable Inter: no runtime call to a font CDN, so the app
// renders identically offline and leaks nothing to third parties.
import "@fontsource-variable/inter";
import "./globals.css";

import { AppProviders } from "@/components/providers/AppProviders";

export const metadata: Metadata = {
  title: {
    default: "MediFlow",
    template: "%s · MediFlow",
  },
  description: "MediFlow — AI-assisted healthcare workflow operations.",
};

export const viewport: Viewport = {
  themeColor: "#102b36",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
