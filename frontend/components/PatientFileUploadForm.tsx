"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useUploadMutation } from "@/lib/use-upload-mutation";
import type { PatientFile, PatientFileCategory } from "@/lib/types";

const CATEGORY_OPTIONS: PatientFileCategory[] = [
  "medication",
  "lab_result",
  "imaging",
  "referral",
  "consent",
  "other",
];

interface PatientFileUploadFormProps {
  patientId: string;
}

/**
 * Attach a file to a patient's record.
 *
 * The chosen file's name travels as display metadata (`original_filename`)
 * and never influences where the bytes are written — the backend generates the
 * storage name itself. The client does not validate the file type or size
 * beyond what the browser gives it: the backend is the sole authority on both,
 * and its decision is what this form reports back.
 */
export function PatientFileUploadForm({ patientId }: PatientFileUploadFormProps) {
  const router = useRouter();
  const { upload, loading, error } = useUploadMutation<PatientFile>();

  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState<PatientFileCategory>("medication");
  const [description, setDescription] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;

    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    form.append("original_filename", file.name);
    if (description.trim()) form.append("description", description.trim());

    const result = await upload(`/api/patients/${patientId}/files`, form);
    if (result) {
      setFile(null);
      setDescription("");
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        File
        <input
          type="file"
          required
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <label>
        Category
        <select
          value={category}
          onChange={(event) => setCategory(event.target.value as PatientFileCategory)}
        >
          {CATEGORY_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {option.replace(/_/g, " ")}
            </option>
          ))}
        </select>
      </label>
      <label>
        Description <span className="field-hint">(optional)</span>
        <input value={description} onChange={(event) => setDescription(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading || !file}>
        {loading ? "Uploading..." : "Attach file"}
      </button>
    </form>
  );
}
