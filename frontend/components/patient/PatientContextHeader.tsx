import { formatAge } from "@/lib/format";
import type { Patient } from "@/lib/types";

/**
 * Persistent patient identity strip. Every patient-scoped screen renders
 * this at the top so the user can never lose track of whose record they
 * are working in. Contains only fields the API actually returns — there is
 * no MRN in the data model, so the patient id is shown (truncated,
 * monospace) as the record identifier.
 */
export function PatientContextHeader({ patient }: { patient: Patient }) {
  const age = formatAge(patient.date_of_birth);

  return (
    <div className="record-head" aria-label="Patient context">
      <div className="record-head-top">
        <div>
          <div className="record-title">
            {patient.last_name}, {patient.first_name}
          </div>
          <div className="record-meta">
            <span>
              DOB {patient.date_of_birth}
              {age !== null && ` · ${age}y`}
            </span>
            <span style={{ textTransform: "capitalize" }}>{patient.sex}</span>
            <span>{patient.phone_number}</span>
            <span className="mono" title={`Patient record ${patient.id}`}>
              ID {patient.id.slice(0, 8)}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
