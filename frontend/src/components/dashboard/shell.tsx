"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { PodFlowMark } from "@/components/marketing/icons";
type DashboardIdentity = { isDev: boolean; displayName: string; displayEmail: string };
import {
  OverviewIcon,
  KnowledgeIcon,
  ChatIcon,
  LinkIcon,
  SignOutIcon,
  MenuIcon,
  CloseIcon,
} from "./icons";
import { cn } from "@/lib/utils";
import { createLogger } from "@/lib/logger";
import { ThemePreferenceControl } from "@/components/theme-provider";

const log = createLogger("DashboardShell");

// ---------------------------------------------------------------------------
// Nav items
// ---------------------------------------------------------------------------
interface NavItem {
  href: string;
  label: string;
  Icon: React.FC<{ className?: string }>;
  section?: string;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Home", Icon: OverviewIcon },
  { href: "/dashboard#add-resources-heading", label: "Sources", Icon: LinkIcon, section: "add-resources-heading" },
  { href: "/dashboard#artifacts-heading", label: "Artifacts", Icon: KnowledgeIcon, section: "artifacts-heading" },
  { href: "/dashboard/chat", label: "Chat", Icon: ChatIcon },
];

// ---------------------------------------------------------------------------
// Single nav link
// ---------------------------------------------------------------------------
function NavLink({
  item,
  active,
  onClick,
}: {
  item: NavItem;
  active: boolean;
  onClick?: (item: NavItem) => void;
}) {
  const { href, label, Icon } = item;

  return (
    <Link
      href={href}
      onNavigate={() => {
        log.info("Nav link clicked", { href, label });
        onClick?.(item);
      }}
      className={cn(
        "workspace-nav-link relative z-10 flex min-h-12 items-center gap-3 rounded-l-full px-3 text-sm font-medium",
        active && "font-semibold",
      )}
      aria-current={active ? "page" : undefined}
    >
      <span className="workspace-nav-icon"><Icon className="size-[18px]" /></span>
      <span className="flex-1">{label}</span>
    </Link>
  );
}

// ---------------------------------------------------------------------------
// Sidebar content (shared between desktop and mobile drawer)
// ---------------------------------------------------------------------------
function SidebarContent({
  session,
  pathname,
  hash,
  onSignOut,
  onLinkClick,
}: {
  session: DashboardIdentity;
  pathname: string;
  hash: string;
  onSignOut: () => void;
  onLinkClick: (item: NavItem) => void;
}) {
  const section = NAV_ITEMS.find((item) => item.section && hash === `#${item.section}`);
  const activeIndex = NAV_ITEMS.findIndex((item) => {
    if (pathname.startsWith("/dashboard/artifacts/")) return item.label === "Artifacts";
    if (pathname === "/dashboard" && section) return item === section;
    return item.href === pathname;
  });

  return (
    <div className="workspace-rail flex h-full flex-col">
      {/* Logo */}
      <div className="flex h-16 shrink-0 items-center border-b border-line px-4">
        <Link
          href="/dashboard"
          onNavigate={() => onLinkClick(NAV_ITEMS[0])}
          className="inline-flex items-center gap-2.5 rounded-md text-base font-semibold tracking-tight text-white"
          aria-label="PodFlow dashboard"
        >
          <PodFlowMark className="size-7" />
          <span>PodFlow</span>
        </Link>
      </div>

      {/* Nav */}
      <nav aria-label="Dashboard navigation" className="flex-1 py-5 pl-4">
        <ul className="workspace-nav-list relative grid gap-2" data-active={activeIndex >= 0} style={{ "--nav-row": Math.max(0, activeIndex) } as React.CSSProperties}>
          {NAV_ITEMS.map((item, index) => (
            <li key={item.href}>
              <NavLink
                item={item}
                active={index === activeIndex}
                onClick={onLinkClick}
              />
            </li>
          ))}
        </ul>
      </nav>

      {/* Footer: account + sign-out */}
      <div className="shrink-0 border-t border-line px-3 py-3">
        <ThemePreferenceControl />
        {/* Developer-preview badge */}
        {session.isDev && <div className="mb-3 flex items-center gap-2 rounded-lg border border-dashed border-amber-300 bg-amber-50 px-3 py-2">
          <span
            className="flex size-5 shrink-0 items-center justify-center rounded bg-amber-400 text-[9px] font-bold text-white"
            aria-hidden="true"
          >
            DEV
          </span>
          <div className="min-w-0">
            <p className="truncate text-[12px] font-semibold text-amber-800">
              Developer Preview
            </p>
            <p className="truncate text-[11px] text-amber-700">
              Mock session — not real auth
            </p>
          </div>
        </div>}

        {/* Account row */}
        <div className="mb-2 flex items-center gap-2.5 rounded-lg px-2 py-2">
          <div
            className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[13px] font-semibold text-primary"
            aria-hidden="true"
          >
            {session.displayName.charAt(0).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13px] font-medium text-ink">{session.displayName}</p>
            <p className="truncate text-[11px] text-muted">{session.displayEmail}</p>
          </div>
        </div>

        {/* Back to website */}
        <Link
          href="/"
          className="mb-1 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-[13px] font-medium text-muted transition-colors duration-150 hover:bg-paper hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        >
          <span aria-hidden="true" className="text-base leading-none">←</span>
          <span>Back to Website</span>
        </Link>

        {/* Sign out */}
        <button
          type="button"
          id="dashboard-sign-out"
          onClick={onSignOut}
          className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium text-muted transition-colors duration-150 hover:bg-paper hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        >
          <SignOutIcon className="size-4 shrink-0" />
          Sign out
        </button>
      </div>
    </div>
  );
}


