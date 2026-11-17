import policy from "./billing-policy.json";

export const billingPolicy = policy;
export const supportedCurrencies = Object.keys(policy.currencies);

export function currencyExponent(currency: string): number {
  if (!Object.hasOwn(policy.currencies, currency)) {
    throw new Error("Unsupported billing currency. Contact an administrator.");
  }
  return policy.currencies[currency as keyof typeof policy.currencies];
}

/** Plain unsigned decimal text only. No rounding, grouping, or exponent notation. */
export function parseMinorUnits(value: string, currency = "USD"): number {
  const digits = currencyExponent(currency);
  const text = value.trim();
  if (!text) return 0;
  if (text.length > 64 || !/^[0-9]+(?:\.[0-9]*)?$/.test(text)) {
    throw new Error("Enter a nonnegative decimal amount without separators or exponent notation.");
  }
  const [whole, fraction = ""] = text.split(".");
  if (fraction.length > digits || (digits === 0 && text.includes("."))) {
    throw new Error(`${currency} allows ${digits} decimal places. No amount was rounded.`);
  }
  const minor = BigInt(whole + fraction.padEnd(digits, "0"));
  if (minor > BigInt(policy.maxSafeMinor)) {
    throw new Error("Amount exceeds the exact supported range.");
  }
  return Number(minor);
}

export function parseBillingAmount(value: string, currency: string, positive = false): number {
  if (positive && !value.trim()) throw new Error("Enter a payment amount greater than zero.");
  const amount = parseMinorUnits(value, currency);
  if (amount > policy.maxInputMinor || (positive && amount === 0)) {
    throw new Error(
      `Amount must be ${positive ? "greater than zero and " : ""}at most ${policy.maxInputMinor} minor units.`
    );
  }
  return amount;
}

/** Format integer and fractional parts independently; never divide money as a float. */
export function formatMoney(amountMinor: number, currency: string): string {
  if (!Number.isSafeInteger(amountMinor)) return `${currency}: amount outside supported precision`;
  if (!Object.hasOwn(policy.currencies, currency)) {
    return `${currency}: ${amountMinor} minor units (unsupported currency)`;
  }
  const digits = currencyExponent(currency);
  const scale = BigInt(10 ** digits);
  const absolute = BigInt(Math.abs(amountMinor));
  const whole = absolute / scale;
  const negative = amountMinor < 0;
  // A negative sub-unit amount still needs a minus sign; BigInt has no -0.
  const signedWhole = negative ? -(whole || BigInt(1)) : whole;
  const formatter = new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  const fraction = digits ? new Intl.NumberFormat(undefined, {
    useGrouping: false,
    minimumIntegerDigits: digits,
    maximumFractionDigits: 0,
  }).format(Number(absolute % scale)) : "";
  return formatter.formatToParts(signedWhole).map((part) => {
    if (part.type === "fraction") return fraction;
    if (part.type === "integer" && negative && whole === BigInt(0)) {
      return new Intl.NumberFormat(undefined).format(0);
    }
    return part.value;
  }).join("");
}
