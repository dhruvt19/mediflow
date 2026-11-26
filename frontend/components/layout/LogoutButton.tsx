"use client";

import { LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/Button";

/**
 * Signs out via this app's own auth proxy (which clears the httpOnly
 * session cookie), then returns to the login screen.
 */
export function LogoutButton() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);

  async function handleLogout() {
    setLoading(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      router.push("/login");
      router.refresh();
    } finally {
      setLoading(false);
    }
  }

  return (
    <Button variant="secondary" size="sm" onClick={handleLogout} disabled={loading}>
      <LogOut size={14} aria-hidden="true" />
      {loading ? "Signing out…" : "Sign out"}
    </Button>
  );
}
