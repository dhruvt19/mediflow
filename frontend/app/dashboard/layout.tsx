import { ShieldCheck } from "lucide-react";
import { redirect } from "next/navigation";

import { BrandMark } from "@/components/layout/BrandMark";
import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";
import { Avatar } from "@/components/ui/Avatar";
import { getCurrentUser } from "@/lib/session";

/**
 * The application shell for the whole protected area: the brand rail on
 * the left (navigation plus who is signed in), the top bar with the
 * breadcrumb trail and session control, and the page workspace. Every
 * /dashboard page renders inside this — navigation and session context are
 * never per-page concerns.
 */
export default async function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  return (
    <div className="shell">
      <aside className="shell-sidebar">
        <BrandMark className="shell-brand" />
        <Sidebar role={user.role} />
        <div className="sidebar-foot">
          <div className="sidebar-user">
            <Avatar name={user.full_name} />
            <div className="sidebar-user-text">
              <span className="sidebar-user-name" title={user.email}>
                {user.full_name}
              </span>
              <span className="sidebar-user-role">{user.role}</span>
            </div>
          </div>
          <p className="sidebar-note">
            <ShieldCheck size={13} aria-hidden="true" />
            <span>Clinical decisions stay with the clinician.</span>
          </p>
        </div>
      </aside>
      <div className="shell-body">
        <TopBar user={user} />
        <main className="shell-main" id="main-content">
          {children}
        </main>
      </div>
    </div>
  );
}
