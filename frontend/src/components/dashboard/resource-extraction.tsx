"use client";

import { useEffect, useState } from "react";
import {
  getExtraction,
  getExtractedVersion,
  startExtraction,
  type ExtractedVersion,
  type ExtractionStatus,
} from "@/lib/resources-api";

export function ResourceExtraction({ accessToken, resourceId }: {
  accessToken: string;
  resourceId: string;
}) {
  const [status, setStatus] = useState<ExtractionStatus | null>(null);
  const [version, setVersion] = useState<ExtractedVersion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function poll() {
      try {
        const result = await getExtraction(accessToken, resourceId);
        if (!active) return;
        setStatus(result);
        setError(null);
        if (result.status === "running" || result.status === "queued") {
          timer = setTimeout(poll, 2000);
        }
      } catch {
        if (active) setError("Could not load extraction status.");
      }
    }
    void poll();
    return () => { active = false; if (timer) clearTimeout(timer); };
  }, [accessToken, resourceId, status?.status]);

  async function extract() {
    setPending(true);
    setError(null);
    try {
      setStatus(await startExtraction(accessToken, resourceId, status?.run_id ?? null));
    } catch {
      setError("Extraction could not be completed. Check the status and try again.");
      try { setStatus(await getExtraction(accessToken, resourceId)); } catch { /* Keep the error. */ }
    } finally {
      setPending(false);
    }
  }

  async function view() {
    if (!status?.version_id) return;
    try {
      setVersion(await getExtractedVersion(accessToken, resourceId, status.version_id));
      setError(null);
    } catch {
      setError("Could not load extracted text.");
    }
  }

  const active = pending || status?.status === "running" || status?.status === "queued";
  return (
    <div className="w-full space-y-2 text-sm">
      <p role="status" className="text-muted">
        {!status ? "Loading extraction status…" : active ? "Extracting…" :
          status.status === "failed" ? `Extraction failed: ${status.failure_code ?? "unknown"}` :
            status.status === "interrupted" ? "Extraction was interrupted." :
              status.status === "succeeded" ? "Text extracted." : "Text not extracted yet."}
      </p>
      {error && <p role="alert" className="text-red-600">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-secondary text-sm" disabled={!status || active}
          onClick={() => void extract()}>
          {status?.status === "failed" || status?.status === "interrupted" ? "Retry extraction" :
            status?.status === "succeeded" ? "Refresh text" : "Extract text"}
        </button>
        {status?.version_id && <button type="button" className="btn btn-secondary text-sm"
          onClick={() => void view()}>View text</button>}
      </div>
      {version && <div className="rounded-lg bg-paper p-4">
        {version.fetched_at && <p className="text-muted">Fetched {new Date(version.fetched_at).toLocaleString()}</p>}
        {typeof version.metadata.final_url === "string" && <p className="break-all text-muted">{version.metadata.final_url}</p>}
        <pre className="mt-2 whitespace-pre-wrap break-words font-sans">{version.text}</pre>
      </div>}
    </div>
  );
}
