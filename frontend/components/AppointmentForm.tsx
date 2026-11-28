"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { SearchPicker } from "@/components/ui/SearchPicker";
import { doctorItemOption, doctorOption, patientItemOption, patientOption } from "@/lib/picker-options";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Appointment, Patient, UserSummary } from "@/lib/types";

const DOCTOR_FILTER = { role: "doctor" };

interface AppointmentFormProps {
  patients: Patient[];
  doctors: UserSummary[];
}

export function AppointmentForm({ patients, doctors }: AppointmentFormProps) {
  const router = useRouter();
  const { mutate, loading, error, setError } = useJsonMutation<Appointment>();

  const [patientId, setPatientId] = useState("");
  const [doctorId, setDoctorId] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // The pickers hold ids, not typed text: make sure both were chosen (AUD-033).
    if (!patientId || !doctorId) {
      setError("Choose a patient and a doctor from the search results.");
      return;
    }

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
        label="Doctor"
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
