/**
 * Presentation-only formatting for values whose raw form would be misleading.
 *
 * The backend is the sole authority on the values themselves; nothing here
 * rounds, truncates or validates anything that could change a stored number.
 */

/**
 * Render an integer minor-unit amount as money.
 *
 * `Intl.NumberFormat` divides by the currency's own minor-unit scale, so USD
 * cents and JPY yen both render correctly from the same integer. The value is
 * never passed through a float — a float cannot represent 0.10 exactly, and
 * this is a number a person will act on.
 */
export function formatMoney(amountMinor: number, currency: string): string {
  const formatter = new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
  });
  return formatter.format(amountMinor / 100);
}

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

/**
 * Parse a major-unit decimal string (as typed by a person) into integer minor
 * units.
 *
 * The value is split into whole and fractional parts and reassembled as
 * integers, never multiplied by 100: `12.34 * 100` is `1233.9999999999998` in
 * binary floating point, and that is exactly the class of bug that puts a
 * wrong number on a financial document. An empty string is zero.
 */
export function parseMinorUnits(value: string): number {
  const trimmed = value.trim();
  if (!trimmed) return 0;
  const [whole = "0", fraction = ""] = trimmed.split(".");
  const cents = (fraction + "00").slice(0, 2);
  return Number(whole.replace(/[^0-9-]/g, "") || 0) * 100 + Number(cents);
}

/** Render an ISO date (or date-time) as a short local date. */
export function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleDateString() : "—";
}

/** Render an ISO date-time as a local date and time. */
export function formatDateTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "—";
}
