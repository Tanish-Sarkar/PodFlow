/**
 * Illustrative sample content for the product previews on the marketing page.
 * Nothing here is real research or a real source; previews label it as such.
 */

export type SampleSource = {
  n: 1 | 2 | 3;
  kind: "video" | "article" | "document";
  label: string;
  title: string;
  locator: string;
  excerpt: string;
};

export const sampleSources: readonly SampleSource[] = [
  {
    n: 1,
    kind: "document",
    label: "Transcript",
    title: "Handoff retrospective (PDF)",
    locator: "Page 4",
    excerpt: "We remembered what we chose, but not why we chose it.",
  },
  {
    n: 2,
    kind: "article",
    label: "Article",
    title: "Decision logs in practice",
    locator: "Paragraph 4",
    excerpt: "A two-sentence rationale beside each decision is what later readers actually use.",
  },
  {
    n: 3,
    kind: "document",
    label: "Document",
    title: "Handoff checklist (PDF)",
    locator: "Page 2",
    excerpt: "Each checklist item links to the place the decision was recorded.",
  },
];

export const sampleArtifact = {
  title: "Why decisions get lost between teams",
  version: "v3",
  thesis:
    "Teams rarely forget what they decided. They forget why, and the reason tends to disappear at the handoff.",
  keyIdeas: [
    { text: "The decision survives; its rationale does not.", cites: [1] },
    { text: "Short written reasons travel better than meeting notes.", cites: [2] },
    { text: "A checklist is only as useful as the links inside it.", cites: [3] },
  ],
} as const;

export const SAMPLE_QUESTION = "Why do handoffs lose decisions?";
