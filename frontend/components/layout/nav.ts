import {
  BookOpen,
  Calendar,
  ClipboardList,
  FileCheck,
  LayoutDashboard,
  ScrollText,
  Stethoscope,
  Users,
  type LucideIcon,
} from "lucide-react";

import type { UserRole } from "@/lib/session";

/**
 * The single navigation model for the app shell. Both the desktop sidebar
 * and the compact mobile nav render from this, so the two can never drift.
 *
 * `roles` mirrors the backend's authorization for the underlying resources —
 * a nav entry is only shown when the signed-in user's role can actually use
 * the destination (e.g. the patient directory and intake start are
 * admin-only server-side, so they are admin-only here too).
 */
export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  roles: readonly UserRole[];
}

export interface NavSection {
  label: string;
  items: NavItem[];
}

export const NAV_SECTIONS: NavSection[] = [
  {
    label: "Workspace",
    items: [
      {
        href: "/dashboard",
        label: "Dashboard",
        icon: LayoutDashboard,
        roles: ["admin", "doctor"],
      },
      {
        href: "/dashboard/patients",
        label: "Patients",
        icon: Users,
        roles: ["admin"],
      },
      {
        href: "/dashboard/encounters",
        label: "Encounters",
        icon: Stethoscope,
        roles: ["admin", "doctor"],
      },
      {
        href: "/dashboard/documents",
        label: "Review queue",
        icon: FileCheck,
        roles: ["admin", "doctor"],
      },
      {
        href: "/dashboard/appointments",
        label: "Appointments",
        icon: Calendar,
        roles: ["admin", "doctor"],
      },
      {
        href: "/dashboard/intake",
        label: "Intake",
        icon: ClipboardList,
        roles: ["admin"],
      },
      {
        href: "/dashboard/knowledge",
        label: "Knowledge search",
        icon: BookOpen,
        roles: ["admin", "doctor"],
      },
    ],
  },
  {
    label: "System",
    items: [
      {
        href: "/dashboard/audit",
        label: "Audit trail",
        icon: ScrollText,
        roles: ["admin"],
      },
    ],
  },
];

/** `/dashboard` itself is exact-match; everything else is a section prefix. */
export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.href === "/dashboard") return pathname === "/dashboard";
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}
