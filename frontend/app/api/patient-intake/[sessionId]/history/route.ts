import { NextResponse } from "next/server";

import { proxyQuery } from "@/lib/api-proxy";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ sessionId: string }> }
): Promise<NextResponse> {
  const { sessionId } = await params;
  return proxyQuery(`/api/v1/patient-intake/${sessionId}/history`, undefined, request.signal);
}
