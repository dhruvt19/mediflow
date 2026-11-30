import { isSingleSignOnConfigured } from "@/lib/oidc/config";
import { SSO_FAILED_QUERY } from "@/lib/oidc/responses";
import { safeReturnPath } from "@/lib/oidc/return-path";

import { LoginForm } from "./login-form";
import { SSO_FAILED_MESSAGE } from "./messages";

type SearchParams = Record<string, string | string[] | undefined>;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/**
 * The sign-in page. A server component, so whether single sign-on is offered
 * is decided from server-side configuration (`lib/oidc/config.ts`); no OIDC
 * setting ever reaches the browser bundle.
 */
export default async function LoginPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const from = first(params.from);
  const singleSignOnHref = isSingleSignOnConfigured()
    ? `/api/auth/oidc/start${from ? `?from=${encodeURIComponent(safeReturnPath(from))}` : ""}`
    : null;
  const initialError = first(params.error) === SSO_FAILED_QUERY ? SSO_FAILED_MESSAGE : null;
  return <LoginForm singleSignOnHref={singleSignOnHref} initialError={initialError} />;
}
