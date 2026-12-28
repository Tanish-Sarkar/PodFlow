"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { recentArtifactIds, recordArtifactUse } from "@/lib/recent-artifacts";
import {
  createKnowledgeRun,
  deleteArtifact,
  createDocumentShare,
  listDocumentShares,
  revokeDocumentShare,
  downloadArtifactFile,
  exportArtifactMarkdown,
  getKnowledgeRun,
  listArtifacts,
  type ArtifactReference,
  type ArtifactStatement,
  type KnowledgeArtifact,
  type KnowledgeRun,
  type DocumentShare,
  type DocumentShareMetadata,
} from "@/lib/resources-api";
import { KnowledgeIcon } from "./icons";
import { ActionDialog } from "./action-dialog";

const GENERATION_FAILURES: Record<string, string> = {
  browser_verification_required: "A saved source contains a browser verification page. Use an accessible copy and extract it again.",
  invalid_model_output: "The model returned an invalid artifact. Retry generation.",
  ollama_model_missing: "The configured Ollama model is missing. Check the models in Ollama.",
  ollama_output_limit: "The local model ran out of space for its answer. Try fewer or shorter sources.",
  provider_not_configured: "Knowledge generation is not configured yet.",
  provider_auth_failed: "Knowledge generation could not authenticate with its provider.",
  provider_access_denied: "The configured model is unavailable for this provider account.",
  provider_rate_limited: "The model is busy. Retry in a moment.",
  provider_timeout: "The model did not respond in time. Retry this request.",
  provider_unavailable: "The model service is temporarily unavailable. Retry this request.",
  provider_invalid_request: "The model rejected this request. Retry or reduce the selection.",
  provider_failed: "Knowledge generation failed at the model provider. Retry this request.",
  provider_invalid_response: "The model returned an invalid response. Retry generation.",
  generation_timeout: "Generation took too long. Try a shorter set of sources.",
  generation_failed: "PodFlow could not finish this artifact. Retry generation.",
  output_size_limit: "The generated artifact exceeded the save limit. Retry with fewer sources.",
  source_version_not_found: "A saved source version is no longer available. Refresh the page.",
};

function locatorLabel(locator: Record<string, string | number>): string {
  switch (locator.kind) {
    case "page": return `Page ${locator.page}`;
    case "lines": return locator.start === locator.end
      ? `Line ${locator.start}` : `Lines ${locator.start}–${locator.end}`;
    case "paragraph": return `Paragraph ${locator.block}`;
    case "table_cell": return `Table ${locator.block}, row ${locator.row}, cell ${locator.cell}`;
    case "text_block": return `Text block ${locator.ordinal ?? ""}`.trim();
    case "character_range": return `Characters ${locator.start}–${locator.end}`;
    default: return "Location unavailable";
  }
}

function ReferenceList({ references }: { references: ArtifactReference[] }) {
  return (
    <ul className="mt-2 space-y-2" aria-label="Source references">
      {references.map((reference) => (
        <li key={reference.passage_id} className="rounded-lg border border-line bg-paper p-3 text-[12px]">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="font-semibold text-ink">{reference.source_title}</span>
            {reference.source_url && (
              <a href={reference.source_url} target="_blank" rel="noreferrer" className="text-primary underline">
                Open original source
              </a>
            )}
          </div>
          <p className="mt-1 text-muted">
            {reference.locators.map(locatorLabel).join(" · ")} · source version {reference.resource_version_id}
          </p>
          <blockquote className="mt-2 whitespace-pre-wrap border-l-2 border-primary/40 pl-3 text-body">
            {reference.excerpt}
          </blockquote>
        </li>
      ))}
    </ul>
  );
}

function Statement({ item }: { item: ArtifactStatement }) {
  return (
    <li className="text-[13px] leading-relaxed text-body">
      <p>{item.text}</p>
      <ReferenceList references={item.references} />
    </li>
  );
}

