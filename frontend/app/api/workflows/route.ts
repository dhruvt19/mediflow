import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/** Start the orchestration workflow for an encounter (Idempotency-Key relayed). */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/workflows", "POST");
}
