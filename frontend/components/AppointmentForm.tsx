"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Appointment, Patient, UserSummary } from "@/lib/types";

interface AppointmentFormProps {
  patients: Patient[];
  doctors: UserSummary[];
}

export function AppointmentForm({ patients, doctors }: AppointmentFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Appointment>();

  const [patientId, setPatientId] = useState("");
  const [doctorId, setDoctorId] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const result = await mutate("/api/appointments", "POST", {
      patient_id: patientId,
      doctor_id: doctorId,
      scheduled_start: new Date(start).toISOString(),
      scheduled_end: new Date(end).toISOString(),
      reason,
    });

    if (result) {
      router.push(`/dashboard/appointments/${result.id}`);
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
        Doctor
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
        Start time
        <input
          type="datetime-local"
          required
          value={start}
          onChange={(event) => setStart(event.target.value)}
        />
      </label>
      <label>
        End time
        <input
          type="datetime-local"
          required
          value={end}
          onChange={(event) => setEnd(event.target.value)}
        />
      </label>
      <label>
        Reason
        <input required value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Scheduling…" : "Schedule appointment"}
      </button>
    </form>
  );
}
