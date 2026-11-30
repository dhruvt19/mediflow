"use client";

import IconButton from "@mui/material/IconButton";
import Tooltip from "@mui/material/Tooltip";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";

import { Avatar } from "@/components/ui/Avatar";

/** Avatar + name, optionally linking to the record. "—" when unresolved. */
export function PersonCell({
  name,
  avatarName,
  href,
}: {
  name: string | null;
  avatarName?: string;
  href?: string;
}) {
  if (!name) return <span className="cell-muted">—</span>;
  const content = (
    <>
      <Avatar name={avatarName ?? name} />
      <span className="person-name">{name}</span>
    </>
  );
  return href ? (
    <Link href={href} className="person grid-link">
      {content}
    </Link>
  ) : (
    <span className="person">{content}</span>
  );
}

/** Primary text with a muted second line, e.g. a reason and its timestamp. */
export function StackCell({
  primary,
  secondary,
  href,
}: {
  primary: string;
  secondary?: string;
  href?: string;
}) {
  return (
    <span className="cell-stack">
      {href ? (
        <Link href={href} className="grid-link">
          {primary}
        </Link>
      ) : (
        <span className="cell-primary">{primary}</span>
      )}
      {secondary && <span className="cell-sub">{secondary}</span>}
    </span>
  );
}

export interface RowAction {
  label: string;
  href: string;
  icon: LucideIcon;
  tone?: "default" | "primary";
}

/** Icon-button row actions (View, Edit, Review…) with tooltips and labels. */
export function RowActions({ actions }: { actions: RowAction[] }) {
  return (
    <span className="row-actions">
      {actions.map(({ label, href, icon: Icon, tone = "default" }) => (
        <Tooltip key={label} title={label}>
          <IconButton
            href={href}
            size="small"
            aria-label={label}
            className={tone === "primary" ? "row-action row-action-primary" : "row-action"}
          >
            <Icon size={16} strokeWidth={1.9} aria-hidden="true" />
          </IconButton>
        </Tooltip>
      ))}
    </span>
  );
}
