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
  space_embed_unavailable: "The Hugging Face Space did not provide its public page. Try its direct hf.space URL.",
  browser_verification_required: "The site returned a browser verification page. Upload an accessible copy to extract the article.",
  authentication_required: "This page requires sign-in.",
  certificate_error: "The site's security certificate could not be verified.",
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
  const [statusAttempt, setStatusAttempt] = useState(0);
  const processing = status?.status === "running" || status?.status === "queued";
  const pollMode = status === null ? "initial" : processing ? "processing" : null;

  useEffect(() => {
    if (!pollMode) return;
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
        if (!active) return;
        setError("Could not load extraction status.");
        if (pollMode === "processing") timer = setTimeout(poll, 2000);
      }
    }
    if (pollMode === "processing") timer = setTimeout(poll, 2000);
    else void poll();
    return () => { active = false; if (timer) clearTimeout(timer); };
  }, [accessToken, onStatusChange, pollMode, resourceId, statusAttempt]);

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

  const active = pending || processing;
  return (
    <div className="w-full space-y-1.5 text-xs">
      {(!error || status) && <p role="status" className={status?.status === "succeeded" ? "evidence-enter font-medium text-evidence" : "text-muted"}>
        {!status ? "Loading extraction status…" : status.status === "queued" ? "Queued for extraction…" : active ? "Extracting…" :
          status.status === "failed" ? (failureMessages[status.failure_code ?? ""] ??
            "Extraction failed. Please try again.") :
            status.status === "interrupted" ? "Extraction was interrupted." :
              status.status === "succeeded" ? "Text extracted." : "Text not extracted yet."}
      </p>}
      {error && <p role="alert" className="text-red-600">{error}</p>}
      <div className="flex flex-wrap gap-2">
        {!status && error && <button type="button" className="workspace-source-action btn btn-secondary" onClick={() => {
          setError(null);
          setStatusAttempt((attempt) => attempt + 1);
        }}>Retry status check</button>}
        {status && <button type="button" className="workspace-source-action btn btn-secondary" disabled={active}
          onClick={() => void extract()}>
          {status?.status === "failed" || status?.status === "interrupted" ? "Retry extraction" :
            status?.status === "succeeded" ? "Refresh text" : "Extract text"}
        </button>}
        {status?.version_id && <button type="button" className="workspace-source-action btn btn-secondary"
          onClick={() => void view()}>View text</button>}
      </div>
      {version && version.id === status?.version_id && <div className="rounded-lg bg-paper p-4">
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
