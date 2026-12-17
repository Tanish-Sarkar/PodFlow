"use client";

import { useState } from "react";
import { sampleSources } from "./sample-content";

export function SampleCitation() {
  const source = sampleSources[1];
  const [open, setOpen] = useState(false);

  return (
    <div id="evidence" className="sample-citation mx-auto w-full max-w-lg rounded-2xl border border-line bg-surface p-4 text-left text-ink shadow-card">
      <p className="caption-3 text-evidence">Illustrative sample</p>
      <p className="mt-1 text-sm leading-6">
        <span className={open ? "rounded bg-evidence-tint text-ink" : undefined}>A short written rationale helps the next person understand a decision.</span>{" "}
        <button
          type="button"
          aria-expanded={open}
          aria-controls="sample-source"
          aria-label={`${open ? "Hide" : "Open"} citation 2: ${source.title}`}
          className="sample-citation-marker"
          onClick={() => setOpen((value) => !value)}
        >
          2
        </button>
      </p>
      <div id="sample-source" aria-live="polite" className="mt-3 min-h-20 rounded-lg bg-paper px-3 py-2">
        {open ? (
          <div className="evidence-enter">
            <p className="caption-3 text-evidence">{source.title} · {source.locator}</p>
            <blockquote className="mt-1 text-sm leading-5 text-body">“{source.excerpt}”</blockquote>
          </div>
        ) : (
          <p className="pt-2 text-sm text-muted">Open citation 2 to read the source passage.</p>
        )}
      </div>
    </div>
  );
}
