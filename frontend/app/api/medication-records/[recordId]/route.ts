import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ recordId: string }> }
): Promise<NextResponse> {
  const { recordId } = await params;
  return proxyMutation(request, `/api/v1/medication-records/${recordId}`, "PATCH");
}
