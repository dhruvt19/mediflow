/**
 * Server-only helper: resolve patient display names for one visible page of
 * list rows. Bounded by the caller's page size (≤ MAX_LIMIT per request);
 * an unresolvable record is simply absent from the map and renders as "—" —
 * names are never fabricated.
 */

import "server-only";

import { apiGet } from "@/lib/api";
import type { Patient } from "@/lib/types";

export function patientDisplayName(patient: Patient): string {
  return `${patient.last_name}, ${patient.first_name}`;
}

export async function resolvePatientNames(patientIds: string[]): Promise<Map<string, string>> {
  const uniqueIds = [...new Set(patientIds)];
  const entries = await Promise.all(
    uniqueIds.map(async (id) => {
      const result = await apiGet<Patient>(`/api/v1/patients/${id}`);
      if (!result.ok || !result.data) return null;
      return [id, patientDisplayName(result.data)] as const;
    })
  );
  return new Map(entries.filter((entry): entry is NonNullable<typeof entry> => entry !== null));
}
