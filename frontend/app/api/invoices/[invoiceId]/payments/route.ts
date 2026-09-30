import { NextRequest, NextResponse } from "next/server";

import { proxyMutation } from "@/lib/api-proxy";

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ invoiceId: string }> }
): Promise<NextResponse> {
  const { invoiceId } = await params;
  return proxyMutation(request, `/api/v1/invoices/${invoiceId}/payments`, "POST");
}
