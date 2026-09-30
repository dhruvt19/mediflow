/**
 * Money and size formatting tests.
 *
 * The point of `parseMinorUnits` is that it never goes through a float. These
 * cases are the ones that actually break in production: a two-decimal price
 * that silently becomes 1233 when multiplied by 100 in binary floating point.
 */

import { describe, expect, it } from "vitest";

import { formatFileSize, formatMoney, parseMinorUnits } from "@/lib/format";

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

  it("ignores grouping separators a person might type", () => {
    expect(parseMinorUnits("1,234.56")).toBe(123456);
  });
});

describe("formatMoney", () => {
  it("renders minor units at the currency's own scale", () => {
    expect(formatMoney(1234, "USD")).toContain("12.34");
  });

  it("renders zero", () => {
    expect(formatMoney(0, "USD")).toContain("0.00");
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
