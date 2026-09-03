import { redirect } from "next/navigation";

import { getCurrentUser } from "@/lib/session";

import { LogoutButton } from "./logout-button";
import { RoleActions } from "./role-actions";

export default async function DashboardPage() {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }

  return (
    <main className="page">
      <div className="dashboard-header">
        <div>
          <h1>Welcome, {user.full_name}</h1>
          <span className="badge">{user.role.toUpperCase()}</span>
        </div>
        <LogoutButton />
      </div>

      <section className="card">
        <h2>Account</h2>
        <dl>
          <dt>Email</dt>
          <dd>{user.email}</dd>
          <dt>Role</dt>
          <dd>{user.role}</dd>
          <dt>Status</dt>
          <dd>{user.is_active ? "Active" : "Inactive"}</dd>
        </dl>
      </section>

      <section className="card">
        <h2>Role-protected actions</h2>
        <p>
          These call role-specific backend endpoints to demonstrate that
          authentication and authorization are enforced end-to-end. Later
          phases will replace these placeholders with real clinical and
          administrative workflows.
        </p>
        <RoleActions role={user.role} />
      </section>
    </main>
  );
}
