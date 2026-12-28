"use client";

import { useWorkspaceSession } from "../guard";
import { KnowledgeArtifactSection } from "@/components/dashboard/knowledge-artifact";

export default function ArtifactLibrary() {
  const { accessToken } = useWorkspaceSession();
  return <main className="mx-auto w-full max-w-7xl px-4 py-5 sm:px-8 sm:py-8 lg:px-10">
    <div className="workspace-card p-4 sm:p-6">
      <KnowledgeArtifactSection accessToken={accessToken} mode="all" />
    </div>
  </main>;
}