export function ArtifactReadView({
  artifact,
  accessToken,
}: {
  artifact: KnowledgeArtifact;
  accessToken: string;
}) {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [share, setShare] = useState<DocumentShare | null>(null);
  const [copyMessage, setCopyMessage] = useState("");
  const [savedShares, setSavedShares] = useState<DocumentShareMetadata[]>([]);
  const [shareLoadError, setShareLoadError] = useState<string | null>(null);
  const savedVersionId = artifact.latest_version?.id;
  useEffect(() => {
    if (!savedVersionId) return;
    let active = true;
    listDocumentShares(accessToken, artifact.id, savedVersionId)
      .then((items) => { if (active) setSavedShares(items); })
      .catch(() => { if (active) setShareLoadError("Could not load existing share links."); });
    return () => { active = false; };
  }, [accessToken, artifact.id, savedVersionId]);
  const version = artifact.latest_version;
  if (!version) return <p className="text-sm text-muted">This artifact has no saved version yet.</p>;
  const content = version.content;
  const versionId = version.id;

  async function downloadMarkdown() {
    setExporting(true);
    setExportError(null);
    try {
      const file = await exportArtifactMarkdown(accessToken, artifact.id, versionId);
      const objectUrl = URL.createObjectURL(new Blob([file.content], { type: "text/markdown;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = file.filename;
      link.click();
      URL.revokeObjectURL(objectUrl);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Could not export this artifact.");
    } finally {
      setExporting(false);
    }
  }

  async function downloadFile(format: "docx" | "pdf") {
    setExporting(true);
    setExportError(null);
    try { await downloadArtifactFile(accessToken, artifact.id, versionId, format); }
    catch (error) { setExportError(error instanceof Error ? error.message : "Export failed."); }
    finally { setExporting(false); }
  }

  async function createShare() {
    setExporting(true);
    setExportError(null);
    try {
      const created = await createDocumentShare(accessToken, artifact.id, versionId);
      setShare(created);
      setCopyMessage("");
      setSavedShares((items) => [created, ...items]);
    }
    catch (error) { setExportError(error instanceof Error ? error.message : "Sharing failed."); }
    finally { setExporting(false); }
  }

  async function revokeShare(target: DocumentShareMetadata) {
    setExporting(true);
    try {
      await revokeDocumentShare(accessToken, target);
      setSavedShares((items) => items.filter((item) => item.share_id !== target.share_id));
      setShare((current) => current?.share_id === target.share_id ? null : current);
    }
    catch (error) { setExportError(error instanceof Error ? error.message : "Could not revoke link."); }
    finally { setExporting(false); }
  }

  async function copyShareLink() {
    if (!share) return;
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/shared#${share.token}`);
      setCopyMessage("Link copied.");
    } catch {
      setCopyMessage("Select and copy the link from the field.");
    }
  }

  return (
    <article className="rounded-xl border border-line bg-surface p-5 [box-shadow:var(--shadow-card)]" aria-labelledby={`artifact-view-${artifact.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-primary">
            Knowledge artifact · version {version.version_number}
          </p>
          <h3 id={`artifact-view-${artifact.id}`} className="mt-1 text-lg font-semibold text-ink">
            {content.title}
          </h3>
          <p className="mt-2 text-sm leading-relaxed text-body">{content.summary}</p>
          <p className="mt-2 text-xs text-muted">Evidence assessment: {content.evidence_assessment}</p>
        </div>
        <div className="flex flex-wrap items-start gap-2">
          <details className="rounded-lg border border-line bg-paper">
            <summary className="min-h-11 cursor-pointer px-3 py-2.5 text-sm font-medium">Export</summary>
            <div className="grid gap-1 border-t border-line p-2">
              <button type="button" onClick={() => void downloadMarkdown()} disabled={exporting} className="btn btn-secondary text-sm disabled:opacity-60">Export Markdown</button>
              <button type="button" onClick={() => void downloadFile("docx")} disabled={exporting} className="btn btn-secondary text-sm disabled:opacity-60">Export Word</button>
              <button type="button" onClick={() => void downloadFile("pdf")} disabled={exporting} className="btn btn-secondary text-sm disabled:opacity-60">Export PDF</button>
            </div>
          </details>
          <button type="button" onClick={() => void createShare()} disabled={exporting} className="btn btn-secondary text-sm disabled:opacity-60">Share for 24 hours</button>
        </div>
      </div>
      {exporting && <p role="status" className="mt-3 text-sm text-muted">Preparing your request…</p>}
      {share && <div className="mt-4 space-y-2 rounded-xl border border-line bg-paper p-4 text-sm">
        <p>Anyone with this link can view this version until {new Date(share.expires_at).toLocaleString()}.</p>
        <div className="flex flex-wrap gap-2">
          <input aria-label="Share link" readOnly value={`${window.location.origin}/shared#${share.token}`} className="min-w-0 flex-1 basis-48 rounded-lg border border-line bg-surface p-2" />
          <button type="button" onClick={() => void copyShareLink()} className="btn btn-primary text-sm">Copy link</button>
        </div>
        <p role="status" className="text-evidence">{copyMessage}</p>
      </div>}
      {shareLoadError && <p role="alert" className="mt-2 text-sm text-red-600">{shareLoadError}</p>}
      {savedShares.length > 0 && <div className="mt-4 space-y-2 text-sm"><p>Active share links</p>{savedShares.map((item) => <div key={item.share_id} className="flex flex-wrap items-center gap-2"><span>Expires {new Date(item.expires_at).toLocaleString()}</span><button type="button" onClick={() => void revokeShare(item)} disabled={exporting} className="btn btn-secondary">Revoke link</button></div>)}<p className="text-muted">Links are shown only when created. Create another link if you need a new one.</p></div>}
      {exportError && <p role="alert" className="mt-3 text-sm text-red-600">{exportError}</p>}

      {content.key_findings.length > 0 && (
        <section className="mt-5" aria-labelledby={`artifact-findings-${artifact.id}`}>
          <h4 id={`artifact-findings-${artifact.id}`} className="text-sm font-semibold text-ink">Key findings</h4>
          <ol className="mt-3 list-decimal space-y-4 pl-5">
            {content.key_findings.map((item, index) => <Statement key={`finding-${index}`} item={item} />)}
          </ol>
        </section>
      )}
      {content.sections.map((section, index) => (
        <section key={`${section.heading}-${index}`} className="mt-5 border-t border-line pt-4">
          <h4 className="text-sm font-semibold text-ink">{section.heading}</h4>
          <p className="mt-2 whitespace-pre-wrap text-[13px] leading-relaxed text-body">{section.content}</p>
          <ReferenceList references={section.references} />
        </section>
      ))}
      {content.relationships.length > 0 && (
        <section className="mt-5 border-t border-line pt-4">
          <h4 className="text-sm font-semibold text-ink">Relationships</h4>
          <ul className="mt-3 space-y-4">{content.relationships.map((item, index) => <Statement key={`relationship-${index}`} item={item} />)}</ul>
        </section>
      )}
      {content.open_questions.length > 0 && (
        <section className="mt-5 border-t border-line pt-4">
          <h4 className="text-sm font-semibold text-ink">Open questions</h4>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px] text-body">
            {content.open_questions.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </section>
      )}
      {content.limitations.length > 0 && (
        <section className="mt-5 border-t border-line pt-4">
          <h4 className="text-sm font-semibold text-ink">Limitations</h4>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px] text-body">
            {content.limitations.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </section>
      )}
    </article>
  );
}

function idempotencyStorageKey(resourceIds: string[]): string {
  return `podflow:knowledge:${[...resourceIds].sort().join(",")}`;
}

function idempotencyKey(resourceIds: string[]): string {
  const storageKey = idempotencyStorageKey(resourceIds);
  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) return existing;
    const created = crypto.randomUUID();
    localStorage.setItem(storageKey, created);
    return created;
  } catch {
    return crypto.randomUUID();
  }
}

