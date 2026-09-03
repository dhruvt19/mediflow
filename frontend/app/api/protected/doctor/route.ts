import { NextResponse } from "next/server";

import { proxyProtectedGet } from "@/lib/protected-proxy";

export async function GET(): Promise<NextResponse> {
  return proxyProtectedGet("/api/v1/doctor/ping");
}
