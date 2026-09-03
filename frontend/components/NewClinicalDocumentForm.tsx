"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { ClinicalDocument, ClinicalDocumentType } from "@/lib/types";

const DOCUMENT_TYPES: { value: ClinicalDocumentType; label: string }[] = [
  { value: "soap_note", label: "SOAP note" },
  { value: "consultation_summary", label: "Consultation summary" },
  { value: "referral_letter", label: "Referral letter" },
];

export function NewClinicalDocumentForm({ encounterId }: { encounterId: string }) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<ClinicalDocument>();
  const [documentType, setDocumentType] = useState<ClinicalDocumentType>("soap_note");
  const [content, setContent] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const result = await mutate(`/api/encounters/${encounterId}/clinical-documents`, "POST", {
      document_type: documentType,
      content,
    });

    if (result) {
      router.push(`/dashboard/documents/${result.id}`);
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        Document type
        <select
          value={documentType}
          onChange={(event) => setDocumentType(event.target.value as ClinicalDocumentType)}
        >
          {DOCUMENT_TYPES.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Content
        <textarea
          rows={10}
          required
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Creating…" : "Create document"}
      </button>
    </form>
  );
}
