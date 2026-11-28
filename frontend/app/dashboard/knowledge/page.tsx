import { BookOpen } from "lucide-react";
import { redirect } from "next/navigation";

import { KnowledgeSearch } from "@/components/knowledge/KnowledgeSearch";
import { PageHeader } from "@/components/layout/PageHeader";
import { getCurrentUser } from "@/lib/session";

export default async function KnowledgeSearchPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  return (
    <div className="page-content page-fill">
      <PageHeader
        icon={BookOpen}
        title="Knowledge search"
        description="Hybrid retrieval over the hospital protocol library: keyword (Elasticsearch BM25) and semantic (Qdrant, bge-small embeddings) results fused with reciprocal rank fusion, then re-ranked by a cross-encoder. Results below the relevance threshold are not returned."
      />
      <KnowledgeSearch />
    </div>
  );
}
