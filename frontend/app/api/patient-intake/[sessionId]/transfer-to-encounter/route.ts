import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/** Explicit interview → encounter intake transfer (never silent). */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ sessionId: string }> }
): Promise<NextResponse> {
  const { sessionId } = await params;
  return proxyMutation(
    request,
    `/api/v1/patient-intake/${sessionId}/transfer-to-encounter`,
    "POST"
  );
}
