/**
 * Breadcrumb trail derived from the URL alone.
 *
 * Pure and framework-free so it can be unit tested: the shell's client
 * component feeds it `usePathname()`. Record ids are never shown — a UUID
 * segment is labelled by what it identifies ("Patient", "Encounter") — and
 * a crumb is only a link when that intermediate path is a real page, so the
 * trail never sends anyone to a 404.
 */
export interface Crumb {
  label: string;
  href: string | null;
}

/** Static route segments and their human labels. */
const SEGMENT_LABELS: ReadonlyMap<string, string> = new Map([
  ["dashboard", "Dashboard"],
  ["appointments", "Appointments"],
  ["audit", "Audit trail"],
  ["billing", "Billing"],
  ["counselling", "Counselling"],
  ["documents", "Documents"],
  ["edit", "Edit"],
  ["encounters", "Encounters"],
  ["files", "Files"],
  ["intake", "Intake"],
  ["knowledge", "Knowledge search"],
  ["medications", "Medication history"],
  ["new", "New"],
  ["patients", "Patients"],
]);

/** Top-level sections whose navigation label differs from the segment's. */
const SECTION_LABELS: ReadonlyMap<string, string> = new Map([["documents", "Review queue"]]);

/** What an id segment names, keyed by the collection segment before it. */
const RECORD_LABELS: ReadonlyMap<string, string> = new Map([
  ["appointments", "Appointment"],
  ["billing", "Invoice"],
  ["counselling", "Session"],
  ["documents", "Document"],
  ["encounters", "Encounter"],
  ["intake", "Intake record"],
  ["medications", "Medication record"],
  ["patients", "Patient"],
]);

/**
 * Every routable page under /dashboard, with `:id` for dynamic segments.
 * Mirrors the page.tsx files under app/dashboard.
 */
const ROUTABLE = new Set<string>([
  "/dashboard",
  "/dashboard/appointments",
  "/dashboard/appointments/:id",
  "/dashboard/audit",
  "/dashboard/documents",
  "/dashboard/documents/:id",
  "/dashboard/encounters",
  "/dashboard/encounters/:id",
  "/dashboard/intake",
  "/dashboard/intake/:id",
  "/dashboard/knowledge",
  "/dashboard/patients",
  "/dashboard/patients/:id",
  "/dashboard/patients/:id/billing",
  "/dashboard/patients/:id/billing/:id",
  "/dashboard/patients/:id/counselling",
  "/dashboard/patients/:id/counselling/:id",
  "/dashboard/patients/:id/files",
  "/dashboard/patients/:id/medications",
  "/dashboard/patients/:id/medications/:id",
]);

export function buildBreadcrumbs(pathname: string): Crumb[] {
  const segments = pathname.split("/").filter(Boolean);
  if (segments[0] !== "dashboard") return [];

  const crumbs: Crumb[] = [];
  const pattern: string[] = [];
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    const staticLabel = SEGMENT_LABELS.get(segment);
    pattern.push(staticLabel ? segment : ":id");

    const sectionLabel = index === 1 ? SECTION_LABELS.get(segment) : undefined;
    const label =
      sectionLabel ?? staticLabel ?? RECORD_LABELS.get(segments[index - 1] ?? "") ?? "Record";
    const href = `/${segments.slice(0, index + 1).join("/")}`;
    const routable = ROUTABLE.has(`/${pattern.join("/")}`);
    crumbs.push({ label, href: routable ? href : null });
  }
  return crumbs;
}
