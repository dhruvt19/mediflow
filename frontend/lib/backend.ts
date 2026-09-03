/**
 * The single place that knows how to reach the MediFlow backend. Only
 * server-side code (Server Components, Route Handlers, middleware) ever
 * imports this — the backend URL is never bundled into client JavaScript
 * because it is not prefixed with `NEXT_PUBLIC_`.
 */

const BACKEND_API_URL = process.env.BACKEND_API_URL ?? "http://localhost:8000";

export function backendFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${BACKEND_API_URL}${path}`, init);
}
