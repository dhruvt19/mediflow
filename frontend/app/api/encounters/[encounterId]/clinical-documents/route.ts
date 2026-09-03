import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ encounterId: string }> }
): Promise<NextResponse> {
  const { encounterId } = await params;
  return proxyMutation(request, `/api/v1/encounters/${encounterId}/clinical-documents`, "POST");
}
