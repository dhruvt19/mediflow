import Link from "next/link";

const SECTIONS = [
  { key: "overview", label: "Overview" },
  { key: "medications", label: "Medication history" },
  { key: "files", label: "Files" },
  { key: "billing", label: "Billing" },
  { key: "counselling", label: "Counselling" },
] as const;

type SectionKey = (typeof SECTIONS)[number]["key"];

interface PatientSectionNavProps {
  patientId: string;
  current: SectionKey;
}

/**
 * The sections of one patient's record.
 *
 * Purely presentational: every section page renders it, so moving between
 * them never means going back to the patient list first. Which sections a
 * given user may open is decided by the backend, not here — a link that leads
 * to a 403 or a 404 is still the correct outcome.
 */
export function PatientSectionNav({ patientId, current }: PatientSectionNavProps) {
  return (
    <nav className="main-nav" aria-label="Patient record sections">
      {SECTIONS.map((section) => (
        <Link
          key={section.key}
          href={hrefFor(section.key, patientId)}
          aria-current={section.key === current ? "page" : undefined}
        >
          {section.label}
        </Link>
      ))}
    </nav>
  );
}

function hrefFor(section: SectionKey, patientId: string): string {
  return section === "overview"
    ? `/dashboard/patients/${patientId}`
    : `/dashboard/patients/${patientId}/${section}`;
}
