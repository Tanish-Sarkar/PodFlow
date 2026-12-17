"use client";

import { useLayoutEffect } from "react";
import Link from "next/link";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { Container } from "./section";
import { TaglineReveal } from "./tagline-reveal";

const chapters = [
  { step: "01", title: "Bring the sources together", body: "Add research links and supported files to one workspace, ready to process as a collection.", visual: "sources", label: "A set of source cards" },
  { step: "02", title: "See what is ready", body: "Follow extraction status by source. Retry issues and choose the material you want to carry forward.", visual: "extract", label: "Source readiness at a glance" },
  { step: "03", title: "Keep the useful ideas", body: "Create a Knowledge Artifact with structured findings and references back to the source passages.", visual: "artifact", label: "An artifact connected to its evidence" },
  { step: "04", title: "Ask with the evidence in view", body: "Choose artifact versions for a conversation, then open a citation to inspect its excerpt and location.", visual: "answer", label: "An answer with visible citations" },
];

function JourneyVisual({ kind }: { kind: string }) {
  return <div className={`journey-visual journey-visual-${kind}`} aria-hidden="true">
    {kind === "sources" && <><span className="journey-chip">Article · Research notes</span><span className="journey-chip">PDF · Interview study</span><span className="journey-chip">Web · Field report</span></>}
    {kind === "extract" && <><div className="journey-row"><span className="journey-dot" /> Article <b>Ready</b></div><div className="journey-row"><span className="journey-dot journey-dot-working" /> Interview study <b>Extracting</b></div><div className="journey-row"><span className="journey-dot journey-dot-muted" /> Field report <b>Needs attention</b></div></>}
    {kind === "artifact" && <><p className="journey-kicker">KNOWLEDGE ARTIFACT</p><div className="journey-line journey-line-wide"/><div className="journey-line"/><div className="journey-evidence">Key idea <span>Source · page 4</span></div></>}
    {kind === "answer" && <><p className="journey-question">What do these sources agree on?</p><p className="journey-answer">The strongest shared finding is tied to the original passages <span>[1]</span><span>[2]</span>.</p></>}
  </div>;
}

export function ResearchJourney() {
  useLayoutEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add("(prefers-reduced-motion: no-preference)", () => {
      const hero = document.querySelector(".landscape-hero");
      const plate = hero?.querySelector(".landscape-plate");
      const tint = hero?.querySelector(".landscape-tint");
      if (!hero || !plate || !tint) return;
      const transition = gsap.timeline({
        scrollTrigger: { trigger: hero, start: "top top", end: "bottom 35%", scrub: true },
      });
      transition.to(plate, { yPercent: 10, scale: 1.07, ease: "none" }, 0);
      transition.to(tint, { opacity: 0.76, ease: "none" }, 0);
    });
    return () => media.revert();
  }, []);

  return <section id="workflow" aria-labelledby="journey-title" className="research-journey">
    <Container className="py-16 sm:py-24">
      <div className="mx-auto max-w-3xl text-center">
        <p className="eyebrow">From scattered sources to useful context</p>
        <h2 id="journey-title" className="heading-2 mt-4 text-ink">Research that stays connected to where it came from.</h2>
        <p className="body-3 mt-5 text-body">Bring material together, shape it into an artifact, then return to the evidence when a new question comes up.</p>
      </div>
      <ol aria-label="PodFlow research workflow" className="journey-bento mt-8 grid list-none gap-4 p-0">
          {chapters.map((chapter) => <li key={chapter.step} className="journey-panel">
            <div className="journey-panel-content h-full rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
            <div className="journey-panel-head"><p className="caption-3 text-evidence">STEP {chapter.step}</p><span className="journey-panel-label">{chapter.label}</span></div>
            <JourneyVisual kind={chapter.visual}/>
            <h3 className="heading-5 mt-6 text-ink">{chapter.title}</h3>
            <p className="body-6 mt-3 max-w-md text-body">{chapter.body}</p>
            </div>
          </li>)}
          <li className="journey-photo rounded-2xl" aria-label="A winding walkway through a misty forest">
            <span className="sr-only">A winding walkway through a misty forest</span>
          </li>
      </ol>
      <div className="research-callout mt-12 flex flex-col justify-center gap-8 overflow-hidden rounded-3xl p-8 text-white sm:p-16">
        <div className="research-callout-lens" aria-hidden="true" />
        <TaglineReveal text="Keep the findings. Keep the evidence behind them." />
        <div>
          <p className="body-3 text-on-dark">Reopen the exact research brief you saved, ask about it later, or share a version with its citations intact.</p>
          <Link href="/login?mode=signup" className="btn landscape-cta mt-5">Get started</Link>
        </div>
      </div>
      <section aria-labelledby="faq-title" className="mx-auto mt-14 max-w-2xl">
        <h2 id="faq-title" className="heading-3 text-center">Before you get started</h2>
        <div className="mt-6 divide-y divide-line rounded-2xl border border-line bg-surface px-5">
          <details className="faq-item">
            <summary className="cursor-pointer font-medium text-ink">What can I add as a source?</summary>
            <p className="mt-2 text-sm leading-6 text-body">Add supported web links or upload PDF, Word, and Markdown files. Some pages require sign-in and some PDFs have no readable text.</p>
          </details>
          <details className="faq-item">
            <summary className="cursor-pointer font-medium text-ink">What can I save or export?</summary>
            <p className="mt-2 text-sm leading-6 text-body">Save a research brief as a Knowledge Artifact. You can reopen it or export a saved version as Markdown, Word, or PDF.</p>
          </details>
          <details className="faq-item">
            <summary className="cursor-pointer font-medium text-ink">Who can see a shared brief?</summary>
            <p className="mt-2 text-sm leading-6 text-body">Anyone with the share link can see that version and its cited excerpts for 24 hours. You can revoke the link from the artifact.</p>
          </details>
        </div>
      </section>
    </Container>
  </section>;
}
