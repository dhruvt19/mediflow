import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ documentId: string }> }
): Promise<NextResponse> {
  const { documentId } = await params;
  return proxyMutation(request, `/api/v1/clinical-documents/${documentId}/finalize`, "POST");
}
