"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ArtifactReadView } from "@/components/dashboard/knowledge-artifact";
import { getSupabase } from "@/lib/supabase";
import { getArtifactVersion, type ArtifactVersion } from "@/lib/resources-api";
import { recordArtifactUse } from "@/lib/recent-artifacts";

export default function PrivateDocument() {
  const { artifactId, versionId } = useParams<{ artifactId: string; versionId: string }>();
  const [token, setToken] = useState<string | null>(null);
  const [version, setVersion] = useState<ArtifactVersion | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let requestId = 0;
    try {
      const { data: { subscription } } = getSupabase().auth.onAuthStateChange((_event, session) => {
        const current = ++requestId;
        if (!active) return;
        setVersion(null);
        setToken(session?.access_token ?? null);
        if (!session) { setError("Sign in to open this document."); return; }
        setError(null);
        void getArtifactVersion(session.access_token, artifactId, versionId)
          .then((result) => {
            if (active && current === requestId) {
              setVersion(result);
              recordArtifactUse(session.access_token, result.artifact_id);
            }
          })
          .catch(() => { if (active && current === requestId) setError("Could not open this document. Check your account and try again."); });
      });
      return () => { active = false; subscription.unsubscribe(); };
    } catch {
      queueMicrotask(() => { if (active) setError("Sign in to open this document."); });
      return () => { active = false; };
    }
  }, [artifactId, versionId]);

  return <main className="mx-auto max-w-4xl space-y-5 p-5 sm:p-8">
    <a href="/dashboard" className="text-sm text-primary underline">Back to dashboard</a>
    {error && <p role="alert" className="text-sm text-red-600">{error} <a href="/login" className="underline">Sign in</a></p>}
    {!error && !version && <p role="status">Loading document…</p>}
    {version && token && <ArtifactReadView artifact={{ id: artifactId, title: version.content.title, lifecycle_status: "active", latest_version: version }} accessToken={token} />}
  </main>;
}
