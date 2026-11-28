/**
 * Money and size formatting tests.
 *
 * The point of `parseMinorUnits` is that it never goes through a float. These
 * cases are the ones that actually break in production: a two-decimal price
 * that silently becomes 1233 when multiplied by 100 in binary floating point.
 */

import { afterEach, describe, expect, it } from "vitest";

import {
  formatDateTime,
  formatFileSize,
  formatMoney,
  localDateInputValue,
  localDateTimeInputValue,
  parseMinorUnits,
} from "@/lib/format";

describe("parseMinorUnits", () => {
  it("parses two decimal places exactly", () => {
    // 12.34 * 100 === 1233.9999999999998 in binary floating point.
    expect(parseMinorUnits("12.34")).toBe(1234);
    expect(parseMinorUnits("0.10")).toBe(10);
    expect(parseMinorUnits("0.01")).toBe(1);
  });

  it("pads a short fraction rather than dropping it", () => {
    expect(parseMinorUnits("12.3")).toBe(1230);
    expect(parseMinorUnits("12.")).toBe(1200);
  });

  it("treats a whole number as major units", () => {
    expect(parseMinorUnits("12")).toBe(1200);
  });

  it("treats blank as zero", () => {
    expect(parseMinorUnits("")).toBe(0);
    expect(parseMinorUnits("   ")).toBe(0);
  });

  it.each(["1,234.56", "1e3", "-1.23", "+1", "12.345", "1.2.3", "NaN", "Infinity", "€12", "1 00", "."])("rejects invalid or ambiguous text: %s", (value) => {
    expect(() => parseMinorUnits(value)).toThrow();
  });

  it("uses the selected currency scale without rounding", () => {
    expect(parseMinorUnits("1234", "JPY")).toBe(1234);
    expect(parseMinorUnits("1.234", "KWD")).toBe(1234);
    expect(() => parseMinorUnits("1.0", "JPY")).toThrow();
    expect(() => parseMinorUnits("1.2345", "KWD")).toThrow();
    expect(() => parseMinorUnits("1", "ZZZ")).toThrow();
  });

  it("accepts the exact safe boundary and rejects its successor", () => {
    expect(parseMinorUnits("90071992547409.91")).toBe(Number.MAX_SAFE_INTEGER);
    expect(() => parseMinorUnits("90071992547409.92")).toThrow();
  });
});

describe("formatMoney", () => {
  it("renders minor units at the currency's own scale", () => {
    expect(formatMoney(1234, "USD")).toContain("12.34");
  });

  it("renders zero", () => {
    expect(formatMoney(0, "USD")).toContain("0.00");
  });

  it("renders zero- and three-decimal currencies", () => {
    expect(formatMoney(1234, "JPY")).toMatch(/1,?234/);
    expect(formatMoney(1234, "JPY")).not.toContain("12.34");
    expect(formatMoney(1234, "KWD")).toContain("1.234");
  });

  it("keeps every minor unit at the largest supported total", () => {
    expect(formatMoney(Number.MAX_SAFE_INTEGER, "USD")).toContain("90,071,992,547,409.91");
    expect(formatMoney(Number.MAX_SAFE_INTEGER, "KWD")).toContain("9,007,199,254,740.991");
    expect(formatMoney(-1, "USD")).toContain("-$0.01");
  });

  it("labels unsupported legacy amounts without crashing or guessing a scale", () => {
    expect(formatMoney(1234, "ZZZ")).toContain("1234 minor units (unsupported currency)");
    expect(formatMoney(Number.MAX_SAFE_INTEGER + 1, "USD")).toContain("outside supported precision");
  });
});

describe("formatFileSize", () => {
  it("renders bytes without a unit conversion", () => {
    expect(formatFileSize(512)).toBe("512 B");
  });

  it("renders kilobytes and megabytes", () => {
    expect(formatFileSize(2048)).toBe("2.0 KB");
    expect(formatFileSize(5 * 1024 * 1024)).toBe("5.0 MB");
  });
});

describe("local input values (AUD-032)", () => {
  const originalTz = process.env.TZ;

  afterEach(() => {
    process.env.TZ = originalTz;
  });

  it("uses the local calendar and clock, not UTC", () => {
    process.env.TZ = "Asia/Kolkata";
    const instant = new Date("2026-11-26T20:00:00Z"); // 01:30 on 27 Nov in India
    expect(localDateInputValue(instant)).toBe("2026-11-27");
    expect(localDateTimeInputValue(instant)).toBe("2026-11-27T01:30");
  });

  it("labels formatted date-times with their time zone", () => {
    process.env.TZ = "Asia/Kolkata";
    expect(formatDateTime("2026-11-27T06:30:00Z")).toMatch(/GMT\+5:30|IST/);
    expect(formatDateTime(null)).toBe("—");
  });
});
