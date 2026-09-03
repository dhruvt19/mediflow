import { redirect } from "next/navigation";

import { getCurrentUser } from "@/lib/session";

export default async function HomePage() {
  const user = await getCurrentUser();
  if (user) {
    redirect("/dashboard");
  }

  return (
    <main className="page">
      <h1>MediFlow</h1>
      <p>
        AI-assisted healthcare workflow automation platform. This is the Phase&nbsp;1
        foundation: authentication, role-based access control, and a minimal
        application shell.
      </p>
      <p>
        <a className="button" href="/login">
          Sign in
        </a>
      </p>
    </main>
  );
}
