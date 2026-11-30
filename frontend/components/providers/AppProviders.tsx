"use client";

import { AppRouterCacheProvider } from "@mui/material-nextjs/v16-appRouter";
import { ThemeProvider } from "@mui/material/styles";
import type { ReactNode } from "react";

import { muiTheme } from "@/components/providers/mui-theme";

/**
 * App-wide client providers. The Emotion cache provider makes Material UI
 * styles stream correctly with App Router server rendering (no flash of
 * unstyled grids); the theme maps MUI onto the MediFlow tokens.
 */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <AppRouterCacheProvider options={{ key: "mui" }}>
      <ThemeProvider theme={muiTheme}>{children}</ThemeProvider>
    </AppRouterCacheProvider>
  );
}
