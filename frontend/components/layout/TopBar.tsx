import { MobileNav } from "@/components/layout/Sidebar";
import { LogoutButton } from "@/components/layout/LogoutButton";
import type { CurrentUser } from "@/lib/session";

/**
 * The shell's top bar: product identity on the left, the signed-in user
 * and session control on the right, plus the compact nav on small screens.
 * Persistent patient/encounter context is rendered by the pages that have
 * it (see the patient workspace), not duplicated here.
 */
export function TopBar({ user }: { user: CurrentUser }) {
  return (
    <header className="topbar">
      <div className="topbar-row">
        <span className="topbar-brand">MediFlow</span>
        <div className="topbar-user">
          <span className="topbar-user-name">{user.full_name}</span>
          <span className="topbar-user-role">{user.role}</span>
          <LogoutButton />
        </div>
      </div>
      <MobileNav role={user.role} />
    </header>
  );
}
