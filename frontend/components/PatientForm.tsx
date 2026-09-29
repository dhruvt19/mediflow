"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Patient, Sex } from "@/lib/types";

const SEX_OPTIONS: Sex[] = ["female", "male", "other", "unspecified"];

interface PatientFormProps {
  mode: "create" | "edit";
  patient?: Patient;
  /**
   * Alternative submission target, used by the Phase 11A intake workflow
   * which persists demographics as part of an intake session rather than
   * through the standalone patient endpoints. Defaults to the Phase 2
   * patient routes so existing callers are unaffected.
   */
  submitPath?: string;
  /** Called instead of navigating to the patient page when provided. */
  onSaved?: () => void;
  submitLabel?: string;
}

export function PatientForm({
  mode,
  patient,
  submitPath,
  onSaved,
  submitLabel,
}: PatientFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Patient>();

  const [firstName, setFirstName] = useState(patient?.first_name ?? "");
  const [lastName, setLastName] = useState(patient?.last_name ?? "");
  const [dateOfBirth, setDateOfBirth] = useState(patient?.date_of_birth ?? "");
  const [sex, setSex] = useState<Sex>(patient?.sex ?? "unspecified");
  const [phoneNumber, setPhoneNumber] = useState(patient?.phone_number ?? "");
  const [email, setEmail] = useState(patient?.email ?? "");
  const [address, setAddress] = useState(patient?.address ?? "");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const payload = {
      first_name: firstName,
      last_name: lastName,
      date_of_birth: dateOfBirth,
      sex,
      phone_number: phoneNumber,
      email: email.trim() ? email.trim() : null,
      address: address.trim() ? address.trim() : null,
    };

    const target =
      submitPath ?? (mode === "create" ? "/api/patients" : `/api/patients/${patient?.id}`);
    const result = await mutate(target, mode === "create" ? "POST" : "PATCH", payload);

    if (result) {
      if (onSaved) {
        onSaved();
      } else {
        router.push(`/dashboard/patients/${result.id}`);
        router.refresh();
      }
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        First name
        <input required value={firstName} onChange={(event) => setFirstName(event.target.value)} />
      </label>
      <label>
        Last name
        <input required value={lastName} onChange={(event) => setLastName(event.target.value)} />
      </label>
      <label>
        Date of birth
        <input
          type="date"
          required
          value={dateOfBirth}
          onChange={(event) => setDateOfBirth(event.target.value)}
        />
      </label>
      <label>
        Sex
        <select value={sex} onChange={(event) => setSex(event.target.value as Sex)}>
          {SEX_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      </label>
      <label>
        Phone number
        <input
          required
          value={phoneNumber}
          onChange={(event) => setPhoneNumber(event.target.value)}
        />
      </label>
      <label>
        Email <span className="field-hint">(optional)</span>
        <input type="email" value={email ?? ""} onChange={(event) => setEmail(event.target.value)} />
      </label>
      <label>
        Address <span className="field-hint">(optional)</span>
        <input value={address ?? ""} onChange={(event) => setAddress(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving..." : (submitLabel ?? (mode === "create" ? "Create patient" : "Save changes"))}
      </button>
    </form>
  );
}
