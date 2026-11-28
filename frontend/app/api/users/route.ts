import { NextRequest, NextResponse } from "next/server";

import { proxyQuery } from "@/lib/api-proxy";

/**
 * User directory search for pickers (AUD-033), e.g. "find a doctor". The
 * backend owns authorization (admin-only) and the search; only known
 * parameters are relayed.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const { searchParams } = new URL(request.url);
  const params: Record<string, string> = {};
  for (const key of ["role", "search", "limit", "offset"]) {
    const value = searchParams.get(key);
    if (value) params[key] = value;
  }
  return proxyQuery("/api/v1/users", params, request.signal);
}
