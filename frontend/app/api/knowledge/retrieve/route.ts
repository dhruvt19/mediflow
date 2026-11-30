import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/** Hybrid knowledge retrieval over the hospital protocol corpus (read-only on the backend). */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/knowledge/retrieve", "POST");
}
