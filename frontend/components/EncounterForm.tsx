"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Encounter, Patient, UserSummary } from "@/lib/types";

interface EncounterFormProps {
  patients: Patient[];
  doctors: UserSummary[];
  initialPatientId?: string;
}

export function EncounterForm({ patients, doctors, initialPatientId }: EncounterFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Encounter>();

  const [patientId, setPatientId] = useState(initialPatientId ?? "");
  const [doctorId, setDoctorId] = useState("");
  const [reason, setReason] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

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
      <label>
        Patient
        <select required value={patientId} onChange={(event) => setPatientId(event.target.value)}>
          <option value="" disabled>
            Select a patient
          </option>
          {patients.map((patient) => (
            <option key={patient.id} value={patient.id}>
              {patient.last_name}, {patient.first_name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Assigned doctor
        <select required value={doctorId} onChange={(event) => setDoctorId(event.target.value)}>
          <option value="" disabled>
            Select a doctor
          </option>
          {doctors.map((doctor) => (
            <option key={doctor.id} value={doctor.id}>
              {doctor.full_name}
            </option>
          ))}
        </select>
      </label>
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
