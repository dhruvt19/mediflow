import { NextResponse } from "next/server";

import { proxyProtectedGet } from "@/lib/protected-proxy";

export async function GET(request: Request): Promise<NextResponse> {
  return proxyProtectedGet("/api/v1/admin/ping", undefined, request.signal);
}
