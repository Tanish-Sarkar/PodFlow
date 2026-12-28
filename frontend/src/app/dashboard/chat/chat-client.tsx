"use client";

import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  createChatConversation,
  getChatConversation,
  listArtifacts,
  listArtifactVersions,
  listChatConversations,
  replaceChatAttachments,
  renameChatConversation,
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
type PendingTurn = { question: ChatMessage; previousIds: Set<string> } | null;

function messageFor(error: unknown): string {
  if (error instanceof ResourceApiError) return error.message;
  return "PodFlow could not complete that chat action. Try again.";
}

function citeText(text: string, citations: ChatCitation[], openOrder: number | null, onOpen: (order: number) => void) {
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, index) => {
    const match = /^\[(\d+)\]$/.exec(part);
    if (!match) return <span key={`text-${index}`}>{part}</span>;
    const order = Number(match[1]);
    const citation = citations.find((item) => item.citation_order === order);
    if (!citation) return <span key={`missing-${index}`}>{part}</span>;
    return (
      <button
        className="sample-citation-marker mx-0.5 text-sm"
        key={`cite-${index}`}
        onClick={() => onOpen(order)}
        type="button"
        aria-label={`Open citation ${order}`}
        aria-expanded={openOrder === order}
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
      .filter(([key]) => key !== "kind")
      .map(([key, value]) => `${key.charAt(0).toUpperCase()}${key.slice(1)} ${String(value)}`).join(", ")).join(" · ")
    : "Locator unavailable";
  return (
    <div className="evidence-enter mt-3 rounded-lg border border-evidence bg-evidence-tint p-3 text-sm" role="region" aria-label={`Citation ${citation.citation_order} details`}>
      <p className="font-medium text-ink">{citation.artifact_title ?? "Saved artifact"}</p>
      <p className="mt-1 text-muted">{citation.source_title ?? "Source"}{locatorText && ` · ${locatorText}`}</p>
      <blockquote className="mt-2 border-l-2 border-primary/50 pl-3 text-ink">{citation.excerpt ?? "Saved excerpt unavailable."}</blockquote>
      <details className="mt-2 text-xs text-muted">
        <summary className="cursor-pointer">Version details</summary>
        <p className="mt-1 break-all">Artifact · {citation.artifact_version_id ?? "Unavailable"}</p>
        <p className="break-all">Source · {citation.source_version_id ?? "Unavailable"}</p>
      </details>
    </div>
  );
}

