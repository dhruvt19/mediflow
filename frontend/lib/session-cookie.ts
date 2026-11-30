/**
 * The BFF session cookie. Every sign-in path (password and single sign-on)
 * sets it through this one helper, so the cookie is identical whichever way
 * the user signed in. The access token stays in an httpOnly cookie: browser
 * JavaScript never reads it.
 */
import "server-only";

import type { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/constants";

/** Matches the backend's default access-token lifetime (30 minutes). */
export const SESSION_MAX_AGE_SECONDS = 60 * 30;

export function setSessionCookie(response: NextResponse, accessToken: string): void {
  response.cookies.set(SESSION_COOKIE_NAME, accessToken, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
}
