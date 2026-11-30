"use client";

import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { clientFetch } from "@/lib/client-transport";
import type { KnowledgeRetrieveResponse, KnowledgeStrategy } from "@/lib/types";

const EXAMPLES: { label: string; query: string }[] = [
  { label: "C. difficile isolation", query: "soap and water after C. difficile contact isolation" },
  { label: "Low blood sugar", query: "low blood sugar in an adult who cannot swallow juice" },
  { label: "Stroke signs", query: "sudden facial droop and speech that is newly unintelligible" },
  { label: "Off-topic: ankle sprain", query: "ankle sprain during football with swelling" },
];

const STRATEGY_LABEL: Record<KnowledgeStrategy, string> = {
  hybrid: "Hybrid (keyword + semantic, re-ranked)",
  semantic: "Semantic only (vector)",
  lexical: "Keyword only (BM25)",
};

function score(value: number | null): string {
  return value === null ? "—" : value.toFixed(2);
}

/** Interactive retrieval over the protocol corpus, showing every ranking signal. */
export function KnowledgeSearch() {
  const [query, setQuery] = useState(EXAMPLES[0].query);
  const [strategy, setStrategy] = useState<KnowledgeStrategy>("hybrid");
  const [topK, setTopK] = useState(5);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<KnowledgeRetrieveResponse | null>(null);

  async function search(event?: FormEvent) {
    event?.preventDefault();
    if (loading || !query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const response = await clientFetch("/api/knowledge/retrieve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: query.trim(), strategy, top_k: topK }),
      });
      const body = await response.json();
      if (!response.ok) {
        setResult(null);
        setError(typeof body?.message === "string" ? body.message : "Knowledge search failed.");
      } else {
        setResult(body as KnowledgeRetrieveResponse);
      }
    } catch {
      setResult(null);
      setError("Knowledge search failed. Check that the search services are running.");
    } finally {
      setLoading(false);
    }
  }

  const meta = result?.retrieval_metadata;

  return (
    <div className="stack knowledge-fill">
      <section className="card">
        <form className="form" onSubmit={search} aria-label="Knowledge search">
          <label>
            Question or clinical situation
            <textarea rows={2} value={query} onChange={(event) => setQuery(event.target.value)} />
          </label>
          <div className="form-row">
            <label>
              Retrieval strategy
              <select
                value={strategy}
                onChange={(event) => setStrategy(event.target.value as KnowledgeStrategy)}
              >
                {(Object.keys(STRATEGY_LABEL) as KnowledgeStrategy[]).map((key) => (
                  <option key={key} value={key}>
                    {STRATEGY_LABEL[key]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Results
              <select value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
                {[3, 5, 10].map((value) => (
                  <option key={value} value={value}>
                    Top {value}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="button-row">
            <Button type="submit" disabled={loading || !query.trim()}>
              {loading ? "Searching…" : "Search protocols"}
            </Button>
            {EXAMPLES.map((example) => (
              <Button
                key={example.label}
                type="button"
                variant="ghost"
                disabled={loading}
                onClick={() => setQuery(example.query)}
              >
                {example.label}
              </Button>
            ))}
          </div>
        </form>
        <ErrorBanner message={error} />
      </section>

      {result && meta && (
        <section className="card knowledge-results" aria-label="Search results">
          <p className="field-hint">
            {meta.evidence_found ? `${result.results.length} relevant passage(s)` : "No relevant protocol found"}
            {" · "}
            {STRATEGY_LABEL[meta.strategy as KnowledgeStrategy] ?? meta.strategy}
            {" · "}candidates: {meta.semantic_candidate_count} semantic, {meta.lexical_candidate_count}{" "}
            keyword, {meta.fused_candidate_count} fused
            {meta.reranked && meta.min_rerank_score !== null && meta.min_rerank_score !== undefined
              ? ` · ${meta.below_threshold_count ?? 0} below relevance threshold (${meta.min_rerank_score})`
              : ""}
            {" · "}
            {Math.round(meta.latency_ms)} ms
          </p>
          <p className="field-hint mono">
            embeddings {meta.embedding_model} ({meta.embedding_dimension}-d)
            {meta.reranker_model ? ` · re-ranker ${meta.reranker_model}` : ""} · RRF k={meta.rrf_k}
          </p>

          {!meta.evidence_found && (
            <p>
              None of the hospital protocols is relevant to this question, so nothing is returned
              rather than showing unrelated documents.
            </p>
          )}

          <ol className="evidence-list">
            {result.results.map((passage) => (
              <li className="evidence-item" key={passage.chunk_id}>
                <div className="evidence-title">
                  #{passage.final_rank} {passage.title}
                  {passage.section ? ` — ${passage.section}` : ""}
                </div>
                <div className="evidence-meta">
                  <span className="mono">{passage.source_reference}</span> · re-rank{" "}
                  {score(passage.rerank_score)} · semantic {score(passage.semantic_score)} · keyword{" "}
                  {score(passage.lexical_score)} · fusion {passage.fusion_score.toFixed(4)}
                </div>
                <details>
                  <summary>Passage text</summary>
                  <p className="doc-content">{passage.text}</p>
                </details>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
