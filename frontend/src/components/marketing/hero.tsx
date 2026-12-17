import { HeroPreview } from "./hero-preview";
import { ArrowRightIcon } from "./icons";
import { SampleCitation } from "./sample-citation";

export function Hero() {
  return (
    <>
      <section aria-labelledby="hero-heading" className="landscape-hero">
        <div className="landscape-plate" aria-hidden="true" />
        <div className="landscape-tint" aria-hidden="true" />
        <div className="landscape-copy">
          <h1 id="hero-heading" className="landscape-title text-balance">
            From scattered sources <span>to answers you can cite.</span>
          </h1>
          <p className="landscape-description">
            Bring your links and documents together, save what you learn, and trace each cited answer back to the source.
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
            <a href="/login?mode=signup" className="btn landscape-cta">
              Get started <ArrowRightIcon className="size-4" />
            </a>
            <a href="#product-preview" className="btn landscape-preview-link">Explore the sample</a>
          </div>
          <div className="mt-6"><SampleCitation /></div>
        </div>
      </section>
      <section id="product-preview" aria-labelledby="product-preview-title" className="product-preview mx-auto w-full max-w-6xl px-4 py-12 sm:px-8 sm:py-16">
        <h2 id="product-preview-title" className="heading-3 mx-auto mb-6 max-w-xl text-center text-balance">Explore the research brief.</h2>
        <HeroPreview />
      </section>
    </>
  );
}
