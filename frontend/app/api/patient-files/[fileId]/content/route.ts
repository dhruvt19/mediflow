import { NextResponse } from "next/server";

import { proxyBinaryGet } from "@/lib/api-proxy";

/**
 * Stream an attachment through to the browser. The response is relayed as-is
 * so the backend's `Content-Disposition` decides the filename — this route
 * never derives one from the request.
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ fileId: string }> }
): Promise<NextResponse> {
  const { fileId } = await params;
  return proxyBinaryGet(`/api/v1/patient-files/${fileId}/content`, request.signal);
}
