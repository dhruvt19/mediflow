import { NextRequest, NextResponse } from "next/server";

import { proxyMutation, proxyQuery } from "@/lib/api-proxy";

/**
 * Generate workflow proposals (POST) and list a patient's proposals (GET).
 *
 * The backend owns authorization and idempotency: this proxy relays the
 * `Idempotency-Key` header and whatever the backend decided. No business
 * logic, no authorization, and no attempt to distinguish "unauthorized" from
 * "nonexistent" - the backend's indistinguishable 404 is passed through
 * unchanged.
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/clinical-proposals", "POST");
}

export async function GET(request: NextRequest): Promise<NextResponse> {
  const { searchParams } = new URL(request.url);
  const params: Record<string, string> = {};
  for (const key of ["patient_id", "encounter_id", "status", "limit", "offset"]) {
    const value = searchParams.get(key);
    if (value) params[key] = value;
  }
  return proxyQuery("/api/v1/clinical-proposals", params, request.signal);
}
