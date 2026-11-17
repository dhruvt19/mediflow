"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { isNavItemActive, NAV_SECTIONS } from "@/components/layout/nav";
import type { UserRole } from "@/lib/session";

/**
 * Desktop navigation rail. Compact rows, neutral active state, icons from
 * Lucide. Which entries render is decided by `role` (see nav.ts); the
 * backend remains the actual authorization authority.
 */
export function Sidebar({ role }: { role: UserRole }) {
  const pathname = usePathname();

  return (
    <nav className="sidebar-nav" aria-label="Primary">
      {NAV_SECTIONS.map((section) => {
        const items = section.items.filter((item) => item.roles.includes(role));
        if (items.length === 0) return null;
        return (
          <div className="sidebar-section" key={section.label}>
            <p className="sidebar-section-label">{section.label}</p>
            <ul>
              {items.map((item) => {
                const active = isNavItemActive(item, pathname);
                const Icon = item.icon;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className="sidebar-item"
                      aria-current={active ? "page" : undefined}
                    >
                      <Icon size={15} strokeWidth={1.75} aria-hidden />
                      <span>{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

/**
 * Compact horizontal fallback shown instead of the rail on narrow screens:
 * the same destinations, scrollable, so navigation never disappears.
 */
export function MobileNav({ role }: { role: UserRole }) {
  const pathname = usePathname();
  const items = NAV_SECTIONS.flatMap((section) => section.items).filter((item) =>
    item.roles.includes(role)
  );

  return (
    <nav className="mobile-nav" aria-label="Primary">
      {items.map((item) => {
        const active = isNavItemActive(item, pathname);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            className="mobile-nav-item"
            aria-current={active ? "page" : undefined}
          >
            <Icon size={14} strokeWidth={1.75} aria-hidden />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
