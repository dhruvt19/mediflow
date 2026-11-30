"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { buildBreadcrumbs } from "@/lib/breadcrumbs";

/**
 * Where-am-I trail for the top bar. The last crumb is the current page and
 * is never a link; intermediate crumbs link only when they are real pages.
 */
export function Breadcrumbs() {
  const crumbs = buildBreadcrumbs(usePathname());
  if (crumbs.length === 0) return null;

  return (
    <nav aria-label="Breadcrumb">
      <ol className="breadcrumbs">
        {crumbs.map((crumb, index) => {
          const isLast = index === crumbs.length - 1;
          return (
            <li key={`${crumb.label}-${index}`}>
              {isLast || !crumb.href ? (
                <span aria-current={isLast ? "page" : undefined}>{crumb.label}</span>
              ) : (
                <Link href={crumb.href}>{crumb.label}</Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
