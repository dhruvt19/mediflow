"use client";

import Button from "@mui/material/Button";
import CircularProgress from "@mui/material/CircularProgress";
import MenuItem from "@mui/material/MenuItem";
import TextField from "@mui/material/TextField";
import { Contact, IdCard } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { notifySuccess } from "@/lib/alerts";
import { localDateInputValue } from "@/lib/format";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Patient, Sex } from "@/lib/types";

const SEX_OPTIONS: { value: Sex; label: string }[] = [
  { value: "female", label: "Female" },
  { value: "male", label: "Male" },
  { value: "other", label: "Other" },
  { value: "unspecified", label: "Unspecified" },
];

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
  /** Where "Cancel" returns to; no cancel button when omitted. */
  cancelHref?: string;
  /**
   * Starting values for a new patient, e.g. what the intake's identify step
   * already captured (AUD-048), so the same details are not typed twice.
   * Ignored when `patient` is given.
   */
  initialValues?: Partial<Pick<Patient, "first_name" | "last_name" | "date_of_birth" | "phone_number" | "email">>;
}

/**
 * Patient demographics form (Material UI fields), shared by the Add
 * patient page, the Edit patient page and the intake workflow.
 *
 * Required fields are enforced by the browser and re-validated by the API;
 * the API's message is shown inline if it rejects the submission.
 */
export function PatientForm({
  mode,
  patient,
  submitPath,
  onSaved,
  submitLabel,
  cancelHref,
  initialValues,
}: PatientFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Patient>();

  const start = patient ?? initialValues ?? {};
  const [firstName, setFirstName] = useState(start.first_name ?? "");
  const [lastName, setLastName] = useState(start.last_name ?? "");
  const [dateOfBirth, setDateOfBirth] = useState(start.date_of_birth ?? "");
  const [sex, setSex] = useState<Sex>(patient?.sex ?? "unspecified");
  const [phoneNumber, setPhoneNumber] = useState(start.phone_number ?? "");
  const [email, setEmail] = useState(start.email ?? "");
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
    const result = await mutate(
      target,
      mode === "create" ? "POST" : "PATCH",
      // Edits name the version they were made against; a stale one is a 409 (AUD-050).
      mode === "create" || !patient ? payload : { ...payload, version: patient.version }
    );
    if (!result) return;

    if (onSaved) {
      onSaved();
      return;
    }
    void notifySuccess(
      mode === "create" ? "Patient added" : "Changes saved",
      `${result.first_name} ${result.last_name}`,
    );
    router.push(`/dashboard/patients/${result.id}`);
    router.refresh();
  }

  // Latest allowed date of birth: today on the local calendar, not in UTC.
  const today = localDateInputValue();
  const defaultLabel = mode === "create" ? "Add patient" : "Save changes";

  return (
    <form className="mui-form" onSubmit={handleSubmit} aria-busy={loading}>
      <FormSection icon={<IdCard size={17} aria-hidden="true" />} title="Identity">
        <TextField
          label="First name"
          required
          autoComplete="off"
          value={firstName}
          onChange={(event) => setFirstName(event.target.value)}
        />
        <TextField
          label="Last name"
          required
          autoComplete="off"
          value={lastName}
          onChange={(event) => setLastName(event.target.value)}
        />
        <TextField
          label="Date of birth"
          type="date"
          required
          value={dateOfBirth}
          onChange={(event) => setDateOfBirth(event.target.value)}
          slotProps={{ inputLabel: { shrink: true }, htmlInput: { max: today } }}
        />
        <TextField
          select
          label="Sex"
          value={sex}
          onChange={(event) => setSex(event.target.value as Sex)}
        >
          {SEX_OPTIONS.map((option) => (
            <MenuItem key={option.value} value={option.value}>
              {option.label}
            </MenuItem>
          ))}
        </TextField>
      </FormSection>

      <FormSection icon={<Contact size={17} aria-hidden="true" />} title="Contact">
        <TextField
          label="Phone number"
          required
          type="tel"
          value={phoneNumber}
          onChange={(event) => setPhoneNumber(event.target.value)}
        />
        <TextField
          label="Email"
          type="email"
          helperText="Optional"
          value={email ?? ""}
          onChange={(event) => setEmail(event.target.value)}
        />
        <TextField
          label="Address"
          helperText="Optional"
          className="mui-form-wide"
          multiline
          minRows={2}
          value={address ?? ""}
          onChange={(event) => setAddress(event.target.value)}
        />
      </FormSection>

      <ErrorBanner message={error} />

      <div className="mui-form-actions">
        {cancelHref && (
          <Button variant="outlined" href={cancelHref} disabled={loading}>
            Cancel
          </Button>
        )}
        <Button
          type="submit"
          variant="contained"
          disabled={loading}
          startIcon={loading ? <CircularProgress size={14} color="inherit" /> : undefined}
        >
          {loading ? "Saving…" : (submitLabel ?? defaultLabel)}
        </Button>
      </div>
    </form>
  );
}

function FormSection({
  icon,
  title,
  children,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
}) {
  return (
    <fieldset className="mui-form-section">
      <legend>
        {icon}
        {title}
      </legend>
      <div className="mui-form-grid">{children}</div>
    </fieldset>
  );
}
