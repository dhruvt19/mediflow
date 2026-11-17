/**
 * Presentation-only formatting for values whose raw form would be misleading.
 *
 * The backend is the sole authority on the values themselves; nothing here
 * rounds, truncates or validates anything that could change a stored number.
 */

export { formatMoney, parseMinorUnits } from "./money";

/** Render a byte count in a form a person can compare at a glance. */
export function formatFileSize(sizeBytes: number): string {
  if (sizeBytes < 1024) return `${sizeBytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = sizeBytes;
  let unit = "B";
  for (const next of units) {
    if (value < 1024) break;
    value /= 1024;
    unit = next;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${unit}`;
}

/** Render an ISO date (or date-time) as a short local date. */
export function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleDateString() : "—";
}

/** Render an ISO date-time as a local date and time. */
export function formatDateTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "—";
}

/**
 * Age in whole years from an ISO date of birth, derived purely for display
 * from the stored value. Returns null for unparseable input rather than a
 * wrong number.
 */
export function formatAge(dateOfBirth: string): number | null {
  const dob = new Date(dateOfBirth);
  if (Number.isNaN(dob.getTime())) return null;
  const now = new Date();
  let age = now.getFullYear() - dob.getFullYear();
  const beforeBirthday =
    now.getMonth() < dob.getMonth() ||
    (now.getMonth() === dob.getMonth() && now.getDate() < dob.getDate());
  if (beforeBirthday) age -= 1;
  return age >= 0 ? age : null;
}
