"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ResourceExtraction } from "@/components/dashboard/resource-extraction";
import { FaFilePdf, FaFileWord, FaMarkdown } from "react-icons/fa";
import {
  MOCK_ARTIFACTS,
  MOCK_STATS,
  MOCK_INTEGRATIONS,
  type MockArtifact,
} from "@/lib/dashboard-fixtures";
import {
  listResources,
  deleteResource,
  refreshResourceTitle,
  registerResources,
  uploadResource,
  splitResourceLines,
  describeResourceOutcome,
  resourceDisplayTitle,
  resourceFaviconUrl,
  duplicateNotice as describeDuplicates,
  ResourceApiError,
  type Resource,
  type ResourceOutcome,
} from "@/lib/resources-api";
import {
  PlusIcon,
  LinkIcon,
  CheckCircleIcon,
  ArticleIcon,
  DocumentIcon,
  KnowledgeIcon,
  MailIcon,
  SparklesIcon,
  AlertIcon,
} from "./icons";
import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Stats bar
// ---------------------------------------------------------------------------
function StatsBar({ name, resourceCount }: { name: string; resourceCount: number | null }) {
  const stats = [
    { label: "Resources", value: resourceCount === null ? "—" : resourceCount },
    { label: "Artifacts", value: MOCK_STATS.artifactCount },
    { label: "Last active", value: MOCK_STATS.lastActive },
  ];
  return (
    <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h1 className="text-[1.5rem] font-semibold tracking-tight text-ink">
          Welcome back, {name.split(" ")[0]} 👋
        </h1>
        <p className="mt-0.5 text-[14px] text-muted">
          Here&apos;s what&apos;s in your knowledge workspace.
        </p>
      </div>
      <div className="mt-3 flex items-center gap-5 sm:mt-0">
        {stats.map(({ label, value }) => (
          <div key={label} className="text-center sm:text-right">
            <p className="text-[1.25rem] font-semibold text-ink">{value}</p>
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted">{label}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Resource entry panel
// ---------------------------------------------------------------------------
function ResourceEntryPanel({
  isSubmitting,
  isRemoving,
  authRequired,
  error,
  outcomes,
  onSubmit,
  uploading,
  uploadMessage,
  onUpload,
}: {
  isSubmitting: boolean;
  isRemoving: boolean;
  authRequired: boolean;
  error: string | null;
  outcomes: ResourceOutcome[];
  onSubmit: (text: string) => Promise<boolean>;
  uploading: boolean;
  uploadMessage: string | null;
  onUpload: (files: FileList | null) => void;
}) {
  const [mode, setMode] = useState<"url" | "file">("url");
  const [dragging, setDragging] = useState(false);
  const [value, setValue] = useState('');
  const [inputError, setInputError] = useState<string | null>(null);
  const [outcomeLines, setOutcomeLines] = useState<Array<{ lineNumber: number; value: string }>>([]);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const uploadDisabled = authRequired || uploading || isRemoving || isSubmitting;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!splitResourceLines(value).length) {
      setInputError('Paste at least one URL, with one URL on each line.');
      return;
    }
    setInputError(null);
    const submittedLines = splitResourceLines(value);
    const completed = await onSubmit(value);
    if (completed) {
      setOutcomeLines(submittedLines);
      setValue("");
      textareaRef.current?.focus();
    }
  }

  const lines = splitResourceLines(value);
  const rowFor = (outcome: ResourceOutcome) =>
    outcome.submitted_url
      ?? outcomeLines.find((line) => line.lineNumber === outcome.line_number)?.value
      ?? lines.find((line) => line.lineNumber === outcome.line_number)?.value
      ?? 'URL';

  return (
    <section
      aria-labelledby="add-resources-heading"
      className="rounded-xl border border-line bg-surface p-5 [box-shadow:var(--shadow-card)]"
    >
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h2
            id="add-resources-heading"
            className="flex items-center gap-2 text-[15px] font-semibold text-ink"
          >
            <PlusIcon className="size-4 text-primary" />
            Add resources
          </h2>
          <p className="mt-0.5 text-[13px] text-muted">
            {mode === "url" ? "Paste one URL per line. Empty lines are ignored." : "Choose files from your device to register as resources."}
          </p>
        </div>
      </div>

      <div role="group" aria-label="Resource source" className="mb-4 inline-flex rounded-lg border border-line bg-paper p-1">
        <button type="button" aria-pressed={mode === "url"} onClick={() => setMode("url")} className={cn("rounded-md px-4 py-2 text-sm font-medium", mode === "url" ? "bg-surface text-primary shadow-sm" : "text-muted")}>Links</button>
        <button type="button" aria-pressed={mode === "file"} onClick={() => setMode("file")} className={cn("rounded-md px-4 py-2 text-sm font-medium", mode === "file" ? "bg-surface text-primary shadow-sm" : "text-muted")}>From device</button>
      </div>

      {mode === "url" ? <form onSubmit={handleSubmit} noValidate>
        <div className="relative">
          <label htmlFor="resource-urls" className="sr-only">
            Resource URLs, one per line
          </label>
          <textarea
            id="resource-urls"
            ref={textareaRef}
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
              if (inputError) setInputError(null);
            }}
            rows={4}
            placeholder={'https://example.com/article\\nhttps://example.com/report.pdf'}
            className={cn(
              "w-full resize-none rounded-lg border bg-paper px-3.5 py-3 font-mono text-[13px] text-ink placeholder:font-sans placeholder:text-muted transition-colors duration-150",
              "focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20",
              inputError || error ? "border-red-400" : "border-line",
            )}
            aria-describedby={inputError || error || authRequired ? "url-errors" : undefined}
            aria-invalid={Boolean(inputError || error)}
            disabled={isSubmitting || isRemoving}
          />
        </div>

        {(inputError || error || authRequired) && (
          <p id="url-errors" role="alert" className="mt-1.5 flex items-center gap-1.5 text-[12px] text-red-600">
            <AlertIcon className="size-3.5 shrink-0" />
            {inputError ?? error ?? "Sign in with a real PodFlow account to register resources. Developer preview is not authenticated."}
          </p>
        )}

        {isSubmitting && <p role="status" aria-live="polite" className="mt-2 text-[13px] text-muted">Checking and registering URLs…</p>}

        <div className="mt-3 flex items-center justify-between gap-3">
          <p className="text-[12px] text-muted">
            <LinkIcon className="mr-1 inline size-3.5 align-middle" />
            Registration checks availability and reads the page title when available. It does not extract content.
          </p>
          <button
            type="submit"
            id="add-resources-btn"
            disabled={isSubmitting || isRemoving || authRequired}
            className="btn btn-primary shrink-0 text-sm disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSubmitting ? "Registering…" : authRequired ? "Sign-in required" : <><PlusIcon className="size-4" /> Register URLs</>}
          </button>
        </div>
      </form> : <div>
        <input ref={fileInputRef} id="resource-files" type="file" multiple accept=".pdf,.doc,.docx,.md,.markdown" disabled={uploadDisabled} className="sr-only" tabIndex={-1} onChange={(event) => { onUpload(event.target.files); event.target.value = ""; }} />
        <button type="button" disabled={uploadDisabled} onClick={() => fileInputRef.current?.click()} onDragOver={(event) => { event.preventDefault(); if (!uploadDisabled) setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); if (!uploadDisabled) onUpload(event.dataTransfer.files); }} className={cn("flex min-h-40 w-full flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-6 text-center transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-60", dragging ? "border-primary bg-primary/5" : "border-line bg-paper hover:border-primary")}>
          <PlusIcon className="size-7 text-primary" />
          <span className="text-sm font-semibold text-ink">Add your files here</span>
          <span className="text-xs text-muted">Drag and drop files, or click to browse</span>
          <span className="text-xs text-muted">PDF, DOC, DOCX, or Markdown · 10 MB per file</span>
        </button>
        <p className="mt-3 text-xs text-muted">Files are registered, not processed.</p>
        {authRequired && <p role="alert" className="mt-2 text-xs text-red-600">Sign in with a real account to upload files.</p>}
        {uploading && <p role="status" className="mt-2 text-sm text-muted">Uploading files…</p>}
        {uploadMessage && <p role="status" className="mt-2 text-sm">{uploadMessage}</p>}
      </div>}

      {mode === "url" && outcomes.length > 0 && (
        <div className="mt-4 border-t border-line pt-4">
          <p className="mb-2 text-[12px] font-medium uppercase tracking-wide text-muted" aria-live="polite">
            Registration results
          </p>
          <ul className="space-y-1.5">
            {outcomes.map((outcome) => (
              <li key={`${outcome.line_number}-${outcome.status}`} className="flex items-center gap-2 text-[13px]">
                {outcome.status === "created" || outcome.status === "already_exists"
                  ? <CheckCircleIcon className="size-4 shrink-0 text-evidence" />
                  : <AlertIcon className="size-4 shrink-0 text-amber-600" />}
                <span className="shrink-0 text-muted">Line {outcome.line_number}</span>
                <span className="min-w-0 truncate font-mono text-body" title={rowFor(outcome)}>{rowFor(outcome)}</span>
                <span className="ml-auto shrink-0 rounded-full bg-line px-2 py-0.5 text-[11px] font-medium text-muted">
                  {describeResourceOutcome(outcome)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// Persisted resource list
// ---------------------------------------------------------------------------
function ResourceIcon({ resource }: { resource: Resource }) {
  const [failed, setFailed] = useState(false);
  const favicon = resourceFaviconUrl(resource);
  const extension = resource.kind === "upload" ? resource.title?.split(".").pop()?.toLowerCase() : null;
  const fileType = extension === "pdf" ? { Icon: FaFilePdf, color: "bg-red-50 text-red-600" }
    : extension === "doc" || extension === "docx" ? { Icon: FaFileWord, color: "bg-blue-50 text-blue-600" }
    : extension === "md" || extension === "markdown" ? { Icon: FaMarkdown, color: "bg-slate-100 text-slate-700" }
    : null;
  if (fileType) {
    return (
      <div className={cn("flex size-10 shrink-0 items-center justify-center rounded-lg", fileType.color)} aria-hidden="true">
        <fileType.Icon className="size-5" />
      </div>
    );
  }
  return (
    <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-sky-100 text-sky-600" aria-hidden="true">
      {favicon && !failed ? (
        // Favicons come directly from the source site and can be ICO, PNG, or SVG.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={favicon} alt="" referrerPolicy="no-referrer" className="size-5 object-contain" onError={() => setFailed(true)} />
      ) : resource.kind === "url" ? <ArticleIcon className="size-4" /> : <DocumentIcon className="size-4" />}
    </div>
  );
}

function ResourceList({
  resources,
  accessToken,
  state,
  error,
  onRetry,
  removingId,
  removeError,
  onRemove,
  registrationPending,
  refreshingId,
  refreshMessage,
  onRefreshTitle,
}: {
  resources: Resource[];
  accessToken: string | null;
  state: "loading" | "ready" | "error" | "auth_required";
  error: string | null;
  onRetry: () => void;
  removingId: string | null;
  removeError: string | null;
  onRemove: (resourceId: string) => void;
  registrationPending: boolean;
  refreshingId: string | null;
  refreshMessage: string | null;
  onRefreshTitle: (resourceId: string) => void;
}) {
  const [confirmId, setConfirmId] = useState<string | null>(null);
  return (
    <section aria-labelledby="resources-heading" className="rounded-xl border border-line bg-surface [box-shadow:var(--shadow-card)]">
      <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
        <h2 id="resources-heading" className="text-[15px] font-semibold text-ink">
          Registered resources ({state === "ready" ? resources.length : "—"})
        </h2>
      </div>

      {state === "loading" && <div className="space-y-3 p-5" role="status" aria-label="Loading resources">
        {[0, 1, 2].map((item) => <div key={item} className="h-10 animate-pulse rounded-lg bg-paper" />)}
      </div>}
      {state === "auth_required" && <p className="p-5 text-[13px] text-muted">Sign in with a real account to load your saved resources. Developer preview is not authenticated.</p>}
      {state === "error" && <div className="flex items-center justify-between gap-3 p-5 text-[13px] text-red-600">
        <p role="alert">{error ?? "Could not load your resources."}</p>
        <button type="button" onClick={onRetry} className="btn btn-secondary shrink-0 text-sm">Retry</button>
      </div>}
      {state === "ready" && resources.length === 0 && <p className="p-5 text-[13px] text-muted">No resources registered yet. Add URLs above to get started.</p>}
      {removeError && <p role="alert" className="px-5 pt-3 text-[13px] text-red-600">{removeError}</p>}
      {refreshMessage && <p role="status" className="px-5 pt-3 text-[13px] text-muted">{refreshMessage}</p>}
      {state === "ready" && resources.length > 0 && <ul role="list" className="divide-y divide-line">
        {resources.map((resource) => (
          <li key={resource.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5 transition-colors hover:bg-paper">
            <ResourceIcon resource={resource} />
            <div className="min-w-0 flex-1 basis-40">
              <p className="truncate text-[14px] font-medium text-ink">{resourceDisplayTitle(resource)}</p>
              {resource.submitted_url && <p className="truncate text-[12px] text-muted">{resource.submitted_url}</p>}
            </div>
            {(resource.kind === "url" || /\.(md|markdown|docx|pdf)$/i.test(resource.title ?? "")) && accessToken && (
              <ResourceExtraction accessToken={accessToken} resourceId={resource.id} />
            )}
            {resource.kind === "upload" && !/\.(md|markdown|docx|pdf)$/i.test(resource.title ?? "") && (
              <p className="w-full text-xs text-muted">
                {/\.doc$/i.test(resource.title ?? "") ? "Extraction is unavailable for DOC files." :
                  "File extraction is not available yet."}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <time className="text-[11px] text-muted" dateTime={resource.created_at}>{new Date(resource.created_at).toLocaleDateString()}</time>
              <span className="rounded-full bg-evidence-tint px-2.5 py-0.5 text-[11px] font-semibold text-evidence">Registered</span>
              {resource.kind === "url" && resourceDisplayTitle(resource) === "Title unavailable" && (
                <button type="button" disabled={refreshingId !== null || removingId !== null || registrationPending} onClick={() => onRefreshTitle(resource.id)} className="btn btn-secondary text-sm disabled:opacity-60" aria-label={`Refresh title for ${resource.submitted_url}`}>
                  {refreshingId === resource.id ? "Checking title…" : "Refresh title"}
                </button>
              )}
              {confirmId === resource.id ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12px] text-muted">Remove permanently?</span>
                  <button type="button" disabled={removingId !== null || registrationPending || refreshingId !== null} onClick={() => onRemove(resource.id)} className="btn btn-secondary text-sm disabled:opacity-60" aria-label={`Confirm removal of ${resource.title ?? resource.submitted_url ?? "resource"}`}>
                    {removingId === resource.id ? "Removing…" : "Confirm"}
                  </button>
                  <button type="button" disabled={removingId !== null} onClick={() => setConfirmId(null)} className="btn btn-secondary text-sm">Cancel</button>
                </div>
              ) : (
                <button type="button" disabled={removingId !== null || registrationPending || refreshingId !== null} onClick={() => setConfirmId(resource.id)} className="btn btn-secondary text-sm disabled:opacity-60" aria-label={`Remove ${resource.title ?? resource.submitted_url ?? "resource"}`}>
                  Remove
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>}
    </section>
  );
}
// Artifact cards
// ---------------------------------------------------------------------------
const TAG_STYLES: Record<string, string> = {
  research: "bg-violet-100 text-violet-700",
  process: "bg-sky-100 text-sky-700",
  reference: "bg-teal-100 text-teal-700",
  decision: "bg-amber-100 text-amber-700",
};

function ArtifactCard({ artifact }: { artifact: MockArtifact }) {
  return (
    <article
      aria-labelledby={`artifact-${artifact.id}-title`}
      className="flex flex-col rounded-xl border border-line bg-surface p-5 transition-shadow duration-150 hover:[box-shadow:var(--shadow-lift)] [box-shadow:var(--shadow-card)]"
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <div
          className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-tint"
          aria-hidden="true"
        >
          <KnowledgeIcon className="size-5 text-primary" />
        </div>
        <time
          dateTime={artifact.updatedAt}
          className="text-[11px] text-muted"
          title={`Last updated ${artifact.updatedAt}`}
        >
          {artifact.updatedAt}
        </time>
      </div>

      <h3
        id={`artifact-${artifact.id}-title`}
        className="mb-1.5 text-[15px] font-semibold leading-snug text-ink"
      >
        {artifact.title}
      </h3>
      <p className="mb-4 flex-1 text-[13px] leading-relaxed text-body">
        {artifact.summary}
      </p>

      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {artifact.tags.map((tag) => (
            <span
              key={tag}
              className={cn(
                "rounded-full px-2 py-0.5 text-[11px] font-medium capitalize",
                TAG_STYLES[tag] ?? "bg-line text-muted",
              )}
            >
              {tag}
            </span>
          ))}
        </div>
        <span className="shrink-0 text-[12px] text-muted">
          {artifact.sourceCount} source{artifact.sourceCount !== 1 ? "s" : ""}
        </span>
      </div>

      <div className="mt-4 border-t border-line pt-3">
        <button
          type="button"
          disabled
          aria-disabled="true"
          title="Viewing artifacts will be available once the backend is connected"
          className="btn btn-secondary w-full cursor-not-allowed text-[13px] opacity-60"
        >
          <SparklesIcon className="size-4" />
          View artifact — preview coming soon
        </button>
      </div>
    </article>
  );
}

function ArtifactsSection() {
  return (
    <section aria-labelledby="artifacts-heading">
      <div className="mb-4 flex items-center justify-between">
        <h2 id="artifacts-heading" className="text-[15px] font-semibold text-ink">
          Knowledge artifacts
        </h2>
        <span className="rounded-full bg-tint px-2.5 py-0.5 text-[11px] font-semibold text-primary">
          Sample — not your data
        </span>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {MOCK_ARTIFACTS.map((a) => (
          <ArtifactCard key={a.id} artifact={a} />
        ))}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Integrations section
// ---------------------------------------------------------------------------
function IntegrationsSection() {

  return (
    <section aria-labelledby="integrations-heading" className="rounded-xl border border-line bg-surface p-5 [box-shadow:var(--shadow-card)]">
      <h2
        id="integrations-heading"
        className="mb-4 flex items-center gap-2 text-[15px] font-semibold text-ink"
      >
        <MailIcon className="size-4 text-muted" />
        Integrations
      </h2>

      <ul role="list" className="space-y-3">
        {MOCK_INTEGRATIONS.map((integration) => (
          <li
            key={integration.id}
            className="flex items-center justify-between gap-4 rounded-lg border border-line p-4 transition-colors hover:bg-paper"
          >
            <div>
              <p className="text-[14px] font-medium text-ink">{integration.name}</p>
              <p className="mt-0.5 text-[12px] text-muted">{integration.description}</p>
            </div>
            <div className="shrink-0">
              {integration.status === "not_connected" ? (
                <div className="flex flex-col items-end gap-1.5">
                  <span className="rounded-full bg-line px-2.5 py-0.5 text-[11px] font-medium text-muted">
                    Not connected
                  </span>
                  <button
                    type="button"
                    id={`connect-${integration.id}`}
                    disabled
                    aria-disabled="true"
                    title={`Connect ${integration.name} — coming soon, no data will be sent`}
                    className="btn btn-secondary cursor-not-allowed text-[12px] opacity-60 py-1.5 px-3 min-h-0"
                  >
                    Connect {integration.name}
                  </button>
                </div>
              ) : (
                <span className="rounded-full bg-tint px-2.5 py-0.5 text-[11px] font-semibold text-primary">
                  Coming soon
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>

      <p className="mt-4 text-[12px] text-muted" role="note">
        Integrations are not connected in this preview. No email or file access will occur.
      </p>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Main overview
// ---------------------------------------------------------------------------
type ResourceLoadState = "loading" | "ready" | "error" | "auth_required";

export function DashboardOverview({
  displayName,
  accessToken = null,
}: {
  displayName: string;
  accessToken?: string | null;
}) {
  const [resources, setResources] = useState<Resource[]>([]);
  const [loadState, setLoadState] = useState<ResourceLoadState>(accessToken ? "loading" : "auth_required");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [outcomes, setOutcomes] = useState<ResourceOutcome[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const [duplicateNotice, setDuplicateNotice] = useState<string | null>(null);
  const [refreshingId, setRefreshingId] = useState<string | null>(null);
  const [refreshMessage, setRefreshMessage] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);

  const loadSavedResources = useCallback(async () => {
    if (!accessToken) {
      setLoadState("auth_required");
      setResources([]);
      return;
    }

    setLoadState("loading");
    setLoadError(null);
    try {
      setResources(await listResources(accessToken));
      setLoadState("ready");
    } catch (error) {
      if (error instanceof ResourceApiError && (error.status === 401 || error.status === 403)) {
        setLoadState("auth_required");
      } else {
        setLoadState("error");
      }
      setLoadError(error instanceof Error ? error.message : "Could not load your resources.");
    }
  }, [accessToken]);

  async function handleUpload(files: FileList | null) {
    if (!accessToken || !files?.length) return;
    setUploading(true);
    const messages: string[] = [];
    for (const file of Array.from(files)) {
      try {
        await uploadResource(accessToken, file);
        messages.push(`${file.name}: Registered`);
      } catch (error) {
        messages.push(`${file.name}: ${error instanceof Error ? error.message : "Upload failed."}`);
      }
    }
    setUploadMessage(messages.join(" "));
    await loadSavedResources();
    setUploading(false);
  }

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    listResources(accessToken)
      .then((saved) => {
        if (!active) return;
        setResources(saved);
        setLoadState("ready");
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (error instanceof ResourceApiError && (error.status === 401 || error.status === 403)) {
          setLoadState("auth_required");
        } else {
          setLoadState("error");
        }
        setLoadError(error instanceof Error ? error.message : "Could not load your resources.");
      });
    return () => {
      active = false;
    };
  }, [accessToken]);

  async function handleRegister(text: string): Promise<boolean> {
    if (!accessToken) return false;
    setIsSubmitting(true);
    setRequestError(null);
    setOutcomes([]);
    setDuplicateNotice(null);
    try {
      const response = await registerResources(accessToken, text);
      setOutcomes(response.results);
      setDuplicateNotice(describeDuplicates(response.results));
      await loadSavedResources();
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not register these URLs. Try again.";
      setRequestError(message);
      if (error instanceof ResourceApiError && (error.status === 401 || error.status === 403)) {
        setLoadState("auth_required");
      }
      return false;
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleRemove(resourceId: string) {
    if (!accessToken || removingId) return;
    setRemovingId(resourceId);
    setRemoveError(null);
    try {
      await deleteResource(accessToken, resourceId);
      setResources((current) => current.filter((resource) => resource.id !== resourceId));
      setOutcomes((current) => current.filter((outcome) => outcome.resource?.id !== resourceId));
    } catch (error) {
      setRemoveError(error instanceof Error ? error.message : "Could not remove the resource. Try again.");
      if (error instanceof ResourceApiError && (error.status === 401 || error.status === 403)) {
        setLoadState("auth_required");
      }
    } finally {
      setRemovingId(null);
    }
  }

  async function handleRefreshTitle(resourceId: string) {
    if (!accessToken || refreshingId) return;
    setRefreshingId(resourceId);
    setRefreshMessage(null);
    try {
      const updated = await refreshResourceTitle(accessToken, resourceId);
      setResources((current) => current.map((item) => item.id === resourceId ? updated : item));
      setRefreshMessage(resourceDisplayTitle(updated) === "Title unavailable"
        ? "No title was found. You can try again later." : "Resource title updated.");
    } catch (error) {
      setRefreshMessage(error instanceof Error ? error.message : "Could not refresh the title.");
      if (error instanceof ResourceApiError && (error.status === 401 || error.status === 403)) {
        setLoadState("auth_required");
      }
    } finally {
      setRefreshingId(null);
    }
  }

  const visibleLoadState = accessToken ? loadState : "auth_required";

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      {duplicateNotice && (
        <div role="status" aria-live="polite" className="fixed bottom-4 right-4 z-50 flex max-w-sm items-center gap-3 rounded-lg border border-line bg-surface p-4 text-sm text-ink shadow-lg">
          <span>{duplicateNotice}</span>
          <button type="button" onClick={() => setDuplicateNotice(null)} aria-label="Dismiss notification" className="rounded-md px-2 py-1 text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">×</button>
        </div>
      )}
      {/* Page header */}
      <StatsBar name={displayName} resourceCount={visibleLoadState === "ready" ? resources.length : null} />

      {/* Resource entry */}
      <ResourceEntryPanel
        isSubmitting={isSubmitting || uploading}
        isRemoving={removingId !== null}
        authRequired={!accessToken || visibleLoadState === "auth_required"}
        error={requestError}
        outcomes={outcomes}
        onSubmit={handleRegister}
        uploading={uploading}
        uploadMessage={uploadMessage}
        onUpload={(files) => void handleUpload(files)}
      />

      {/* Resource list */}
      <ResourceList resources={resources} accessToken={accessToken} state={visibleLoadState} error={loadError} onRetry={() => void loadSavedResources()} removingId={removingId} removeError={removeError} onRemove={(id) => void handleRemove(id)} registrationPending={isSubmitting} refreshingId={refreshingId} refreshMessage={refreshMessage} onRefreshTitle={(id) => void handleRefreshTitle(id)} />

      {/* Knowledge artifacts */}
      <ArtifactsSection />

      {/* Integrations */}
      <IntegrationsSection />
    </div>
  );
}
