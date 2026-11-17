import { NextResponse } from "next/server";

import { proxyQuery } from "@/lib/api-proxy";

/**
 * Read one clinical proposal. GET only: a proposal is never edited or deleted
 * through the API - only decided, which is a separate explicit action.
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ proposalId: string }> }
): Promise<NextResponse> {
  const { proposalId } = await params;
  return proxyQuery(`/api/v1/clinical-proposals/${proposalId}`, undefined, request.signal);
}
