import { PodFlowMark } from "./icons";
import { NAV_LINKS } from "./site-header";
import { ThemePreferenceControl } from "@/components/theme-provider";

export function SiteFooter() {
  return (
    <footer className="site-footer border-t border-line bg-surface">
      <div className="site-footer-inner flex flex-col px-6 pt-16 sm:px-10 lg:px-16">
        <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr]">
        <div className="max-w-2xl">
          <a
            href="#top"
            className="inline-flex items-center gap-2.5 rounded-md text-base font-semibold tracking-tight text-ink"
          >
            <PodFlowMark className="size-6" />
            PodFlow
          </a>
          <p className="mt-5 max-w-xl text-xl leading-relaxed text-body sm:text-2xl">
            Bring research together and keep useful knowledge connected to its sources.
          </p>
        </div>

        <div className="flex flex-col gap-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">Explore</p>
          <nav aria-label="Footer">
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm font-medium">
              {NAV_LINKS.map((link) => (
                <li key={link.href}>
                  <a href={link.href} className="link-quiet inline-flex min-h-9 items-center">
                    {link.label}
                  </a>
                </li>
              ))}
              <li>
                <a href="/login" className="link-quiet inline-flex min-h-9 items-center">
                  Sign in
                </a>
              </li>
            </ul>
          </nav>
          <ThemePreferenceControl compact />
        </div>
        <div className="flex flex-col gap-3 text-sm text-body">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">Contact</p>
          <p>hello@example.com</p>
          <p>+1 (555) 010-0123</p>
          <p className="text-xs text-muted">Placeholder contact details</p>
        </div>
        </div>
        <div className="footer-wordmark" aria-hidden="true">PodFlow</div>
      </div>
    </footer>
  );
}
