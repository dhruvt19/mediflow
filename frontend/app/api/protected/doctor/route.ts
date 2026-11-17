import { NextResponse } from "next/server";

import { proxyProtectedGet } from "@/lib/protected-proxy";

export async function GET(request: Request): Promise<NextResponse> {
  return proxyProtectedGet("/api/v1/doctor/ping", undefined, request.signal);
}
