import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ patientId: string }> }
): Promise<NextResponse> {
  const { patientId } = await params;
  return proxyMutation(request, `/api/v1/patients/${patientId}`, "PATCH");
}
