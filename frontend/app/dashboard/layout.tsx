import { redirect } from "next/navigation";

import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";
import { getCurrentUser } from "@/lib/session";

/**
 * The application shell for the whole protected area: navigation rail on
 * the left, top bar with the signed-in user, and the page workspace. Every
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
        <div className="shell-brand">MediFlow</div>
        <Sidebar role={user.role} />
      </aside>
      <div className="shell-body">
        <TopBar user={user} />
        <main className="shell-main">{children}</main>
      </div>
    </div>
  );
}
