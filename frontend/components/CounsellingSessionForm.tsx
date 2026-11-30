"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { localDateTimeInputValue } from "@/lib/format";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type {
  CounsellingCategory,
  CounsellingFormat,
  CounsellingOutcome,
  CounsellingSession,
} from "@/lib/types";

const CATEGORY_OPTIONS: CounsellingCategory[] = [
  "medication",
  "lifestyle",
  "diet",
  "disease_education",
  "procedure_consent",
  "discharge",
  "other",
];

const FORMAT_OPTIONS: CounsellingFormat[] = ["in_person", "phone", "video", "written"];

const OUTCOME_OPTIONS: CounsellingOutcome[] = [
  "understood",
  "partially_understood",
  "needs_follow_up",
];

interface CounsellingSessionFormProps {
  patientId: string;
  /** Id and name are all the form needs; it never reads anything else. */
  clinicians: { id: string; full_name: string }[];
  /** The signed-in user, preselected as the counsellor. */
  currentUserId: string;
}

/**
 * Record one counselling conversation.
 *
 * Nothing here is inferred. `understanding` is what the counsellor observed,
 * `summary` is what they say happened, and the follow-up flag is a human
 * decision that must name what it is for — the backend rejects a flagged
 * follow-up with no notes, and this form mirrors that rule so the error is
 * caught before a round trip.
 */
export function CounsellingSessionForm({
  patientId,
  clinicians,
  currentUserId,
}: CounsellingSessionFormProps) {
  const router = useRouter();
  const { mutate, loading, error, setError } = useJsonMutation<CounsellingSession>();

  const [topic, setTopic] = useState("");
  const [category, setCategory] = useState<CounsellingCategory>("medication");
  const [format, setFormat] = useState<CounsellingFormat>("in_person");
  // Local wall-clock time, not UTC (AUD-032).
  const [sessionDate, setSessionDate] = useState(() => localDateTimeInputValue());
  const [duration, setDuration] = useState("");
  const [counsellorId, setCounsellorId] = useState(currentUserId);
  const [summary, setSummary] = useState("");
  const [understanding, setUnderstanding] = useState<CounsellingOutcome>("understood");
  const [materials, setMaterials] = useState("");
  const [followUpRequired, setFollowUpRequired] = useState(false);
  const [followUpNotes, setFollowUpNotes] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (followUpRequired && !followUpNotes.trim()) {
      setError("Say what the follow-up is for before flagging one.");
      return;
    }

    const result = await mutate("/api/counselling-sessions", "POST", {
      patient_id: patientId,
      topic: topic.trim(),
      category,
      format,
      session_date: new Date(sessionDate).toISOString(),
      duration_minutes: duration.trim() ? Number(duration) : null,
      counsellor_id: counsellorId,
      summary: summary.trim(),
      understanding,
      materials_provided: materials.trim() ? materials.trim() : null,
      follow_up_required: followUpRequired,
      follow_up_notes: followUpNotes.trim() ? followUpNotes.trim() : null,
    });

    if (result) {
      router.push(`/dashboard/patients/${patientId}/counselling`);
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        Topic
        <input
          required
          placeholder="e.g. Metformin administration and hypoglycaemia"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
        />
      </label>

      <div className="form-row">
        <label>
          Category
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value as CounsellingCategory)}
          >
            {CATEGORY_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
        <label>
          Format
          <select
            value={format}
            onChange={(event) => setFormat(event.target.value as CounsellingFormat)}
          >
            {FORMAT_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="form-row">
        <label>
          When it happened
          <input
            type="datetime-local"
            required
            value={sessionDate}
            onChange={(event) => setSessionDate(event.target.value)}
          />
        </label>
        <label>
          Duration in minutes <span className="field-hint">(optional)</span>
          <input
            type="number"
            min={1}
            max={1440}
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
          />
        </label>
      </div>

      <label>
        Counsellor
        <select
          value={counsellorId}
          onChange={(event) => setCounsellorId(event.target.value)}
        >
          {clinicians.map((clinician) => (
            <option key={clinician.id} value={clinician.id}>
              {clinician.full_name}
            </option>
          ))}
        </select>
      </label>

      <label>
        What was discussed
        <textarea
          required
          value={summary}
          onChange={(event) => setSummary(event.target.value)}
        />
      </label>

      <div className="form-row">
        <label>
          Observed understanding
          <select
            value={understanding}
            onChange={(event) => setUnderstanding(event.target.value as CounsellingOutcome)}
          >
            {OUTCOME_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
        <label>
          Materials provided <span className="field-hint">(optional)</span>
          <input value={materials} onChange={(event) => setMaterials(event.target.value)} />
        </label>
      </div>

      <label>
        <input
          type="checkbox"
          checked={followUpRequired}
          onChange={(event) => setFollowUpRequired(event.target.checked)}
        />
        A follow-up is needed
      </label>

      {followUpRequired && (
        <label>
          What the follow-up is for
          <textarea
            required
            value={followUpNotes}
            onChange={(event) => setFollowUpNotes(event.target.value)}
          />
        </label>
      )}

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving..." : "Record counselling session"}
      </button>
    </form>
  );
}