// ---------------------------------------------------------------------------
// Top bar for mobile
// ---------------------------------------------------------------------------
function TopBar({
  onMenuOpen,
  menuOpen,
}: {
  onMenuOpen: () => void;
  menuOpen: boolean;
}) {
  return (
    <header className="flex h-14 items-center justify-between border-b border-line bg-surface px-4 md:hidden">
      <Link
        href="/dashboard"
        className="inline-flex items-center gap-2 text-[15px] font-semibold text-ink"
        aria-label="PodFlow dashboard"
      >
        <PodFlowMark className="size-6" />
        <span>PodFlow</span>
      </Link>
      <button
        type="button"
        id="mobile-menu-open"
        onClick={onMenuOpen}
        className="inline-flex size-11 items-center justify-center rounded-lg text-muted transition-colors hover:bg-paper hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        aria-label="Open navigation menu"
        aria-expanded={menuOpen}
        aria-haspopup="dialog"
        aria-controls="workspace-navigation"
      >
        <MenuIcon className="size-5" />
      </button>
    </header>
  );
}

// ---------------------------------------------------------------------------
// App shell
// ---------------------------------------------------------------------------
export function DashboardShell({
  session,
  onSignOut,
  children,
}: {
  session: DashboardIdentity;
  onSignOut: () => void;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [hash, setHash] = useState("");
  const drawerRef = useRef<HTMLDialogElement>(null);
  const pendingFocus = useRef<NavItem | null>(null);

  useEffect(() => {
    const updateHash = () => setHash(window.location.hash);
    updateHash();
    window.addEventListener("hashchange", updateHash);
    window.addEventListener("popstate", updateHash);
    return () => {
      window.removeEventListener("hashchange", updateHash);
      window.removeEventListener("popstate", updateHash);
    };
  }, [pathname]);

  useLayoutEffect(() => {
    const drawer = drawerRef.current;
    if (!mobileOpen || !drawer) return;
    drawer.showModal();
    const wide = window.matchMedia("(min-width: 48rem)");
    const closeOnDesktop = () => {
      if (wide.matches) setMobileOpen(false);
    };
    wide.addEventListener("change", closeOnDesktop);
    return () => {
      wide.removeEventListener("change", closeOnDesktop);
      drawer.close();
    };
  }, [mobileOpen]);

  useEffect(() => {
    const destination = pendingFocus.current;
    if (mobileOpen || !destination || pathname !== destination.href.split("#")[0]) return;
    pendingFocus.current = null;
    document.getElementById(destination.section ?? "dashboard-main")?.focus({ preventScroll: true });
  }, [hash, mobileOpen, pathname]);

  function selectDestination(item: NavItem) {
    if (mobileOpen) pendingFocus.current = item;
    setHash(item.section ? `#${item.section}` : "");
    setMobileOpen(false);
  }

  log.debug("DashboardShell render", { pathname, mobileOpen, displayName: session.displayName });

  function closeMobile() {
    setMobileOpen(false);
  }

  function openMobile() {
    log.info("Mobile navigation drawer opened");
    setMobileOpen(true);
  }

  return (
    <div className="flex min-h-screen bg-paper">
      {/* ---------------------------------------------------------------- */}
      {/* Desktop sidebar                                                    */}
      {/* ---------------------------------------------------------------- */}
      <aside
        className="sticky top-0 hidden h-dvh w-52 shrink-0 md:flex md:flex-col"
        aria-label="Application sidebar"
      >
        <SidebarContent
          session={session}
          pathname={pathname}
          hash={hash}
          onSignOut={onSignOut}
          onLinkClick={selectDestination}
        />
      </aside>

      {/* ---------------------------------------------------------------- */}
      {/* Mobile drawer overlay                                              */}
      {/* ---------------------------------------------------------------- */}
      <dialog
        id="workspace-navigation"
        ref={drawerRef}
        aria-label="Navigation"
        className="workspace-dialog fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none bg-transparent text-ink"
        onCancel={(event) => { event.preventDefault(); closeMobile(); }}
        onClick={(event) => { if (event.target === event.currentTarget) closeMobile(); }}
      >
        {mobileOpen && (
          <div className="workspace-drawer relative h-full w-72 max-w-[calc(100%-3rem)] overflow-auto bg-surface shadow-lift">
            <div className="absolute right-2 top-2 z-20">
              <button
                type="button"
                id="mobile-menu-close"
                onClick={closeMobile}
                className="inline-flex size-11 items-center justify-center rounded-lg text-white hover:bg-white/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
                aria-label="Close navigation menu"
              >
                <CloseIcon className="size-5" />
              </button>
            </div>
            <SidebarContent
              session={session}
              pathname={pathname}
              hash={hash}
              onSignOut={onSignOut}
              onLinkClick={selectDestination}
            />
          </div>
        )}
      </dialog>

      {/* ---------------------------------------------------------------- */}
      {/* Main content area                                                  */}
      {/* ---------------------------------------------------------------- */}
      <div className="flex flex-1 flex-col min-w-0">
        {/* Mobile top bar */}
        <TopBar onMenuOpen={openMobile} menuOpen={mobileOpen} />

        {/* Page content */}
        <main id="dashboard-main" tabIndex={-1} className="flex-1 overflow-auto outline-none">
          {children}
        </main>
      </div>
    </div>
  );
}
