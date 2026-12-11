"use client";

import { useEffect, useState } from "react";
import {
  getExtraction,
  getExtractedVersion,
  startExtraction,
  type ExtractedVersion,
  type ExtractionStatus,
} from "@/lib/resources-api";

const failureMessages: Record<string, string> = {
  no_text_layer: "No text layer was found. This PDF may need OCR.",
  encrypted_pdf: "This PDF is encrypted and cannot be extracted.",
  no_readable_text: "No readable text was found.",
  browser_verification_required: "This site requires browser verification.",
  authentication_required: "This page requires sign-in.",
  unsupported_source: "Extraction is not available for this source.",
  storage_unavailable: "The original file could not be read.",
  timeout: "The source took too long to respond.",
};

export function ResourceExtraction({ accessToken, resourceId, onStatusChange }: {
  accessToken: string;
  resourceId: string;
  onStatusChange?: (resourceId: string, status: ExtractionStatus) => void;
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
        onStatusChange?.(resourceId, result);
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
  }, [accessToken, onStatusChange, resourceId]);

  async function extract() {
    setPending(true);
    setError(null);
    try {
      const result = await startExtraction(accessToken, resourceId, status?.run_id ?? null);
      setStatus(result);
      onStatusChange?.(resourceId, result);
    } catch {
      setError("Extraction could not be completed. Check the status and try again.");
      try {
        const current = await getExtraction(accessToken, resourceId);
        setStatus(current);
        onStatusChange?.(resourceId, current);
      } catch { /* Keep the error. */ }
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
          status.status === "failed" ? (failureMessages[status.failure_code ?? ""] ??
            "Extraction failed. Please try again.") :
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
        {Array.isArray(version.metadata.textless_pages) && version.metadata.textless_pages.length > 0 && (
          <p className="text-muted">Some pages have no text layer and may need OCR.</p>
        )}
        {version.metadata.truncated === true && (
          <p className="text-muted">The extracted text was shortened to fit the size limit.</p>
        )}
        <pre className="mt-2 whitespace-pre-wrap break-words font-sans">{version.text}</pre>
      </div>}
    </div>
  );
}
