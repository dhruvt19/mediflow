"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { SearchPicker } from "@/components/ui/SearchPicker";
import { doctorItemOption, doctorOption, patientItemOption, patientOption } from "@/lib/picker-options";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Encounter, Patient, UserSummary } from "@/lib/types";

const DOCTOR_FILTER = { role: "doctor" };

interface EncounterFormProps {
  patients: Patient[];
  doctors: UserSummary[];
  initialPatientId?: string;
}

export function EncounterForm({ patients, doctors, initialPatientId }: EncounterFormProps) {
  const router = useRouter();
  const { mutate, loading, error, setError } = useJsonMutation<Encounter>();

  const [patientId, setPatientId] = useState(initialPatientId ?? "");
  const [doctorId, setDoctorId] = useState("");
  const [reason, setReason] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // The pickers hold ids, not typed text: make sure both were chosen (AUD-033).
    if (!patientId || !doctorId) {
      setError("Choose a patient and a doctor from the search results.");
      return;
    }

    const result = await mutate("/api/encounters", "POST", {
      patient_id: patientId,
      assigned_doctor_id: doctorId,
      reason,
    });

    if (result) {
      router.push(`/dashboard/encounters/${result.id}`);
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <SearchPicker
        label="Patient"
        endpoint="/api/patients"
        toOption={patientItemOption}
        initialOptions={patients.map(patientOption)}
        value={patientId}
        onChange={setPatientId}
        placeholder="Search by name"
        required
      />
      <SearchPicker
        label="Assigned doctor"
        endpoint="/api/users"
        params={DOCTOR_FILTER}
        toOption={doctorItemOption}
        initialOptions={doctors.map(doctorOption)}
        value={doctorId}
        onChange={setDoctorId}
        placeholder="Search by name or email"
        required
      />
      <label>
        Reason
        <input required value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Creating…" : "Create encounter"}
      </button>
    </form>
  );
}
