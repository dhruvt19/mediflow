import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ encounterId: string; intakeId: string }> }
): Promise<NextResponse> {
  const { encounterId, intakeId } = await params;
  return proxyMutation(
    request,
    `/api/v1/encounters/${encounterId}/intake-records/${intakeId}`,
    "PATCH"
  );
}
