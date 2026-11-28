import { describe, expect, it } from "vitest";

import {
  DEFAULT_PAGE_SIZE,
  describeRange,
  pageCount,
  parseListParams,
} from "@/lib/list-params";

describe("parseListParams", () => {
  it("defaults to the first page of the default size", () => {
    expect(parseListParams({})).toEqual({ limit: DEFAULT_PAGE_SIZE, offset: 0 });
  });

  it("accepts only the offered page sizes", () => {
    expect(parseListParams({ limit: "25" }).limit).toBe(25);
    expect(parseListParams({ limit: "100" }).limit).toBe(100);
    expect(parseListParams({ limit: "500" }).limit).toBe(DEFAULT_PAGE_SIZE);
    expect(parseListParams({ limit: "abc" }).limit).toBe(DEFAULT_PAGE_SIZE);
  });

  it("rejects negative or junk offsets and snaps to a page boundary", () => {
    expect(parseListParams({ offset: "-20" }).offset).toBe(0);
    expect(parseListParams({ offset: "x" }).offset).toBe(0);
    expect(parseListParams({ limit: "10", offset: "27" }).offset).toBe(20);
  });
});

describe("describeRange", () => {
  it("summarises the visible slice like DataTables", () => {
    expect(describeRange(0, 10, 57)).toBe("Showing 1 to 10 of 57 entries");
    expect(describeRange(50, 7, 57)).toBe("Showing 51 to 57 of 57 entries");
  });

  it("handles empty and single results", () => {
    expect(describeRange(0, 0, 0)).toBe("Showing 0 to 0 of 0 entries");
    expect(describeRange(0, 1, 1)).toBe("Showing 1 to 1 of 1 entry");
  });
});

describe("pageCount", () => {
  it("never returns fewer than one page", () => {
    expect(pageCount(0, 10)).toBe(1);
    expect(pageCount(57, 10)).toBe(6);
    expect(pageCount(50, 25)).toBe(2);
  });
});
