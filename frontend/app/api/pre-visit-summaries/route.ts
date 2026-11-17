import { NextRequest, NextResponse } from "next/server";

import { proxyMutation, proxyQuery } from "@/lib/api-proxy";

/**
 * Generate a pre-visit summary (POST) and list a patient's summaries (GET).
 *
 * The backend owns authorization and idempotency: this proxy only relays the
 * `Idempotency-Key` header and whatever the backend decided. It performs no
 * business logic and never distinguishes "unauthorized" from "nonexistent".
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/pre-visit-summaries", "POST");
}

export async function GET(request: NextRequest): Promise<NextResponse> {
  const { searchParams } = new URL(request.url);
  const params: Record<string, string> = {};
  for (const key of ["patient_id", "limit", "offset"]) {
    const value = searchParams.get(key);
    if (value) params[key] = value;
  }
  return proxyQuery("/api/v1/pre-visit-summaries", params, request.signal);
}
