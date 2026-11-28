import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { KnowledgeSearch } from "@/components/knowledge/KnowledgeSearch";

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const metadata = {
  query: "q", strategy: "hybrid", top_k: 5, semantic_candidate_count: 10, lexical_candidate_count: 9,
  fused_candidate_count: 14, reranked: true, final_result_count: 1, evidence_found: true,
  embedding_model: "BAAI/bge-small-en-v1.5", embedding_dimension: 384,
  reranker_model: "cross-encoder/ms-marco-MiniLM-L-6-v2", rrf_k: 60, latency_ms: 812.4,
  min_rerank_score: -5, below_threshold_count: 13,
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("knowledge search", () => {
  it("posts the query and shows ranked passages with every ranking signal", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({
      query: "q",
      results: [{
        chunk_id: "c1", document_id: "contact-isolation-sop", title: "Contact Isolation SOP",
        text: "Use soap and water.", section: "Hand hygiene", source_reference: "contact-isolation-sop@1.0#2",
        semantic_score: 0.81, lexical_score: 12.5, fusion_score: 0.0325, rerank_score: 6.91, final_rank: 1,
      }],
      retrieval_metadata: metadata,
    }));
    vi.stubGlobal("fetch", fetchMock);
    render(<KnowledgeSearch />);
    fireEvent.click(screen.getByRole("button", { name: "Search protocols" }));
    await screen.findByText("#1 Contact Isolation SOP — Hand hygiene");
    expect(screen.getByText(/re-rank 6\.91/)).toBeTruthy();
    expect(screen.getByText(/13 below relevance threshold/)).toBeTruthy();
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toEqual({ query: "soap and water after C. difficile contact isolation", strategy: "hybrid", top_k: 5 });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/knowledge/retrieve");
  });

  it("states plainly when no protocol is relevant", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply({
      query: "q", results: [], retrieval_metadata: { ...metadata, evidence_found: false, final_result_count: 0 },
    })));
    render(<KnowledgeSearch />);
    fireEvent.click(screen.getByRole("button", { name: "Off-topic: ankle sprain" }));
    fireEvent.click(screen.getByRole("button", { name: "Search protocols" }));
    await screen.findByText("No relevant protocol found", { exact: false });
    expect(screen.getByText(/None of the hospital protocols is relevant/)).toBeTruthy();
  });

  it("shows the backend's safe error message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(
      { error_code: "knowledge_backend_unavailable", message: "Qdrant is unavailable.", correlation_id: "x", details: null },
      503,
    )));
    render(<KnowledgeSearch />);
    fireEvent.click(screen.getByRole("button", { name: "Search protocols" }));
    await screen.findByText("Qdrant is unavailable.");
  });
});
