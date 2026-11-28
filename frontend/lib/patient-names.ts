/**
 * Server-only helper: resolve patient display names for one visible page of
 * list rows. An unresolvable (or unreadable) record is simply absent from the
 * map and renders as "—" — names are never fabricated.
 */

import "server-only";

import { apiGet } from "@/lib/api";
import type { Patient } from "@/lib/types";

export function patientDisplayName(patient: Pick<Patient, "first_name" | "last_name">): string {
  return `${patient.last_name}, ${patient.first_name}`;
}

/** The backend's per-request cap for `GET /patients/names`. */
const NAMES_PER_REQUEST = 100;

interface PatientNameList {
  items: Pick<Patient, "id" | "first_name" | "last_name">[];
}

/**
 * Display names for the rows of one page in one backend request (AUD-044).
 *
 * This used to fetch every patient separately - one round trip (and one
 * access-audit write) per row. The batch endpoint applies the same access
 * rule in a single query and audits the patients shown in one insert.
 */
export async function resolvePatientNames(patientIds: string[]): Promise<Map<string, string>> {
  const uniqueIds = [...new Set(patientIds)];
  const names = new Map<string, string>();
  for (let start = 0; start < uniqueIds.length; start += NAMES_PER_REQUEST) {
    const query = new URLSearchParams();
    for (const id of uniqueIds.slice(start, start + NAMES_PER_REQUEST)) query.append("ids", id);
    const result = await apiGet<PatientNameList>(`/api/v1/patients/names?${query.toString()}`);
    if (!result.ok || !result.data) continue;
    for (const patient of result.data.items) {
      names.set(patient.id, patientDisplayName(patient));
    }
  }
  return names;
}
