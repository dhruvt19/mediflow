import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ appointmentId: string }> }
): Promise<NextResponse> {
  const { appointmentId } = await params;
  return proxyMutation(request, `/api/v1/appointments/${appointmentId}/status`, "PATCH");
}
