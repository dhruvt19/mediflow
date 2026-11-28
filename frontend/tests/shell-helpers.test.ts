import { describe, expect, it } from "vitest";

import { buildBreadcrumbs } from "@/lib/breadcrumbs";
import { initialsOf } from "@/lib/initials";

const PATIENT_ID = "e16f45f7-0000-4000-8000-000000000001";
const INVOICE_ID = "a0b1c2d3-0000-4000-8000-000000000002";
const ENCOUNTER_ID = "c0ffee00-0000-4000-8000-000000000003";

describe("buildBreadcrumbs", () => {
  it("returns nothing outside the dashboard", () => {
    expect(buildBreadcrumbs("/login")).toEqual([]);
    expect(buildBreadcrumbs("/")).toEqual([]);
  });

  it("labels the dashboard root", () => {
    expect(buildBreadcrumbs("/dashboard")).toEqual([{ label: "Dashboard", href: "/dashboard" }]);
  });

  it("uses the navigation label for top-level sections", () => {
    expect(buildBreadcrumbs("/dashboard/documents").at(-1)).toEqual({
      label: "Review queue",
      href: "/dashboard/documents",
    });
  });

  it("labels record ids by what they identify and never shows the id", () => {
    const crumbs = buildBreadcrumbs(`/dashboard/patients/${PATIENT_ID}/billing/${INVOICE_ID}`);
    expect(crumbs.map((crumb) => crumb.label)).toEqual([
      "Dashboard",
      "Patients",
      "Patient",
      "Billing",
      "Invoice",
    ]);
    expect(crumbs.some((crumb) => crumb.label.includes(PATIENT_ID))).toBe(false);
    expect(crumbs[2].href).toBe(`/dashboard/patients/${PATIENT_ID}`);
  });

  it("only links intermediate crumbs that are real pages", () => {
    const crumbs = buildBreadcrumbs(`/dashboard/encounters/${ENCOUNTER_ID}/documents/new`);
    const documents = crumbs.find((crumb) => crumb.label === "Documents");
    expect(documents?.href).toBeNull();
    expect(crumbs.find((crumb) => crumb.label === "Encounter")?.href).toBe(
      `/dashboard/encounters/${ENCOUNTER_ID}`,
    );
  });
});

describe("initialsOf", () => {
  it("takes the first and last words", () => {
    expect(initialsOf("Nisha Presentation")).toBe("NP");
    expect(initialsOf("Asha Mary Rao")).toBe("AR");
  });

  it("skips honorifics", () => {
    expect(initialsOf("Dr. Asha Rao")).toBe("AR");
  });

  it("handles single names and blanks", () => {
    expect(initialsOf("madonna")).toBe("M");
    expect(initialsOf("   ")).toBe("?");
  });
});
