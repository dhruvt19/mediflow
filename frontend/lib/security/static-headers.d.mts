/** Types for `static-headers.mjs` (plain JS so `next.config.mjs` can import it). */

export interface SecurityHeader {
  readonly key: string;
  readonly value: string;
}

export declare const STATIC_SECURITY_HEADERS: ReadonlyArray<SecurityHeader>;
export declare const HSTS_HEADER: SecurityHeader;
