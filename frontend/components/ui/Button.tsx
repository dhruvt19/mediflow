import type { ButtonHTMLAttributes } from "react";

import { cx } from "@/lib/cx";

/**
 * The single button primitive.
 *
 * Variants are semantic, not decorative:
 * - `primary`   — the one forward action on a surface (save, submit, create)
 * - `secondary` — neutral actions and cancellation
 * - `danger`    — confirming a consequential negative action (reject, void,
 *   delete) — only ever the *confirming* click, after the consequence is
 *   visible; never the button that merely opens the confirmation
 * - `ghost`     — low-emphasis inline actions inside dense regions
 *
 * No `"use client"`: a button is just an element, so the same component
 * renders in Server Components (e.g. inside forms) and client components.
 */
export type ButtonVariant = "primary" | "secondary" | "danger" | "ghost";
export type ButtonSize = "sm" | "md";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function buttonClasses({
  variant = "primary",
  size = "md",
}: {
  variant?: ButtonVariant;
  size?: ButtonSize;
} = {}): string {
  return cx("btn", `btn-${variant}`, size === "sm" && "btn-sm");
}

export function Button({
  variant = "primary",
  size = "md",
  type = "button",
  className,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cx(buttonClasses({ variant, size }), className)}
      {...props}
    />
  );
}
