import { NextRequest, NextResponse } from "next/server";

import { proxyUpload } from "@/lib/api-proxy";

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ patientId: string }> }
): Promise<NextResponse> {
  const { patientId } = await params;
  return proxyUpload(request, `/api/v1/patients/${patientId}/files`);
}
