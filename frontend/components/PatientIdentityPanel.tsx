"use client";

import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type {
  PatientIdentity,
  PatientMatchCandidate,
  PatientMatchResult,
} from "@/lib/types";

interface PatientIdentityPanelProps {
  onResolved: (
    match: PatientMatchResult,
    resolvedPatientId: string | null,
    identity: PatientIdentity
  ) => void;
}

/**
 * Step 1 of the intake workflow: identify who this patient is.
 *
 * The panel surfaces the three possible outcomes explicitly - existing
 * patient, new patient, or ambiguous - and never turns an ambiguous match
 * into an existing one automatically. A human must pick a candidate.
 */
export function PatientIdentityPanel({ onResolved }: PatientIdentityPanelProps) {
  const { mutate, loading, error } = useJsonMutation<PatientIdentifyResponse>();

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [email, setEmail] = useState("");
  const [match, setMatch] = useState<PatientMatchResult | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [registerAsNew, setRegisterAsNew] = useState(false);

  function identity(): PatientIdentity {
    return {
      first_name: firstName.trim() || null,
      last_name: lastName.trim() || null,
      date_of_birth: dateOfBirth || null,
      phone_number: phoneNumber.trim() || null,
      email: email.trim() || null,
    };
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSelected(null);
    setRegisterAsNew(false);
    const result = await mutate("/api/patient-intake/identify", "POST", {
      identity: identity(),
    });
    if (result) setMatch(result.match);
  }

  return (
    <section className="card">
      <h2>Identify patient</h2>
      <p className="muted">
        Enter any identifiers you have. A match is only accepted when a strong
        identifier (phone or email) and the date of birth and last name agree.
      </p>

      <form className="form" onSubmit={handleSubmit}>
        <div className="form-row">
          <label>
            First name
            <input value={firstName} onChange={(event) => setFirstName(event.target.value)} />
          </label>
          <label>
            Last name
            <input value={lastName} onChange={(event) => setLastName(event.target.value)} />
          </label>
        </div>
        <div className="form-row">
          <label>
            Date of birth
            <input
              type="date"
              value={dateOfBirth}
              onChange={(event) => setDateOfBirth(event.target.value)}
            />
          </label>
          <label>
            Phone number
            <input value={phoneNumber} onChange={(event) => setPhoneNumber(event.target.value)} />
          </label>
        </div>
        <label>
          Email <span className="field-hint">(optional)</span>
          <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>

        <ErrorBanner message={error} />

        <button type="submit" disabled={loading}>
          {loading ? "Checking..." : "Identify patient"}
        </button>
      </form>

      {match && (
        <MatchOutcome
          match={match}
          selected={selected}
          registerAsNew={registerAsNew}
          onSelect={(patientId) => {
            setSelected(patientId);
            setRegisterAsNew(patientId === null);
          }}
        />
      )}

      {match && (
        <button
          type="button"
          className="secondary"
          disabled={!canContinue(match, selected, registerAsNew)}
          onClick={() => onResolved(match, resolvePatientId(match, selected, registerAsNew), identity())}
        >
          {match.status === "ambiguous"
            ? "Continue with selected patient"
            : match.status === "matched"
              ? "Continue as returning patient"
              : "Continue as new patient"}
        </button>
      )}
    </section>
  );
}

interface PatientIdentifyResponse {
  match: PatientMatchResult;
}

/**
 * Which patient the caller is continuing with.
 *
 * ``matched`` carries exactly one candidate and the backend requires its id;
 * ``ambiguous`` requires an explicit human choice (or an explicit decision to
 * register as new); ``new`` carries no id at all. The component never invents
 * or accepts an arbitrary patient id - the backend re-validates it against the
 * candidates identity resolution produced.
 */
function resolvePatientId(
  match: PatientMatchResult,
  selected: string | null,
  registerAsNew: boolean
): string | null {
  if (registerAsNew) return null;
  if (match.status === "matched") return match.candidates[0]?.patient_id ?? null;
  return selected;
}

function canContinue(
  match: PatientMatchResult,
  selected: string | null,
  registerAsNew: boolean
): boolean {
  if (match.status === "new") return true;
  if (match.status === "matched") return match.candidates.length === 1;
  return registerAsNew || selected !== null;
}

function MatchOutcome({
  match,
  selected,
  registerAsNew,
  onSelect,
}: {
  match: PatientMatchResult;
  selected: string | null;
  registerAsNew: boolean;
  onSelect: (patientId: string | null) => void;
}) {
  return (
    <div className="card">
      <h3>
        {match.status === "matched"
          ? "Existing patient"
          : match.status === "new"
            ? "New patient"
            : "Ambiguous match"}
      </h3>
      <p className="muted">{match.reason}</p>

      {match.status === "ambiguous" && (
        <>
          <p>
            More than one patient could match. Select the correct record, or
            register a new patient if none of these is right.
          </p>
          <ul className="candidate-list">
            {match.candidates.map((candidate: PatientMatchCandidate) => (
              <li key={candidate.patient_id}>
                <label>
                  <input
                    type="radio"
                    name="candidate"
                    checked={selected === candidate.patient_id}
                    onChange={() => onSelect(candidate.patient_id)}
                  />
                  {candidate.last_name}, {candidate.first_name} &middot; DOB{" "}
                  {candidate.date_of_birth}
                  <span className="field-hint">
                    {" "}
                    matched: {candidate.matched_identifiers.join(", ") || "none"}; did not match:{" "}
                    {candidate.mismatched_identifiers.join(", ") || "none"}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className={registerAsNew ? "secondary selected" : "secondary"}
            aria-pressed={registerAsNew}
            onClick={() => onSelect(null)}
          >
            None of these &mdash; register as a new patient
          </button>
        </>
      )}

      {match.status === "matched" && match.candidates.length === 1 && (
        <p>
          {match.candidates[0].last_name}, {match.candidates[0].first_name} &middot; DOB{" "}
          {match.candidates[0].date_of_birth}
        </p>
      )}
    </div>
  );
}
