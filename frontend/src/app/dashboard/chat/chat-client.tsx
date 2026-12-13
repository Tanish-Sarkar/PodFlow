"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createChatConversation,
  getChatConversation,
  listArtifacts,
  listArtifactVersions,
  listChatConversations,
  replaceChatAttachments,
  retryChatQuestion,
  submitChatQuestion,
  type ArtifactVersion,
  type ChatCitation,
  type ChatConversation,
  type ChatMessage,
  type KnowledgeArtifact,
  ResourceApiError,
} from "@/lib/resources-api";

type Props = { accessToken: string | null; displayName: string };

function messageFor(error: unknown): string {
  if (error instanceof ResourceApiError) return error.message;
  return "PodFlow could not complete that chat action. Try again.";
}

function citeText(text: string, citations: ChatCitation[], onOpen: (order: number) => void) {
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, index) => {
    const match = /^\[(\d+)\]$/.exec(part);
    if (!match) return <span key={`text-${index}`}>{part}</span>;
    const order = Number(match[1]);
    const citation = citations.find((item) => item.citation_order === order);
    if (!citation) return <span key={`missing-${index}`}>{part}</span>;
    return (
      <button
        className="mx-0.5 rounded px-1 text-primary underline underline-offset-2 hover:bg-tint focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        key={`cite-${index}`}
        onClick={() => onOpen(order)}
        type="button"
        aria-label={`Open citation ${order}`}
      >
        [{order}]
      </button>
    );
  });
}

function CitationDetails({ citation }: { citation: ChatCitation }) {
  const locator = citation.locator.items;
  const locatorText = Array.isArray(locator)
    ? locator.map((item) => Object.entries(item as Record<string, unknown>)
      .map(([key, value]) => `${key}: ${String(value)}`).join(", ")).join(" · ")
    : "Locator unavailable";
  return (
    <div className="mt-3 rounded-lg border border-line bg-paper p-3 text-sm" role="region" aria-label={`Citation ${citation.citation_order} details`}>
      <p className="font-medium text-ink">{citation.artifact_title ?? "Saved artifact"}</p>
      <p className="mt-1 text-muted">Artifact version {citation.artifact_version_id ?? "unavailable"}</p>
      <p className="mt-1 text-muted">{citation.source_title ?? "Source"} · source version {citation.source_version_id ?? "unavailable"}</p>
      <blockquote className="mt-2 border-l-2 border-primary/50 pl-3 text-ink">{citation.excerpt ?? "Saved excerpt unavailable."}</blockquote>
      <p className="mt-2 text-xs text-muted">{locatorText}</p>
    </div>
  );
}

