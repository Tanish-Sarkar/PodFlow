"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { PodFlowMark } from "@/components/marketing/icons";
import { getSupabase } from "@/lib/supabase";
import { clearDevSession, writeDevSession } from "@/lib/dev-session";

type LoginMode = "signin" | "signup" | "preview" | "forgot" | "reset";

const formCopy = {
  signin: { title: "Sign in", description: "Return to your sources, research briefs, and conversations.", action: "Sign in" },
  signup: { title: "Create account", description: "Start your workspace for research you can trace back to the source.", action: "Create account" },
  preview: { title: "Developer sign in", description: "Sign in to open the development preview.", action: "Sign in" },
  forgot: { title: "Reset your password", description: "Enter the email address you use for PodFlow.", action: "Send reset link" },
  reset: { title: "Choose a new password", description: "Use a new password for your PodFlow account.", action: "Update password" },
} satisfies Record<LoginMode, { title: string; description: string; action: string }>;

export default function LoginPage() {
  return (
    <main className="grid min-h-dvh place-items-center px-4 py-8">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-3xl border border-line bg-surface shadow-lift md:grid-cols-[1fr_1.35fr]">
        <div className="login-landscape flex flex-col justify-between gap-6 p-6 text-white sm:p-8">
          <Link href="/" className="inline-flex min-h-11 w-fit items-center gap-2 rounded-md font-semibold text-white" aria-label="Back to PodFlow">
            <PodFlowMark className="size-7" /> PodFlow
          </Link>
          <p className="hidden max-w-xs text-balance text-3xl font-semibold md:block">Keep the evidence behind your research.</p>
        </div>
        <div className="px-6 py-8 sm:px-10 sm:py-12">
          <Suspense fallback={<p role="status" className="text-sm text-muted">Opening PodFlow…</p>}>
            <LoginFormRoute />
          </Suspense>
        </div>
      </div>
    </main>
  );
}

function LoginFormRoute() {
  const mode = useSearchParams().get("mode");
  const initialMode = mode === "signup" || mode === "reset" ? mode : "signin";
  return <LoginForm key={initialMode} initialMode={initialMode} />;
}

function LoginForm({ initialMode }: { initialMode: LoginMode }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<LoginMode>(initialMode);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [recovery, setRecovery] = useState<"checking" | "ready" | "unavailable">("checking");

  useEffect(() => {
    try {
      const { data: { subscription } } = getSupabase().auth.onAuthStateChange((event, session) => {
        if (mode === "reset") {
          if (event === "PASSWORD_RECOVERY" && session) setRecovery("ready");
          if (event === "INITIAL_SESSION") setRecovery((current) => current === "checking" ? "unavailable" : current);
          if (event === "SIGNED_OUT") setRecovery("unavailable");
        } else if (session) {
          clearDevSession();
          router.replace("/dashboard");
        }
      });
      return () => subscription.unsubscribe();
    } catch {
      if (mode === "reset") {
        const frame = requestAnimationFrame(() => setRecovery("unavailable"));
        return () => cancelAnimationFrame(frame);
      }
    }
  }, [mode, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    setPending(true);
    try {
      if (mode === "preview") {
        const response = await fetch("/api/dev-login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Unable to sign in.");
        writeDevSession({ isDev: true, label: "Developer Preview", displayName: result.displayName, displayEmail: result.displayEmail });
        router.replace("/dashboard");
        return;
      }
      const supabase = getSupabase();
      if (mode === "forgot") {
        const { error: authError } = await supabase.auth.resetPasswordForEmail(email.trim(), { redirectTo: `${window.location.origin}/login?mode=reset` });
        if (authError && authError.code !== "user_not_found") throw authError;
        setMessage("If an account exists for this email, check your inbox for a password reset link.");
        return;
      }
      if (mode === "reset") {
        if (recovery !== "ready") return;
        const { error: authError } = await supabase.auth.updateUser({ password });
        if (authError) throw authError;
        clearDevSession();
        router.replace("/dashboard");
        return;
      }
      if (mode === "signup") {
        const { data, error: authError } = await supabase.auth.signUp({ email: email.trim(), password, options: { emailRedirectTo: `${window.location.origin}/login` } });
        if (authError) throw authError;
        if (!data.session) {
          setMessage("If your account can be created, check your email for a confirmation link, then sign in.");
          return;
        }
      } else {
        const { error: authError } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
        if (authError) throw authError;
      }
      clearDevSession();
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "PodFlow could not complete this request. Try again.");
    } finally {
      setPending(false);
    }
  }

  function selectMode(next: LoginMode) {
    setMode(next);
    setPassword("");
    setError("");
    setMessage("");
  }
  const copy = formCopy[mode];
  return (
    <>
      <h1 className="heading-4 text-ink">{copy.title}</h1>
      <p className="mt-3 text-body">{copy.description}</p>
      {mode === "reset" && recovery !== "ready" ? (
        <p className="mt-6 text-sm text-muted" role="status">
          {recovery === "checking" ? "Checking your reset link…" : "This reset link is unavailable. Request a new one to continue."}
        </p>
      ) : (
        <form method="post" onSubmit={submit} className="mt-6 flex flex-col gap-4">
          {mode !== "reset" && <label className="flex flex-col gap-2 text-sm font-medium">Email<input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} className="rounded-lg border border-line bg-paper px-4 py-3 text-base text-ink" /></label>}
          {mode !== "forgot" && <label className="flex flex-col gap-2 text-sm font-medium">{mode === "reset" ? "New password" : "Password"}<input type="password" required autoComplete={mode === "signup" || mode === "reset" ? "new-password" : "current-password"} value={password} onChange={(event) => setPassword(event.target.value)} className="rounded-lg border border-line bg-paper px-4 py-3 text-base text-ink" /></label>}
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {message && <p role="status" className="rounded-lg bg-tint p-3 text-sm text-body">{message}</p>}
          <button type="submit" disabled={pending} className="btn btn-primary rounded-full disabled:opacity-60">{pending ? "Please wait…" : copy.action}</button>
        </form>
      )}
      <div className="mt-6 flex flex-col items-start gap-3 text-sm">
        {mode === "signin" && <button type="button" disabled={pending} className="link-quiet" onClick={() => selectMode("signup")}>Create an account</button>}
        {(mode === "signin" || mode === "reset") && <button type="button" disabled={pending} className="link-quiet" onClick={() => selectMode("forgot")}>{mode === "reset" ? "Request a new reset link" : "Forgot your password?"}</button>}
        {mode !== "signin" && <button type="button" disabled={pending} className="link-quiet" onClick={() => selectMode("signin")}>Sign in to your account</button>}
        {process.env.NODE_ENV === "development" && mode === "signin" && <button type="button" disabled={pending} className="link-quiet" onClick={() => selectMode("preview")}>Developer preview sign in</button>}
      </div>
    </>
  );
}
