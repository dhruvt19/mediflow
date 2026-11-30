/**
 * AUD-014: a record opened under `/dashboard/patients/{patientId}/…` must
 * belong to that patient. The backend authorises the record itself but cannot
 * see the URL it is rendered under, so a detail page that fetched both the
 * patient and the record compares them before rendering either. A mismatch is
 * treated as "not found" so one patient's invoice, medication or counselling
 * record is never shown (or acted on) inside another patient's tabs.
 */
export function belongsToPatient(
  record: { patient_id: string },
  patient: { id: string }
): boolean {
  return record.patient_id.toLowerCase() === patient.id.toLowerCase();
}
