import { NextRequest, NextResponse } from "next/server";

import { proxyMutation, proxyQuery } from "@/lib/api-proxy";

export async function GET(request: NextRequest): Promise<NextResponse> {
  const params: Record<string, string> = {};
  for (const name of ["patient_id", "limit", "offset"]) {
    const value = request.nextUrl.searchParams.get(name);
    if (value) params[name] = value;
  }
  return proxyQuery("/api/v1/encounters", params, request.signal);
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/encounters", "POST");
}
