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

/**
 * Render an ISO date-time as a local date and time, labelled with its time
 * zone (AUD-032): pages are rendered on the server, so an unlabelled time
 * would silently be in whatever zone the server runs in.
 */
export function formatDateTime(value: string | null): string {
  return value ? new Date(value).toLocaleString(undefined, { timeZoneName: "short" }) : "—";
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/** Value for an `<input type="date">`: the viewer's local calendar date. */
export function localDateInputValue(date: Date = new Date()): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

/**
 * Value for an `<input type="datetime-local">` in the viewer's local time
 * (AUD-032). `toISOString()` is UTC, which in India is 5 h 30 min behind the
 * clock on the wall, so it must never be used to pre-fill a local input.
 */
export function localDateTimeInputValue(date: Date = new Date()): string {
  return `${localDateInputValue(date)}T${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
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
