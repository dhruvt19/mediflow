import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/** Repair domain rows a workflow's checkpoint implies but are missing (BE-17). */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ workflowId: string }> }
): Promise<NextResponse> {
  const { workflowId } = await params;
  return proxyMutation(request, `/api/v1/workflows/${workflowId}/reconcile`, "POST");
}
