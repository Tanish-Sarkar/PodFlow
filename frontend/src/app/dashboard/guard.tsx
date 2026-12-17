"use client";

import { createContext, useContext, useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { getSupabase } from "@/lib/supabase";
import { isDevEnvironment, readDevSession, clearDevSession, type DevPreviewSession } from "@/lib/dev-session";
import { DashboardShell } from "@/components/dashboard/shell";
import type { Session } from "@supabase/supabase-js";

const WorkspaceSession = createContext<{ accessToken: string | null; displayName: string } | null>(null);

export function useWorkspaceSession() {
  const session = useContext(WorkspaceSession);
  if (!session) throw new Error("Workspace session provider is missing.");
  return session;
}

export default function DashboardGuard({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const [account, setAccount] = useState<Session | null>(null);
  const [preview, setPreview] = useState<DevPreviewSession | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const dev = isDevEnvironment() ? readDevSession() : null;
    let supabase;
    try { supabase = getSupabase(); } catch {
      if (dev) {
        // Restore the browser-only preview when real account settings are unavailable.
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setPreview(dev);
        setLoading(false);
      } else { router.replace("/login"); }
      return;
    }
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!active) return;
      setAccount(session);
      setPreview(session ? null : dev);
      setLoading(false);
      if (!session && !dev) router.replace("/login");
    });
    return () => { active = false; subscription.unsubscribe(); };
  }, [router]);

  async function signOut() {
    if (account) {
      const { error } = await getSupabase().auth.signOut();
      if (error) { window.alert("Sign out failed. Please try again."); return; }
    }
    clearDevSession();
    router.replace("/");
  }

  if (loading || (!account && !preview)) return <div className="flex min-h-screen items-center justify-center" role="status">Loading account…</div>;
  const email = account?.user.email ?? preview?.displayEmail ?? "";
  const identity = preview ?? { isDev: false as const, displayName: email.split("@")[0] || "User", displayEmail: email };
  return (
    <WorkspaceSession.Provider value={{ accessToken: account?.access_token ?? null, displayName: identity.displayName }}>
      <DashboardShell session={identity} onSignOut={signOut}>{children}</DashboardShell>
    </WorkspaceSession.Provider>
  );
}
