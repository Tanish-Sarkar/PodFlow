"use client";

import { useEffect, useState } from "react";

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
  const [document, setDocument] = useState<SharedDocumentData | null>(null);
  const [error, setError] = useState(false);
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
        if (active && current === requestNumber) { setDocument(data.snapshot); setError(false); }
      } catch { if (active && current === requestNumber) { setDocument(null); setError(true); } }
      if (active && current === requestNumber) timer = setTimeout(refresh, 30000);
    }
    const onVisible = () => { if (window.document.visibilityState === "visible") void refresh(); };
    void refresh();
    window.document.addEventListener("visibilitychange", onVisible);
    return () => { active = false; clearTimeout(timer); window.document.removeEventListener("visibilitychange", onVisible); };
  }, []);

  if (error) return <main className="mx-auto max-w-3xl p-8"><h1>Share unavailable</h1><p>This link may have expired or been revoked.</p></main>;
  if (!document) return <main className="p-8" role="status">Loading document…</main>;
  return <main className="mx-auto max-w-3xl space-y-6 p-8 text-ink">
    <header><h1 className="text-3xl font-semibold">{document.title}</h1><p className="mt-3 whitespace-pre-wrap">{document.summary}</p><p className="mt-2 text-sm text-muted">Evidence: {document.evidence_assessment}</p></header>
    {document.blocks.map((block, index) => <section key={index} className="space-y-2"><h2 className="text-lg font-semibold">{block.heading ?? ({ finding: "Key finding", relationship: "Relationship", open_question: "Open question", limitation: "Limitation" }[block.kind] ?? "Knowledge")}</h2><p className="whitespace-pre-wrap">{block.text} {block.citation_numbers.map((number) => <button type="button" key={number} onClick={() => window.document.getElementById(`reference-${number}`)?.scrollIntoView()} className="text-primary underline" aria-label={`Go to reference ${number}`}>[{number}] </button>)}</p></section>)}
    <section><h2 className="text-xl font-semibold">Source references</h2><ol className="mt-3 space-y-4">{document.citations.map((citation) => <li id={`reference-${citation.number}`} key={citation.number} className="rounded border border-line p-4"><strong>[{citation.number}] {citation.source_title}</strong>{safeUrl(citation.source_url) && <p><a href={safeUrl(citation.source_url) ?? undefined} target="_blank" rel="noreferrer" className="text-primary underline">Original source</a></p>}<p className="text-sm text-muted">Version {citation.resource_version_id} · {citation.locators.map((locator) => Object.entries(locator).filter(([key]) => key !== "kind").map(([key, value]) => `${key}: ${String(value)}`).join(", ")).join(" · ")}</p><blockquote className="mt-2 whitespace-pre-wrap">{citation.excerpt}</blockquote></li>)}</ol></section>
  </main>;
}
