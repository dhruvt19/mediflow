import "server-only";
import { proxyQuery } from "@/lib/api-proxy";

/** Protected role reads share the same outage and authentication contract. */
export const proxyProtectedGet = proxyQuery;