function clearIdempotencyKey(resourceIds: string[]) {
  try { localStorage.removeItem(idempotencyStorageKey(resourceIds)); } catch { /* Storage is optional. */ }
}

export function KnowledgeArtifactSection({
  accessToken,
  selectedResourceIds = [],
  onGenerationComplete,
  mode,
}: {
  accessToken: string | null;
  selectedResourceIds?: string[];
  onGenerationComplete?: () => void;
  mode: "recent" | "all";
}) {
  const [artifacts, setArtifacts] = useState<KnowledgeArtifact[]>([]);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [generationFailure, setGenerationFailure] = useState<string | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [activeArtifactId, setActiveArtifactId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeArtifact | null>(null);
  const [recentIds, setRecentIds] = useState<string[]>([]);
  const headingRef = useRef<HTMLHeadingElement>(null);

  const reloadArtifacts = useCallback(async () => {
    if (!accessToken) return [];
    setLoadState("loading");
    setLoadError(null);
    try {
      const saved = await listArtifacts(accessToken);
      setArtifacts(saved);
      setLoadState("ready");
      setRecentIds(recentArtifactIds(accessToken));
      return saved;
    } catch (error) {
      setLoadState("error");
      setLoadError(error instanceof Error ? error.message : "Could not load knowledge artifacts.");
      return [];
    }
  }, [accessToken]);

  useEffect(() => {
    if (!accessToken) return;
    const token = accessToken;
    let active = true;
    async function loadSavedArtifacts() {
      try {
        const saved = await listArtifacts(token);
        if (!active) return;
        setArtifacts(saved);
        setLoadState("ready");
        setRecentIds(recentArtifactIds(token));
      } catch (error) {
        if (!active) return;
        setLoadState("error");
        setLoadError(error instanceof Error ? error.message : "Could not load knowledge artifacts.");
      }
    }
    void loadSavedArtifacts();
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    if (!accessToken) return;
    const update = () => setRecentIds(recentArtifactIds(accessToken));
    window.addEventListener("podflow:recent-artifacts", update);
    window.addEventListener("storage", update);
    return () => {
      window.removeEventListener("podflow:recent-artifacts", update);
      window.removeEventListener("storage", update);
    };
  }, [accessToken]);

  async function waitForCompletion(run: KnowledgeRun): Promise<KnowledgeRun> {
    let current = run;
    for (let attempt = 0; attempt < 60 && current.status === "running"; attempt += 1) {
      setProgress("Organizing the saved evidence and checking its references…");
      await new Promise((resolve) => setTimeout(resolve, 1500));
      if (!accessToken) break;
      current = await getKnowledgeRun(accessToken, current.run_id);
    }
    return current;
  }

  async function createArtifact() {
    if (!accessToken || selectedResourceIds.length === 0 || generating) return;
    setGenerating(true);
    setGenerationFailure(null);
    setProgress("Preparing the selected source versions…");
    const selectedIds = [...selectedResourceIds];
    try {
      let run = await createKnowledgeRun(accessToken, selectedIds, idempotencyKey(selectedIds));
      if (run.status === "running") run = await waitForCompletion(run);
      if (run.status === "failed") {
        setGenerationFailure(GENERATION_FAILURES[run.failure_code ?? ""] ?? "Knowledge generation failed. Retry this request.");
        return;
      }
      if (!run.artifact_id) {
        setGenerationFailure("The run finished without returning a saved artifact. Retry this request.");
        return;
      }
      clearIdempotencyKey(selectedIds);
      onGenerationComplete?.();
      setProgress(null);
      recordArtifactUse(accessToken, run.artifact_id);
      const saved = await reloadArtifacts();
      if (mode === "all") setActiveArtifactId(run.artifact_id);
      if (!saved.some((artifact) => artifact.id === run.artifact_id)) {
        setLoadError("The artifact was created, but the list did not refresh. Use Refresh to reopen it.");
      }
    } catch (error) {
      setGenerationFailure(error instanceof Error ? error.message : "Could not create this artifact. Retry this request.");
    } finally {
      setGenerating(false);
      setProgress(null);
    }
  }

  const activeArtifact = artifacts.find((artifact) => artifact.id === activeArtifactId) ?? null;
  const displayedArtifacts = mode === "all" ? artifacts : artifacts
    .filter((artifact) => recentIds.includes(artifact.id))
    .sort((a, b) => {
      return recentIds.indexOf(a.id) - recentIds.indexOf(b.id);
    }).slice(0, 3);

  async function removeArtifact(artifact: KnowledgeArtifact) {
    if (!accessToken || deletingId) return;
    setDeletingId(artifact.id);
    setDeleteError(null);
    try {
      await deleteArtifact(accessToken, artifact.id);
      setDeleteTarget(null);
      setActiveArtifactId((current) => current === artifact.id ? null : current);
      await reloadArtifacts();
      headingRef.current?.focus();
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : "Could not delete this artifact.");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <section aria-labelledby="artifacts-heading">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 ref={headingRef} id="artifacts-heading" tabIndex={-1} className="text-base font-semibold text-ink">{mode === "recent" ? "Recent artifacts" : "All artifacts"}</h2>
          <p className="mt-1 text-sm text-muted">{mode === "recent" ? "Recently opened or created research briefs on this browser." : "Browse and manage all your saved research briefs."}</p>
        </div>
        {mode === "recent" && <div className="flex flex-wrap gap-2">
        <Link href="/dashboard/artifacts" className="btn btn-secondary text-sm">View all artifacts</Link>
        <button
          type="button"
          onClick={() => void createArtifact()}
          disabled={!accessToken || selectedResourceIds.length === 0 || generating}
          className="btn btn-primary text-sm disabled:cursor-not-allowed disabled:opacity-50"
        >
          <KnowledgeIcon className="size-4" />
          {generating ? "Creating brief…" : generationFailure ? "Retry generation" : "Create research brief"}
        </button></div>}
      </div>
      {!accessToken && <p className="rounded-lg bg-paper p-4 text-sm text-muted">Sign in with an account to create and reopen saved artifacts.</p>}
      {progress && <p role="status" className="mb-3 text-sm text-muted">{progress}</p>}
      {generationFailure && <p role="alert" className="mb-3 text-sm text-red-600">{generationFailure}</p>}
      {deleteTarget && <ActionDialog
        title="Delete research brief?"
        description={`“${deleteTarget.title}” and its versions, share links, and chat citations will be permanently deleted.`}
        busy={deletingId !== null}
        onDismiss={() => setDeleteTarget(null)}
      >
        {deleteError && <p role="alert" className="mt-4 text-sm text-red-600">{deleteError}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" autoFocus disabled={deletingId !== null} onClick={() => setDeleteTarget(null)} className="btn btn-secondary text-sm">Cancel</button>
          <button type="button" disabled={deletingId !== null} onClick={() => void removeArtifact(deleteTarget)} className="btn bg-red-700 text-sm text-white hover:bg-red-800 disabled:opacity-50">{deletingId ? "Deleting…" : "Delete brief"}</button>
        </div>
      </ActionDialog>}
      {accessToken && loadState === "loading" && <p role="status" className="text-sm text-muted">Loading saved artifacts…</p>}
      {loadState === "error" && <div className="mb-3 flex items-center justify-between gap-3 text-sm text-red-600">
        <p role="alert">{loadError}</p>
        <button type="button" onClick={() => void reloadArtifacts()} className="btn btn-secondary text-sm">Refresh</button>
      </div>}
      {loadState === "ready" && displayedArtifacts.length === 0 && accessToken && (
        <div className="rounded-xl border border-dashed border-line-strong bg-paper p-5">
          <p className="font-medium text-ink">{mode === "recent" ? "No recent artifacts on this browser" : "Your research briefs will appear here"}</p>
          <p className="mt-2 text-sm leading-6 text-muted">{mode === "recent" ? "Open a saved artifact or create a brief to add it here." : "Extract a source, select it, and create a brief to keep its findings and references together."}</p>
        </div>
      )}
      {loadState === "ready" && displayedArtifacts.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {displayedArtifacts.map((artifact) => (
            <article key={artifact.id} className="flex flex-col rounded-xl border border-line bg-surface p-5 [box-shadow:var(--shadow-card)]">
              <div className="mb-3 flex size-9 items-center justify-center rounded-lg bg-tint" aria-hidden="true">
                <KnowledgeIcon className="size-5 text-primary" />
              </div>
              <h3 className="text-[15px] font-semibold text-ink">{artifact.latest_version?.content.title ?? artifact.title}</h3>
              {mode === "all" && <p className="mt-2 flex-1 text-[13px] leading-relaxed text-body">{artifact.latest_version?.content.summary ?? "Saved knowledge artifact"}</p>}
              <p className="mt-3 text-xs text-muted">
                {artifact.latest_version?.content.sources.length ?? 0} pinned source versions · v{artifact.latest_version?.version_number ?? "—"}
              </p>
              {mode === "all" && <button type="button" onClick={() => { if (accessToken) recordArtifactUse(accessToken, artifact.id); setActiveArtifactId(artifact.id); }} className="btn btn-secondary mt-4 w-full text-sm">
                Open knowledge artifact
              </button>}
              {artifact.latest_version && accessToken && <Link onClick={() => recordArtifactUse(accessToken, artifact.id)} href={`/dashboard/artifacts/${encodeURIComponent(artifact.id)}/versions/${encodeURIComponent(artifact.latest_version.id)}`} className="btn btn-secondary mt-3 text-sm">Open full document</Link>}
              {mode === "all" && <button type="button" disabled={deletingId !== null} onClick={() => {
                setDeleteError(null);
                setDeleteTarget(artifact);
              }} className="btn mt-3 border border-red-300 bg-red-50 text-sm text-red-800 hover:bg-red-100 disabled:opacity-50" aria-label={`Delete ${artifact.title}`}>
                {deletingId === artifact.id ? "Deleting…" : "Delete"}
              </button>}
            </article>
          ))}
        </div>
      )}
      {activeArtifact && accessToken && (
        <div className="mt-5">
          <ArtifactReadView key={activeArtifact.id} artifact={activeArtifact} accessToken={accessToken} />
        </div>
      )}
    </section>
  );
}
