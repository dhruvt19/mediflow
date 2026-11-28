import { CalendarDays } from "lucide-react";

import { BrandMark } from "@/components/layout/BrandMark";
import { Breadcrumbs } from "@/components/layout/Breadcrumbs";
import { LogoutButton } from "@/components/layout/LogoutButton";
import { MobileNav } from "@/components/layout/Sidebar";
import { Avatar } from "@/components/ui/Avatar";
import type { CurrentUser } from "@/lib/session";

const TODAY_FORMAT = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
});

/**
 * The shell's top bar: where-am-I breadcrumbs on the left, today's date and
 * the signed-in user with session control on the right, plus the compact
 * nav on small screens (where the brand rail is hidden). Persistent
 * patient/encounter context is rendered by the pages that have it, not
 * duplicated here.
 */
export function TopBar({ user }: { user: CurrentUser }) {
  return (
    <header className="topbar">
      <div className="topbar-row">
        <BrandMark className="topbar-brand" size={15} />
        <Breadcrumbs />
        <div className="topbar-user">
          <span className="topbar-date">
            <CalendarDays size={14} aria-hidden="true" />
            {TODAY_FORMAT.format(new Date())}
          </span>
          <span className="topbar-divider" aria-hidden="true" />
          <div className="topbar-identity">
            <Avatar name={user.full_name} />
            <div className="topbar-user-text">
              <span className="topbar-user-name">{user.full_name}</span>
              <span className="topbar-user-role">{user.role}</span>
            </div>
          </div>
          <LogoutButton />
        </div>
      </div>
      <MobileNav role={user.role} />
    </header>
  );
}
