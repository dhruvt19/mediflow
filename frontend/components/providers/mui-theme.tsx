"use client";

import { createTheme } from "@mui/material/styles";
import type {} from "@mui/x-data-grid/themeAugmentation";
import NextLink, { type LinkProps as NextLinkProps } from "next/link";
import { forwardRef, type AnchorHTMLAttributes } from "react";

/**
 * Material UI theme mapped onto the MediFlow design tokens in globals.css,
 * so MUI components (data grid, form fields, pagination) are visually the
 * same product as the hand-built shell. Values are duplicated from the CSS
 * tokens deliberately: MUI computes hover/disabled shades from real colours
 * and cannot resolve `var(--…)` at theme-creation time.
 */
const BRAND = {
  main: "#0f766e",
  dark: "#0c625b",
  light: "#14918a",
  ink: "#102b36",
} as const;

const FONT_STACK =
  '"Inter Variable", "Inter", "Segoe UI Variable Text", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif';

type AnchorProps = AnchorHTMLAttributes<HTMLAnchorElement> & NextLinkProps;

/** Routes MUI's `href` props through Next.js client navigation. */
const LinkBehaviour = forwardRef<HTMLAnchorElement, AnchorProps>(function LinkBehaviour(
  props,
  ref,
) {
  return <NextLink ref={ref} {...props} />;
});

export const muiTheme = createTheme({
  cssVariables: false,
  palette: {
    mode: "light",
    primary: { main: BRAND.main, dark: BRAND.dark, light: BRAND.light, contrastText: "#ffffff" },
    secondary: { main: BRAND.ink, contrastText: "#ffffff" },
    error: { main: "#b4232f" },
    warning: { main: "#a35a06" },
    success: { main: "#0b7a55" },
    info: { main: "#1f5fbf" },
    text: { primary: "#10242b", secondary: "#43585f", disabled: "#8fa0a4" },
    divider: "#e2e9e7",
    background: { default: "#f4f7f6", paper: "#ffffff" },
    action: { hover: "rgba(15, 118, 110, 0.05)", selected: "rgba(15, 118, 110, 0.09)" },
  },
  shape: { borderRadius: 8 },
  typography: {
    fontFamily: FONT_STACK,
    fontSize: 13,
    button: { textTransform: "none", fontWeight: 600, letterSpacing: 0 },
  },
  components: {
    MuiButtonBase: {
      defaultProps: { LinkComponent: LinkBehaviour, disableRipple: false },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: {
          borderRadius: 8,
          minHeight: 36,
          paddingInline: 16,
          variants: [
            {
              props: { variant: "contained", color: "primary" },
              style: {
                background: `linear-gradient(180deg, #13827a 0%, ${BRAND.main} 100%)`,
                boxShadow:
                  "0 1px 2px rgb(15 118 110 / 0.25), 0 4px 12px rgb(15 118 110 / 0.18)",
                "&:hover": {
                  background: `linear-gradient(180deg, ${BRAND.main} 0%, ${BRAND.dark} 100%)`,
                },
              },
            },
            {
              props: { variant: "outlined" },
              style: { borderColor: "#cfdad7", color: "#10242b", backgroundColor: "#ffffff" },
            },
          ],
        },
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: {
          backgroundColor: "#ffffff",
          "& .MuiOutlinedInput-notchedOutline": { borderColor: "#cfdad7" },
          "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: "#b5c4c0" },
          "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: BRAND.light },
          "&.Mui-focused": { boxShadow: "0 0 0 3px rgb(20 145 138 / 0.16)" },
        },
      },
    },
    MuiInputLabel: {
      styleOverrides: { root: { fontWeight: 500 } },
    },
    MuiTooltip: {
      defaultProps: { arrow: true },
      styleOverrides: {
        tooltip: { backgroundColor: BRAND.ink, fontSize: 12, fontWeight: 500 },
        arrow: { color: BRAND.ink },
      },
    },
    MuiPaginationItem: {
      styleOverrides: {
        root: {
          fontWeight: 600,
          "&.Mui-selected": {
            backgroundColor: BRAND.main,
            color: "#ffffff",
            "&:hover": { backgroundColor: BRAND.dark },
          },
        },
      },
    },
    MuiDataGrid: {
      styleOverrides: {
        root: {
          border: "none",
          fontSize: 13,
          color: "#43585f",
          "--DataGrid-containerBackground": "#f8fbfa",
          "--DataGrid-rowBorderColor": "#e2e9e7",
        },
        columnHeader: {
          "&:focus, &:focus-within": { outline: "none" },
        },
        columnHeaderTitle: {
          fontSize: 11,
          fontWeight: 650,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: "#5c6d72", // --text-muted; >= 4.6:1 on the header surface (AUD-043)
        },
        cell: {
          display: "flex",
          alignItems: "center",
          "&:focus, &:focus-within": { outline: "none" },
        },
        row: {
          "&:hover": { backgroundColor: "#f6faf8" },
        },
        overlay: { backgroundColor: "rgb(255 255 255 / 0.6)" },
      },
    },
  },
});
