import { NextRequest, NextResponse } from "next/server";

import { proxyMutation, proxyQuery } from "@/lib/api-proxy";

/** List prior executions of the real Workflow Action API for this workflow. */
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ workflowId: string }> }
): Promise<NextResponse> {
  const { workflowId } = await params;
  const limit = request.nextUrl.searchParams.get("limit") ?? "20";
  const offset = request.nextUrl.searchParams.get("offset") ?? "0";
  return proxyQuery(`/api/v1/workflows/${workflowId}/actions`, { limit, offset }, request.signal);
}

/**
 * Execute one authorized workflow action after human approval.
 * This is the real Phase 8 API — not the graph's mock workflow-action node.
 */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ workflowId: string }> }
): Promise<NextResponse> {
  const { workflowId } = await params;
  return proxyMutation(request, `/api/v1/workflows/${workflowId}/actions`, "POST");
}
