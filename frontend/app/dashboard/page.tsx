import Link from "next/link";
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

      <section className="card">
        <h2>Appointment &amp; patient intake</h2>
        <p>
          Identify the patient (existing, new, or ambiguous), collect demographics
          and the reason for today&apos;s visit, answer progressive follow-up
          questions, and pull relevant documented history for a returning patient.
        </p>
        <div className="card-grid">
          <Link href="/dashboard/intake">Start an intake</Link>
        </div>
      </section>

      <section className="card">
        <h2>Manual clinical workflow</h2>
        <p>
          Patient &rarr; Encounter &rarr; Intake &rarr; Clinical document &rarr; Review &rarr;
          Finalize/Reject &rarr; Audit trail.
        </p>
        <div className="card-grid">
          {user.role === "admin" && <Link href="/dashboard/patients">Patients</Link>}
          <Link href="/dashboard/encounters">Encounters</Link>
          <Link href="/dashboard/appointments">Appointments</Link>
          {user.role === "admin" && <Link href="/dashboard/audit">Audit trail</Link>}
        </div>
      </section>
    </main>
  );
}
