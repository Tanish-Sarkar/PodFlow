import { MobileNav } from "./mobile-nav";
import { PodFlowMark } from "./icons";

export const NAV_LINKS = [
  { href: "#workflow", label: "How it works" },
  { href: "#evidence", label: "Evidence" },
] as const;

export function SiteHeader() {
  return (
    <header className="site-nav-frame sticky top-0 z-40 mx-auto w-full max-w-7xl px-4 pt-3">
      <div className="relative mx-auto flex h-14 w-full items-center justify-between gap-3 rounded-full border border-line bg-paper/95 px-4 shadow-card sm:px-6">
        <a
          href="#top"
          className="inline-flex items-center gap-2.5 rounded-md text-base font-semibold tracking-tight text-ink"
          aria-label="PodFlow, back to top"
        >
          <PodFlowMark />
          PodFlow
        </a>

        <nav aria-label="Primary" className="hidden lg:block">
          <ul className="m-0 flex list-none items-center gap-8 p-0 text-sm font-medium">
            {NAV_LINKS.map((link) => (
              <li key={link.href}>
                <a href={link.href} className="link-quiet">
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex items-center gap-4">
          <a href="/login" className="btn btn-secondary hidden rounded-full sm:inline-flex">
            Sign in
          </a>
          <MobileNav links={NAV_LINKS} />
        </div>
      </div>
    </header>
  );
}
