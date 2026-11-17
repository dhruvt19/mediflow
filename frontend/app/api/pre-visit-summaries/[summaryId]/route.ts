import { NextResponse } from "next/server";

import { proxyQuery } from "@/lib/api-proxy";

/**
 * Read one immutable pre-visit summary.
 *
 * GET only: summaries are append-only, so the API deliberately offers no
 * update or delete proxy. The UI must never attempt one.
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ summaryId: string }> }
): Promise<NextResponse> {
  const { summaryId } = await params;
  return proxyQuery(`/api/v1/pre-visit-summaries/${summaryId}`, undefined, request.signal);
}
