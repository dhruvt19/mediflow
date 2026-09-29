import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

/**
 * Record one clinician decision on one proposal version.
 *
 * The only state-changing operation on a proposal. Relays `Idempotency-Key`
 * so a doubled click cannot create two decision records.
 */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ proposalId: string }> }
): Promise<NextResponse> {
  const { proposalId } = await params;
  return proxyMutation(request, `/api/v1/clinical-proposals/${proposalId}/decision`, "POST");
}