export function ChatClient({ accessToken, displayName }: Props) {
  const [artifacts, setArtifacts] = useState<KnowledgeArtifact[]>([]);
  const [versions, setVersions] = useState<Record<string, ArtifactVersion[]>>({});
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [conversation, setConversation] = useState<ChatConversation | null>(null);
  const [selectedVersions, setSelectedVersions] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [savingScope, setSavingScope] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [openCitation, setOpenCitation] = useState<{ messageId: string; order: number } | null>(null);

  const refreshConversation = useCallback(async (id: string) => {
    if (!accessToken) return;
    const value = await getChatConversation(accessToken, id);
    setConversation(value);
    setSelectedVersions(value.artifact_version_ids);
  }, [accessToken]);

  const load = useCallback(async () => {
    if (!accessToken) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [artifactList, conversationList] = await Promise.all([
        listArtifacts(accessToken),
        listChatConversations(accessToken),
      ]);
      const versionEntries = await Promise.all(artifactList.map(async (artifact) => {
        try {
          return [artifact.id, await listArtifactVersions(accessToken, artifact.id)] as const;
        } catch {
          return [artifact.id, artifact.latest_version ? [artifact.latest_version] : []] as const;
        }
      }));
      setArtifacts(artifactList);
      setVersions(Object.fromEntries(versionEntries));
      let active = conversationList[0] ?? null;
      if (!active) active = await createChatConversation(accessToken, "Artifact chat");
      setConversations(active && !conversationList.some((item) => item.id === active?.id)
        ? [active, ...conversationList] : conversationList);
      await refreshConversation(active.id);
    } catch (cause) {
      setError(messageFor(cause));
    } finally {
      setLoading(false);
    }
  }, [accessToken, refreshConversation]);

  useEffect(() => {
    const task = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(task);
  }, [load]);

  const selectedByArtifact = useMemo(() => {
    const selected = new Map<string, string>();
    for (const [artifactId, items] of Object.entries(versions)) {
      const current = selectedVersions.find((id) => items.some((item) => item.id === id));
      if (current) selected.set(artifactId, current);
    }
    return selected;
  }, [selectedVersions, versions]);
  const scopeDirty = useMemo(() => {
    const saved = [...(conversation?.artifact_version_ids ?? [])].sort();
    const selected = [...selectedVersions].sort();
    return saved.length !== selected.length || saved.some((id, index) => id !== selected[index]);
  }, [conversation?.artifact_version_ids, selectedVersions]);

  function chooseVersion(artifactId: string, versionId: string) {
    setSelectedVersions((current) => [
      ...current.filter((id) => !versions[artifactId]?.some((version) => version.id === id)),
      ...(versionId ? [versionId] : []),
    ]);
  }

  async function saveAttachments() {
    if (!accessToken || !conversation) return;
    setSavingScope(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await replaceChatAttachments(accessToken, conversation.id, selectedVersions);
      setConversation(updated);
      setSelectedVersions(updated.artifact_version_ids);
      setNotice("Attached artifact versions updated. New questions will use this scope.");
    } catch (cause) {
      setError(messageFor(cause));
    } finally {
      setSavingScope(false);
    }
  }

  async function startConversation() {
    if (!accessToken) return;
    setError(null);
    try {
      const created = await createChatConversation(accessToken, "Artifact chat");
      setConversations((items) => [created, ...items]);
      setConversation(created);
      setSelectedVersions([]);
      setNotice("New conversation created. Attach artifact versions to begin.");
    } catch (cause) {
      setError(messageFor(cause));
    }
  }

  async function selectConversation(id: string) {
    setError(null);
    try { await refreshConversation(id); }
    catch (cause) { setError(messageFor(cause)); }
  }

  async function sendQuestion(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !conversation || !conversation.artifact_version_ids.length || !draft.trim()) return;
    const content = draft.trim();
    const requestId = crypto.randomUUID();
    setDraft("");
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const turn = await submitChatQuestion(accessToken, conversation.id, requestId, content);
      setConversation((current) => current && ({
        ...current,
        messages: [...current.messages.filter((item) => item.id !== turn.question.id),
          turn.question, ...(turn.answer ? [turn.answer] : [])],
      }));
    } catch (cause) {
      setError(messageFor(cause));
      try { await refreshConversation(conversation.id); } catch { /* Keep the first, actionable error. */ }
    } finally {
      setSending(false);
    }
  }

  async function retry(messageId: string) {
    if (!accessToken || !conversation) return;
    setSending(true);
    setError(null);
    try {
      const turn = await retryChatQuestion(accessToken, conversation.id, messageId);
      setConversation((current) => current && ({
        ...current,
        messages: [...current.messages.filter((item) =>
          item.id !== turn.question.id && item.id !== turn.answer?.id),
        turn.question, ...(turn.answer ? [turn.answer] : [])],
      }));
    } catch (cause) {
      setError(messageFor(cause));
      try { await refreshConversation(conversation.id); } catch { /* Retain the retry error. */ }
    } finally {
      setSending(false);
    }
  }

  if (!accessToken) {
    return <section className="mx-auto max-w-3xl p-6" aria-labelledby="chat-title">
      <h1 id="chat-title" className="text-2xl font-semibold text-ink">Artifact chat</h1>
      <p className="mt-3 text-muted">Sign in with an account to use private artifact conversations.</p>
    </section>;
  }

  return (
    <section className="mx-auto grid max-w-7xl gap-6 p-4 sm:p-6 lg:grid-cols-[320px_minmax(0,1fr)]" aria-labelledby="chat-title">
      <aside className="space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 id="chat-title" className="text-2xl font-semibold text-ink">Artifact chat</h1>
            <p className="mt-1 text-sm text-muted">Private memory-chip conversations</p>
          </div>
          <button className="rounded-lg border border-line px-3 py-2 text-sm font-medium text-ink hover:bg-tint" onClick={() => void startConversation()} type="button">New chat</button>
        </div>
        <label className="block text-sm font-medium text-ink" htmlFor="conversation-select">Conversation</label>
        <select id="conversation-select" className="w-full rounded-lg border border-line bg-surface p-2 text-ink" value={conversation?.id ?? ""} onChange={(event) => void selectConversation(event.target.value)}>
          {conversations.map((item, index) => <option key={item.id} value={item.id}>{item.title || `Conversation ${index + 1}`}</option>)}
        </select>

        <div className="rounded-xl border border-line bg-surface p-4">
          <h2 className="font-semibold text-ink">Attached artifacts</h2>
          <p className="mt-1 text-xs leading-5 text-muted">Choose one saved version per artifact. Your changes take effect together and apply to future questions.</p>
          {loading ? <p className="mt-4 text-sm text-muted" role="status">Loading saved artifacts…</p> : null}
          {!loading && artifacts.length === 0 ? <p className="mt-4 text-sm text-muted">Create a knowledge artifact first. Saved artifacts become the chat’s memory chips.</p> : null}
          <div className="mt-3 space-y-3">
            {artifacts.map((artifact) => {
              const choices = versions[artifact.id] ?? [];
              const latest = artifact.latest_version;
              const selected = selectedByArtifact.get(artifact.id) ?? "";
              const selectedVersion = choices.find((item) => item.id === selected);
              const hasNewer = Boolean(selectedVersion && latest && selectedVersion.id !== latest.id && selectedVersion.version_number < latest.version_number);
              return (
                <div className="rounded-lg border border-line p-3" key={artifact.id}>
                  <label className="block text-sm font-medium text-ink" htmlFor={`artifact-${artifact.id}`}>{artifact.title}</label>
                  <select
                    id={`artifact-${artifact.id}`}
                    aria-label={`Version for ${artifact.title}`}
                    className="mt-2 w-full rounded-md border border-line bg-paper p-2 text-sm text-ink"
                    value={selected}
                    onChange={(event) => chooseVersion(artifact.id, event.target.value)}
                  >
                    <option value="">Not attached</option>
                    {choices.map((version) => <option key={version.id} value={version.id}>
                      Version {version.version_number}{version.id === latest?.id ? " · latest" : ""}
                    </option>)}
                  </select>
                  {hasNewer ? <p className="mt-2 text-xs text-primary">Version {latest?.version_number} is available. Select it to upgrade this chat.</p> : null}
                </div>
              );
            })}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <button className="rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={savingScope || loading} onClick={() => void saveAttachments()} type="button">
              {savingScope ? "Saving…" : "Save attachments"}
            </button>
            <button className="rounded-lg border border-line px-3 py-2 text-sm font-medium text-ink disabled:opacity-50" disabled={savingScope || selectedVersions.length === 0} onClick={() => setSelectedVersions([])} type="button">Clear all</button>
          </div>
        </div>
      </aside>

      <div className="flex min-h-[65vh] flex-col rounded-xl border border-line bg-surface">
        <div className="border-b border-line px-4 py-3">
          <h2 className="font-semibold text-ink">Questions for {displayName}</h2>
          <p className="text-xs text-muted">Answers use only the attached artifact versions and retain their original citations.</p>
        </div>
        {error ? <p className="m-4 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-900" role="alert">{error}</p> : null}
        {notice ? <p className="m-4 rounded-lg bg-tint p-3 text-sm text-ink" role="status">{notice}</p> : null}
        {conversation && conversation.artifact_version_ids.length === 0 ? (
          <p className="m-4 rounded-lg border border-line bg-paper p-4 text-sm text-muted">No artifacts are attached. Choose one or more saved versions, then select <strong>Save attachments</strong> to ask a question.</p>
        ) : null}
        {scopeDirty ? <p className="mx-4 rounded-lg bg-tint p-3 text-sm text-ink" role="status">You have unsaved attachment changes. Save them before sending a question.</p> : null}
        <div className="flex-1 space-y-4 overflow-auto p-4" aria-live="polite">
          {conversation?.messages.map((message) => (
            <ChatMessageView
              key={message.id}
              message={message}
              scopeLabels={message.artifact_version_ids.map((versionId) => {
                for (const [artifactId, items] of Object.entries(versions)) {
                  const version = items.find((item) => item.id === versionId);
                  if (version) {
                    const artifact = artifacts.find((item) => item.id === artifactId);
                    return `${artifact?.title ?? version.content.title} · v${version.version_number}`;
                  }
                }
                return `Artifact version ${versionId}`;
              })}
              openCitation={openCitation}
              setOpenCitation={setOpenCitation}
              onRetry={() => void retry(message.id)}
              retrying={sending}
            />
          ))}
          {sending ? <p className="text-sm text-muted" role="status">Retrieving artifact evidence and generating an answer…</p> : null}
          {!loading && conversation?.messages.length === 0 && conversation.artifact_version_ids.length > 0 ? <p className="text-sm text-muted">Ask your first question about these attached artifacts.</p> : null}
        </div>
        <form className="border-t border-line p-4" onSubmit={(event) => void sendQuestion(event)}>
          <label className="sr-only" htmlFor="chat-question">Ask about attached artifacts</label>
          <div className="flex items-end gap-2">
            <textarea id="chat-question" className="min-h-12 flex-1 resize-y rounded-lg border border-line bg-paper p-3 text-sm text-ink placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" maxLength={2000} placeholder={conversation?.artifact_version_ids.length ? "Ask a question about these saved artifacts…" : "Attach an artifact version to start…"} value={draft} onChange={(event) => setDraft(event.target.value)} disabled={!conversation?.artifact_version_ids.length || scopeDirty || sending} />
            <button className="rounded-lg bg-primary px-4 py-3 text-sm font-semibold text-white disabled:opacity-50" type="submit" disabled={!conversation?.artifact_version_ids.length || scopeDirty || !draft.trim() || sending}>Send</button>
          </div>
          <p className="mt-2 text-xs text-muted">Up to 2,000 characters. Artifact and question text are sent to configured AI providers to retrieve and answer.</p>
        </form>
      </div>
    </section>
  );
}

