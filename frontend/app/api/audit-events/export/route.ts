import { NextRequest, NextResponse } from "next/server";

import { proxyBinaryGet } from "@/lib/api-proxy";
import { auditExportBackendPath } from "@/lib/audit-export";

/**
 * Download the audit log (admin only — the backend decides, this route never
 * does). Only the list filters and `format` are forwarded, and the response is
 * relayed as-is so the backend's `Content-Disposition` names the file.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  return proxyBinaryGet(auditExportBackendPath(request.nextUrl.searchParams), request.signal);
}
