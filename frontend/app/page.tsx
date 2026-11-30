import { redirect } from "next/navigation";

import { getCurrentUser } from "@/lib/session";

/**
 * The bare origin has no content of its own: signed-in users land on their
 * dashboard, everyone else on the sign-in screen (which carries the
 * product story).
 */
export default async function HomePage() {
  const user = await getCurrentUser();
  redirect(user ? "/dashboard" : "/login");
}