function ChatMessageView({
  message,
  scopeLabels,
  openCitation,
  setOpenCitation,
  onRetry,
  retrying,
}: {
  message: ChatMessage;
  scopeLabels: string[];
  openCitation: { messageId: string; order: number } | null;
  setOpenCitation: (value: { messageId: string; order: number } | null) => void;
  onRetry: () => void;
  retrying: boolean;
}) {
  const isAssistant = message.role === "assistant";
  const isOpen = (order: number) => openCitation?.messageId === message.id && openCitation.order === order;
  return (
    <article className={`max-w-3xl rounded-xl p-4 ${isAssistant ? "bg-paper" : "ml-auto bg-tint"}`}>
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{isAssistant ? "PodFlow" : "You"}</p>
      <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-ink">
        {isAssistant ? citeText(message.content, message.citations, (order) => setOpenCitation(isOpen(order) ? null : { messageId: message.id, order })) : message.content}
      </p>
      {scopeLabels.length ? <p className="mt-2 text-xs text-muted">Scope: {scopeLabels.join(", ")}</p> : null}
      {message.status === "pending" || message.status === "generating" ? <p className="mt-2 text-xs text-muted" role="status">Generating answer…</p> : null}
      {message.retrieval_mode === "keyword_fallback" ? <p className="mt-2 rounded-md bg-tint px-3 py-2 text-xs text-ink" role="status">Keyword-only retrieval was used because semantic embeddings were unavailable. Citations still point to saved artifact evidence.</p> : null}
      {message.status === "failed" ? <div className="mt-3 flex items-center gap-3">
        <p className="text-sm text-red-800">Answer failed ({message.failure_code ?? "unknown error"}).</p>
        <button className="rounded-md border border-line px-3 py-1.5 text-sm font-medium text-ink disabled:opacity-50" onClick={onRetry} type="button" disabled={retrying}>Retry</button>
      </div> : null}
      {isAssistant ? message.citations.map((citation) => (
        isOpen(citation.citation_order)
          ? <div key={`${message.id}-${citation.citation_order}`}>
            <button className="mt-2 text-xs text-muted underline" type="button" onClick={() => setOpenCitation(null)}>Close citation {citation.citation_order}</button>
            <CitationDetails citation={citation} />
          </div>
          : null
      )) : null}
    </article>
  );
}
