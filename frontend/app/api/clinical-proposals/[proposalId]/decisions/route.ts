import { NextResponse } from "next/server";

import { proxyQuery } from "@/lib/api-proxy";

/**
 * The immutable decision history for one proposal. GET only - decision
 * history is append-only and can never be edited or deleted.
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ proposalId: string }> }
): Promise<NextResponse> {
  const { proposalId } = await params;
  return proxyQuery(`/api/v1/clinical-proposals/${proposalId}/decisions`, undefined, request.signal);
}
