import { redirect } from "next/navigation";

import { KnowledgeSearch } from "@/components/knowledge/KnowledgeSearch";
import { getCurrentUser } from "@/lib/session";

export default async function KnowledgeSearchPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  return (
    <main className="page-wide">
      <div className="page-header">
        <div>
          <h1>Knowledge search</h1>
          <p className="muted">
            Hybrid retrieval over the hospital protocol library: keyword (Elasticsearch BM25) and
            semantic (Qdrant, bge-small embeddings) results fused with reciprocal rank fusion, then
            re-ranked by a cross-encoder. Results below the relevance threshold are not returned.
          </p>
        </div>
      </div>
      <KnowledgeSearch />
    </main>
  );
}
