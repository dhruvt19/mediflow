import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyMutation(request, "/api/v1/patient-intake/identify", "POST");
}