export function ChatClient({ accessToken, displayName }: Props) {
  const [artifacts, setArtifacts] = useState<KnowledgeArtifact[]>([]);
  const [versions, setVersions] = useState<Record<string, ArtifactVersion[]>>({});
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [conversation, setConversation] = useState<ChatConversation | null>(null);
  const [activeId, setActiveId] = useState("");
  const activeIdRef = useRef("");
  const loadSequence = useRef(0);
  const [selectedVersions, setSelectedVersions] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [savingScope, setSavingScope] = useState<string | null>(null);
  const [pendingTurns, setPendingTurns] = useState<Record<string, PendingTurn>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [openCitation, setOpenCitation] = useState<{ messageId: string; order: number } | null>(null);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [editingName, setEditingName] = useState(false);
  const [chatName, setChatName] = useState("");
  const [savingName, setSavingName] = useState(false);
  const scopeButtonRef = useRef<HTMLButtonElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const threadRef = useRef<HTMLDivElement>(null);
  const pending = conversation ? pendingTurns[conversation.id] : undefined;
  const isSending = pending !== undefined;
  const savedMessages = conversation?.messages ?? [];
  const messages = pending && !hasSavedQuestion(savedMessages, pending)
    ? [...savedMessages, pending.question]
    : savedMessages;
  const messageCount = messages.length;

  useLayoutEffect(() => {
    const thread = threadRef.current;
    if (thread && (messageCount || isSending)) thread.scrollTop = thread.scrollHeight;
  }, [activeId, isSending, messageCount]);

  const refreshConversation = useCallback(async (id: string) => {
    if (!accessToken) return;
    const sequence = ++loadSequence.current;
    const value = await getChatConversation(accessToken, id);
    if (activeIdRef.current !== id || loadSequence.current !== sequence) return;
    setConversation(value);
    setSelectedVersions(value.artifact_version_ids);
    return value;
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
      if (!activeIdRef.current) {
        activeIdRef.current = active.id;
        setActiveId(active.id);
        await refreshConversation(active.id);
      }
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

  const artifactGroups = useMemo(() => {
    const groups = new Map<string, { title: string; choices: ArtifactVersion[]; artifactIds: Set<string> }>();
    for (const artifact of artifacts) {
      const choices = versions[artifact.id] ?? [];
      const sourceIds = artifact.latest_version?.content.sources?.map((source) => source.resource_id).sort() ?? [];
      const key = sourceIds.length ? JSON.stringify([artifact.title, sourceIds]) : artifact.id;
      const group = groups.get(key) ?? { title: artifact.title, choices: [], artifactIds: new Set<string>() };
      group.choices.push(...choices);
      group.artifactIds.add(artifact.id);
      groups.set(key, group);
    }
    return [...groups.values()].map((group) => ({
      ...group,
      choices: group.choices.sort((a, b) => a.artifact_id === b.artifact_id
        ? b.version_number - a.version_number : b.created_at.localeCompare(a.created_at)),
    }));
  }, [artifacts, versions]);
  const scopeDirty = useMemo(() => {
    const saved = [...(conversation?.artifact_version_ids ?? [])].sort();
    const selected = [...selectedVersions].sort();
    return saved.length !== selected.length || saved.some((id, index) => id !== selected[index]);
  }, [conversation?.artifact_version_ids, selectedVersions]);

  function chooseVersion(choices: ArtifactVersion[], versionId: string) {
    setSelectedVersions((current) => [
      ...current.filter((id) => !choices.some((version) => version.id === id)),
      ...(versionId ? [versionId] : []),
    ]);
  }

  async function saveAttachments() {
    if (!accessToken || !conversation) return;
    const id = conversation.id;
    setSavingScope(id);
    setError(null);
    setNotice(null);
    try {
      const updated = await replaceChatAttachments(accessToken, id, selectedVersions);
      if (activeIdRef.current === id) {
        ++loadSequence.current;
        setConversation((current) => current?.id === id ? updated : current);
        setSelectedVersions(updated.artifact_version_ids);
        setNotice("Attached artifact versions updated. New questions will use this scope.");
        if (scopeButtonRef.current?.getClientRects().length && scopeOpen) scopeButtonRef.current.focus();
        setScopeOpen(false);
      }
    } catch (cause) {
      if (activeIdRef.current === id) setError(messageFor(cause));
    } finally {
      setSavingScope((current) => current === id ? null : current);
    }
  }

  async function startConversation() {
    if (!accessToken) return;
    const name = window.prompt("Name this chat", "New chat");
    if (name === null) return;
    const title = name.trim();
    if (!title || title.length > 100) {
      setError("Enter a chat name between 1 and 100 characters.");
      return;
    }
    const previousId = activeIdRef.current;
    setError(null);
    try {
      const created = await createChatConversation(accessToken, title);
      setConversations((items) => [created, ...items]);
      if (activeIdRef.current !== previousId) return;
      ++loadSequence.current;
      activeIdRef.current = created.id;
      setActiveId(created.id);
      setConversation(created);
      setSelectedVersions([]);
      setOpenCitation(null);
      setNotice("New conversation created. Attach artifact versions to begin.");
    } catch (cause) {
      if (activeIdRef.current === previousId) setError(messageFor(cause));
    }
  }

  async function selectConversation(id: string) {
    setEditingName(false);
    activeIdRef.current = id;
    setActiveId(id);
    setConversation(null);
    setSelectedVersions([]);
    setDraft("");
    setOpenCitation(null);
    setError(null);
    setNotice(null);
    try { await refreshConversation(id); }
    catch (cause) { if (activeIdRef.current === id) setError(messageFor(cause)); }
  }

  async function saveChatName(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !conversation || savingName) return;
    const title = chatName.trim();
    if (!title || title.length > 100) {
      setError("Enter a chat name between 1 and 100 characters.");
      return;
    }
    const id = conversation.id;
    setSavingName(true);
    setError(null);
    try {
      const updated = await renameChatConversation(accessToken, id, title);
      setConversations((items) => items.map((item) => item.id === id ? { ...item, title: updated.title } : item));
      if (activeIdRef.current === id) {
        setConversation((current) => current?.id === id ? { ...current, title: updated.title } : current);
        setEditingName(false);
      }
    } catch (cause) {
      if (activeIdRef.current === id) setError(messageFor(cause));
    } finally {
      setSavingName(false);
    }
  }

  async function sendQuestion(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !conversation || !conversation.artifact_version_ids.length || scopeDirty || isSending || !draft.trim()) return;
    const content = draft.trim();
    const id = conversation.id;
    const requestId = crypto.randomUUID();
    const turnInFlight = {
      previousIds: new Set(conversation.messages.map((message) => message.id)),
      question: {
        id: requestId, role: "user", content, created_at: new Date().toISOString(),
        status: null, failure_code: null, retrieval_mode: null, attempt: 0,
        artifact_version_ids: conversation.artifact_version_ids, citations: [],
      },
    } satisfies NonNullable<PendingTurn>;
    setDraft("");
    setPendingTurns((current) => ({ ...current, [id]: turnInFlight }));
    setError(null);
    setNotice(null);
    try {
      const turn = await submitChatQuestion(accessToken, id, requestId, content);
      if (activeIdRef.current === id) ++loadSequence.current;
      setConversation((current) => current?.id === id ? ({
        ...current,
        messages: [...current.messages.filter((item) => item.id !== turn.question.id && item.id !== turn.answer?.id),
          turn.question, ...(turn.answer ? [turn.answer] : [])],
      }) : current);
    } catch (cause) {
      if (activeIdRef.current === id) {
        setError(messageFor(cause));
        try {
          const refreshed = await refreshConversation(id);
          if (activeIdRef.current === id && refreshed && !hasSavedQuestion(refreshed.messages, turnInFlight)) {
            setDraft(content);
          }
        } catch { /* Keep the first, actionable error. */ }
      }
    } finally {
      finishSend(id);
    }
  }

  function finishSend(id: string) {
    setPendingTurns((current) => {
      const next = { ...current };
      delete next[id];
      return next;
    });
  }

  async function retry(messageId: string) {
    if (!accessToken || !conversation || isSending) return;
    const id = conversation.id;
    setPendingTurns((current) => ({ ...current, [id]: null }));
    setError(null);
    try {
      const turn = await retryChatQuestion(accessToken, id, messageId);
      if (activeIdRef.current === id) ++loadSequence.current;
      setConversation((current) => current?.id === id ? ({
        ...current,
        messages: [...current.messages.filter((item) =>
          item.id !== turn.question.id && item.id !== turn.answer?.id),
        turn.question, ...(turn.answer ? [turn.answer] : [])],
      }) : current);
    } catch (cause) {
      if (activeIdRef.current === id) {
        setError(messageFor(cause));
        try { await refreshConversation(id); } catch { /* Retain the retry error. */ }
      }
    } finally {
      finishSend(id);
    }
  }

  if (!accessToken) {
    return <section className="mx-auto max-w-3xl p-6" aria-labelledby="chat-title">
      <h1 id="chat-title" className="text-2xl font-semibold text-ink">Artifact chat</h1>
      <p className="mt-3 text-muted">Sign in with an account to use private artifact conversations.</p>
    </section>;
  }

  const attachmentCount = conversation?.artifact_version_ids.length ?? 0;

  return (
    <section className="chat-workspace mx-auto grid max-w-7xl gap-3 p-4 lg:gap-6 lg:p-6" aria-labelledby="chat-title">
      <aside className="min-w-0 space-y-3 lg:overflow-auto">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 id="chat-title" className="text-2xl font-semibold text-ink">Artifact chat</h1>
            <p className="mt-1 hidden text-sm text-muted sm:block">Ask about your saved research</p>
          </div>
          <button className="rounded-lg border border-line px-3 py-2 text-sm font-medium text-ink hover:bg-tint" onClick={() => void startConversation()} type="button">New chat</button>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {conversations.length > 1 && <>
            <label className="sr-only" htmlFor="conversation-select">Conversation</label>
            <select id="conversation-select" className="min-h-11 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 text-sm text-ink" value={activeId} onChange={(event) => void selectConversation(event.target.value)}>
              {conversations.map((item, index) => <option key={item.id} value={item.id}>{item.title || `Conversation ${index + 1}`}</option>)}
            </select>
          </>}
          {conversations.length === 1 && conversation && <p className="min-w-0 flex-1 truncate text-sm font-medium text-ink">{conversation.title || "Untitled chat"}</p>}
          {conversation && !editingName && <button type="button" className="text-sm text-primary underline" onClick={() => {
            setChatName(conversation.title ?? "");
            setEditingName(true);
          }}>Rename chat</button>}
          <button ref={scopeButtonRef} type="button" aria-expanded={scopeOpen} aria-controls="chat-scope" className="btn btn-secondary text-sm lg:hidden" onClick={() => setScopeOpen((open) => !open)}>
            {attachmentCount ? `Using ${attachmentCount} ${attachmentCount === 1 ? "artifact" : "artifacts"}` : "Choose artifacts"}
          </button>
        </div>
        {editingName && <form className="flex gap-2" onSubmit={(event) => void saveChatName(event)}>
          <label className="sr-only" htmlFor="chat-name">Chat name</label>
          <input id="chat-name" className="min-w-0 flex-1 rounded-lg border border-line bg-surface p-2 text-sm" value={chatName} onChange={(event) => setChatName(event.target.value)} maxLength={100} required autoFocus />
          <button type="submit" disabled={savingName} className="btn btn-primary text-sm">{savingName ? "Saving…" : "Save"}</button>
          <button type="button" disabled={savingName} onClick={() => setEditingName(false)} className="btn btn-secondary text-sm">Cancel</button>
        </form>}

        <div id="chat-scope" className={`${scopeOpen ? "block" : "hidden"} max-h-[42dvh] overflow-auto rounded-xl border border-line bg-surface p-4 lg:block lg:max-h-none`}>
          <h2 className="font-semibold text-ink">Attached artifacts</h2>
          <p className="mt-1 text-xs leading-5 text-muted">Choose one saved version per artifact. Your changes take effect together and apply to future questions.</p>
          {loading ? <p className="mt-4 text-sm text-muted" role="status">Loading saved artifacts…</p> : null}
          {!loading && artifacts.length === 0 ? <p className="mt-4 text-sm text-muted">Create a research brief first. Then attach its saved version to this chat.</p> : null}
          <div className="mt-3 space-y-3">
            {artifactGroups.map((group) => {
              const choices = group.choices;
              const latest = choices[0];
              const selected = selectedVersions.find((id) => choices.some((item) => item.id === id)) ?? "";
              const selectedVersion = choices.find((item) => item.id === selected);
              const hasNewer = Boolean(selectedVersion && latest && selectedVersion.id !== latest.id);
              const groupId = choices[0]?.id ?? [...group.artifactIds][0];
              return (
                <div className="rounded-lg border border-line p-3" key={groupId}>
                  <label className="block text-sm font-medium text-ink" htmlFor={`artifact-${groupId}`}>{group.title}</label>
                  <select
                    id={`artifact-${groupId}`}
                    aria-label={`Version for ${group.title}`}
                    className="mt-2 w-full rounded-md border border-line bg-paper p-2 text-sm text-ink"
                    value={selected}
                    onChange={(event) => chooseVersion(choices, event.target.value)}
                    disabled={!conversation || savingScope === conversation.id}
                  >
                    <option value="">Not attached</option>
                    {choices.map((version) => <option key={version.id} value={version.id}>
                      {group.artifactIds.size > 1
                        ? `Brief saved ${new Date(version.created_at).toLocaleString()} · v${version.version_number}`
                        : `Version ${version.version_number}`}{version.id === latest?.id ? " · latest" : ""}
                    </option>)}
                  </select>
                  {hasNewer ? <p className="mt-2 text-xs text-primary">A newer saved brief is available. Select it to update this chat.</p> : null}
                </div>
              );
            })}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <button className="rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={!conversation || savingScope === conversation.id || loading} onClick={() => void saveAttachments()} type="button">
              {savingScope === conversation?.id ? "Saving…" : "Save attachments"}
            </button>
            <button className="rounded-lg border border-line px-3 py-2 text-sm font-medium text-ink disabled:opacity-50" disabled={!conversation || savingScope === conversation.id || selectedVersions.length === 0} onClick={() => setSelectedVersions([])} type="button">Clear all</button>
          </div>
        </div>
      </aside>

      <div className="flex min-h-0 min-w-0 flex-col rounded-xl border border-line bg-surface">
        <div className="border-b border-line px-4 py-3">
          <h2 className="font-semibold text-ink">Questions for {displayName}</h2>
          <p className="text-xs text-muted">Answers use only the attached artifact versions and retain their original citations.</p>
        </div>
        {error ? <p className="mx-3 mt-2 rounded-lg border border-red-300 bg-red-50 p-2 text-sm text-red-800" role="alert">{error}</p> : null}
        {notice ? <p className="mx-3 mt-2 rounded-lg bg-tint p-2 text-sm text-ink" role="status">{notice}</p> : null}
        <div ref={threadRef} className="min-h-0 flex-1 space-y-4 overflow-auto p-4" aria-live="polite">
          {conversation && attachmentCount === 0 && (
            <div className="rounded-lg border border-line bg-paper p-4 text-sm text-muted">
              <p>No artifacts are attached.</p>
              {artifacts.length > 0
                ? <p className="mt-1">Choose a saved version and save your attachments to ask a question.</p>
                : <Link href="/dashboard#artifacts-heading" className="mt-2 inline-flex min-h-9 items-center font-medium text-primary underline">Create a research brief</Link>}
            </div>
          )}
          {scopeDirty && <p className="rounded-lg bg-tint p-3 text-sm text-ink" role="status">You have unsaved attachment changes. Save them before sending a question.</p>}
          {messages.map((message) => (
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
              retrying={isSending}
            />
          ))}
          {isSending && (
            <div className="w-fit rounded-xl bg-paper p-4" role="status" aria-label="PodFlow is thinking">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted" aria-hidden="true">PodFlow</p>
              <span className="mt-3 flex gap-1.5" aria-hidden="true">
                <span className="size-1.5 rounded-full bg-muted motion-safe:animate-pulse" />
                <span className="size-1.5 rounded-full bg-muted motion-safe:animate-pulse [animation-delay:150ms]" />
                <span className="size-1.5 rounded-full bg-muted motion-safe:animate-pulse [animation-delay:300ms]" />
              </span>
            </div>
          )}
          {!loading && conversation && messageCount === 0 && attachmentCount > 0 && (
            <div>
              <p className="text-sm text-muted">Ask your first question about these attached artifacts.</p>
              <button type="button" disabled={scopeDirty || isSending || Boolean(draft)} className="btn btn-secondary mt-2 min-h-11 text-left text-sm disabled:opacity-50" onClick={() => {
                setDraft("What are the main findings and what evidence supports them?");
                composerRef.current?.focus();
              }}>What are the main findings?</button>
            </div>
          )}
        </div>
        <form className="border-t border-line p-4" onSubmit={(event) => void sendQuestion(event)}>
          <label className="sr-only" htmlFor="chat-question">Ask about attached artifacts</label>
          <div className="flex items-end gap-2">
             <textarea id="chat-question" ref={composerRef} rows={2} className="min-h-12 min-w-0 flex-1 resize-y rounded-lg border border-line bg-paper p-3 text-base text-ink placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:text-sm" maxLength={2000} placeholder={attachmentCount ? "Ask about your saved artifacts…" : "Attach an artifact version to start…"} value={draft} onChange={(event) => setDraft(event.target.value)} disabled={!attachmentCount || scopeDirty || isSending} />
             <button className="rounded-lg bg-primary px-4 py-3 text-sm font-semibold text-white disabled:opacity-50" type="submit" disabled={!conversation?.artifact_version_ids.length || scopeDirty || !draft.trim() || isSending}>Send</button>
          </div>
          <p className="mt-2 text-xs text-muted">Up to 2,000 characters. Artifact and question text are sent to configured AI providers to retrieve and answer.</p>
        </form>
      </div>
    </section>
  );
}

function hasSavedQuestion(messages: ChatMessage[], pending: NonNullable<PendingTurn>) {
  return messages.some((message) => message.role === "user"
    && message.content === pending.question.content && !pending.previousIds.has(message.id));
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
        {isAssistant ? citeText(message.content, message.citations, openCitation?.messageId === message.id ? openCitation.order : null, (order) => setOpenCitation(isOpen(order) ? null : { messageId: message.id, order })) : message.content}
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
