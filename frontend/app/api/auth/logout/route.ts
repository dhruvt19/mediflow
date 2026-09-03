import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/constants";

export async function POST(): Promise<NextResponse> {
  const response = NextResponse.json({ ok: true });
  response.cookies.delete(SESSION_COOKIE_NAME);
  return response;
}
