import { NextRequest, NextResponse } from "next/server";

import { proxyMutation, proxyQuery } from "@/lib/api-proxy";

export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/patients", "POST");
}

/**
 * Patient search for pickers (AUD-033). The backend owns authorization (the
 * directory is admin-only) and the search; only known parameters are relayed.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const { searchParams } = new URL(request.url);
  const params: Record<string, string> = {};
  for (const key of ["search", "limit", "offset"]) {
    const value = searchParams.get(key);
    if (value) params[key] = value;
  }
  return proxyQuery("/api/v1/patients", params, request.signal);
}
