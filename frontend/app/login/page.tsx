"use client";

import { clientFetch } from "@/lib/client-transport";
import { BackendTransportError } from "@/lib/transport-errors";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);

    try {
      const response = await clientFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      }, true);

      const body = await response.json().catch(() => null);
      if (!response.ok) {
        setError(body?.message ?? "Sign-in could not be confirmed. Try again later.");
        return;
      }

      if (body?.ok !== true) {
        setError("Sign-in could not be confirmed. Try again later.");
        return;
      }
      router.push("/dashboard");
      router.refresh();
    } catch (error) {
      if (!(error instanceof BackendTransportError)) throw error;
      setError("The sign-in service could not be reached. Your session has not been cleared. Try again later.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="page">
      <h1>Sign in to MediFlow</h1>
      <p>Use your doctor or administrator account.</p>

      <form className="form" method="post" onSubmit={handleSubmit}>
        <label>
          Email
          <input
            type="email"
            name="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>

        <label>
          Password
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>

        {error && <p role="alert" className="error">{error}</p>}

        <button type="submit" disabled={submitting}>
          {submitting ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
