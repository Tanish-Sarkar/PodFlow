import type { CSSProperties } from "react";
import { EvidenceTarget } from "./citations";
import { SourceKindIcon } from "./icons";
import type { SampleSource } from "./sample-content";

export function SourceCard({
  source,
  flowIndex,
}: {
  source: SampleSource;
  flowIndex: number;
}) {
  return (
    <EvidenceTarget
      n={source.n}
      className="flow-card h-full rounded-lg border border-line bg-surface p-3"
      style={{ "--flow-i": flowIndex } as CSSProperties}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-body">
          <SourceKindIcon kind={source.kind} className="size-4 text-primary" />
          {source.label}
        </span>
        <span
          className="ev-badge inline-flex size-5 items-center justify-center rounded-md border border-line bg-paper text-xs font-semibold text-ink"
          aria-label={`Source ${source.n}`}
        >
          {source.n}
        </span>
      </div>
      <p className="mt-2 text-[13px] leading-snug font-medium text-ink">{source.title}</p>
      <p className="mt-1 font-mono text-xs text-muted">{source.locator}</p>
      <blockquote className="mt-2 line-clamp-2 border-l-2 border-line pl-2 text-xs leading-relaxed text-body">
        &ldquo;{source.excerpt}&rdquo;
      </blockquote>
    </EvidenceTarget>
  );
}
