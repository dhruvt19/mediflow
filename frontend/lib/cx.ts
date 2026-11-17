/**
 * Join class names, dropping falsy values. Deliberately tiny — the design
 * system composes variants out of a few token-backed classes, and that is
 * all this needs to support.
 */
export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}
