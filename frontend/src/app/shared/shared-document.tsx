"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { PodFlowMark } from "@/components/marketing/icons";

interface SharedDocumentData {
  document_schema_version: string;
  title: string;
  summary: string;
  evidence_assessment: string;
  blocks: Array<{ kind: string; heading: string | null; text: string; citation_numbers: number[] }>;
  citations: Array<{ number: number; source_title: string; source_url: string | null; resource_version_id: string; excerpt: string; locators: Array<Record<string, unknown>> }>;
}

function safeUrl(value: string | null): string | null {
  if (!value) return null;
  try { const parsed = new URL(value); return ["https:", "http:"].includes(parsed.protocol) ? parsed.href : null; }
  catch { return null; }
}

export default function SharedDocument() {
  const [snapshot, setSnapshot] = useState<SharedDocumentData | null>(null);
  const [error, setError] = useState(false);
  const [activeReference, setActiveReference] = useState<number | null>(null);
  const claimRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const token = window.location.hash.slice(1);
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let requestNumber = 0;
    const base = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
    async function refresh() {
      clearTimeout(timer);
      const current = ++requestNumber;
      try {
        if (!token) throw new Error("missing token");
        const response = await fetch(`${base}/api/v1/shares/${encodeURIComponent(token)}`, { cache: "no-store", referrerPolicy: "no-referrer" });
        if (!response.ok) throw new Error("unavailable");
        const data = await response.json() as { snapshot: SharedDocumentData };
        if (data.snapshot.document_schema_version !== "1.0") throw new Error("unsupported");
        if (active && current === requestNumber) { setSnapshot(data.snapshot); setError(false); }
      } catch { if (active && current === requestNumber) { setSnapshot(null); setError(true); } }
      if (active && current === requestNumber) timer = setTimeout(refresh, 30000);
    }
    const onVisible = () => { if (window.document.visibilityState === "visible") void refresh(); };
    void refresh();
    window.document.addEventListener("visibilitychange", onVisible);
    return () => { active = false; clearTimeout(timer); window.document.removeEventListener("visibilitychange", onVisible); };
  }, []);

  function openReference(number: number, claim: HTMLButtonElement) {
    const reference = document.getElementById(`reference-${number}`);
    if (!reference) return;
    claimRef.current = claim;
    setActiveReference(number);
    reference.focus({ preventScroll: true });
    reference.scrollIntoView({ block: "center" });
  }

  function backToClaim() {
    setActiveReference(null);
    claimRef.current?.focus({ preventScroll: true });
    claimRef.current?.scrollIntoView({ block: "center" });
  }

  return (
    <main className="mx-auto max-w-3xl space-y-8 px-5 py-8 text-ink sm:px-8">
      <header className="border-b border-line pb-5">
        <Link href="/" className="inline-flex min-h-11 items-center gap-2 rounded-md font-semibold">
          <PodFlowMark className="size-7" /> PodFlow
        </Link>
      </header>
      {error && <div role="status">
        <h1 className="heading-4">This shared brief is unavailable</h1>
        <p className="mt-3 text-body">The link may have expired or been revoked. Ask the sender for a new link.</p>
      </div>}
      {!snapshot && !error && <p role="status" className="text-muted">Loading the shared brief…</p>}
      {snapshot && <>
        <div>
          <p className="caption-3 text-evidence">Shared research brief</p>
          <h1 className="heading-3 mt-2 text-balance">{snapshot.title}</h1>
          <p className="mt-4 whitespace-pre-wrap text-body">{snapshot.summary}</p>
          <p className="mt-2 text-sm text-muted">Evidence assessment · {snapshot.evidence_assessment}</p>
        </div>
        {snapshot.blocks.map((block, index) => (
          <section key={index} className="space-y-2">
            <h2 className="text-lg font-semibold">{block.heading ?? ({ finding: "Key finding", relationship: "Relationship", open_question: "Open question", limitation: "Limitation" }[block.kind] ?? "Knowledge")}</h2>
            <p className="whitespace-pre-wrap leading-7 text-body">{block.text} {block.citation_numbers.map((number) => (
              <button type="button" key={number} onClick={(event) => openReference(number, event.currentTarget)} className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-md bg-evidence-tint font-semibold text-evidence" aria-label={`Go to reference ${number}`}>{number}</button>
            ))}</p>
          </section>
        ))}
        <section>
          <h2 className="text-xl font-semibold">Source references</h2>
          <ol className="mt-3 space-y-4">
            {snapshot.citations.map((citation) => {
              const url = safeUrl(citation.source_url);
              return (
                <li id={`reference-${citation.number}`} tabIndex={-1} key={citation.number} className={`rounded-xl border p-4 ${activeReference === citation.number ? "border-evidence bg-evidence-tint" : "border-line bg-surface"}`}>
                  <strong>[{citation.number}] {citation.source_title}</strong>
                  {url && <p><a href={url} target="_blank" rel="noreferrer" className="text-primary underline">Original source</a></p>}
                  <p className="mt-1 text-sm text-muted">{citation.locators.map((locator) => Object.entries(locator).filter(([key]) => key !== "kind").map(([key, value]) => `${key.charAt(0).toUpperCase()}${key.slice(1)} ${String(value)}`).join(", ")).join(" · ")}</p>
                  <blockquote className="mt-2 whitespace-pre-wrap text-body">{citation.excerpt}</blockquote>
                  {activeReference === citation.number && <button type="button" className="link-quiet mt-3 min-h-9 text-sm underline" onClick={backToClaim}>Back to the claim</button>}
                </li>
              );
            })}
          </ol>
        </section>
      </>}
    </main>
  );
}
