import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/** Apply a human-review decision (approve / reject / regenerate) to a paused workflow. */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ workflowId: string }> }
): Promise<NextResponse> {
  const { workflowId } = await params;
  return proxyMutation(request, `/api/v1/workflows/${workflowId}/resume`, "POST");
}
