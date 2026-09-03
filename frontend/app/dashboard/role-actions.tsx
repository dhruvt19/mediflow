"use client";

import { useState } from "react";

import type { UserRole } from "@/lib/session";

interface RoleActionsProps {
  role: UserRole;
}

/**
 * Demonstrates the RBAC mechanism end-to-end from the UI: each button hits
 * a role-protected backend endpoint (via this app's own proxy route) and
 * shows exactly what the backend decided. Only the button matching the
 * signed-in user's role is rendered.
 */
export function RoleActions({ role }: RoleActionsProps) {
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function ping(path: string) {
    setLoading(true);
    setResult(null);
    setError(null);

    try {
      const response = await fetch(path, { cache: "no-store" });
      const body = await response.json().catch(() => null);

      if (!response.ok) {
        setError(body?.message ?? `Request failed with status ${response.status}.`);
        return;
      }

      setResult(body?.message ?? "OK");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="actions">
      {role === "doctor" && (
        <button type="button" onClick={() => ping("/api/protected/doctor")} disabled={loading}>
          Ping doctor-only route
        </button>
      )}
      {role === "admin" && (
        <button type="button" onClick={() => ping("/api/protected/admin")} disabled={loading}>
          Ping admin-only route
        </button>
      )}
      {result && <p className="success">{result}</p>}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  );
}
