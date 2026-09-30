import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ sessionId: string }> }
): Promise<NextResponse> {
  const { sessionId } = await params;
  return proxyMutation(request, `/api/v1/counselling-sessions/${sessionId}`, "PATCH");
}
