"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { getSupabase } from "@/lib/supabase";
import { clearDevSession, writeDevSession } from "@/lib/dev-session";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"signin" | "signup" | "preview">("signin");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    try {
      const { data: { subscription } } = getSupabase().auth.onAuthStateChange((_event, session) => {
        if (session) { clearDevSession(); router.replace("/dashboard"); }
      });
      return () => subscription.unsubscribe();
    } catch { /* Configuration errors are displayed when the form is submitted. */ }
  }, [router]);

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
      setError(err instanceof Error ? err.message : "Unable to sign in. Please try again.");
    } finally {
      setPending(false);
    }
  }

  function selectMode(next: typeof mode) { setMode(next); setError(""); setMessage(""); }
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <Link href="/" className="link-quiet mb-8 text-sm">← Back to PodFlow</Link>
      <h1 className="text-3xl font-semibold text-ink">{mode === "signup" ? "Create account" : mode === "preview" ? "Developer sign in" : "Sign in"}</h1>
      <p className="mt-3 text-body">{mode === "preview" ? "Sign in to open the development preview." : "Use your email and password to access PodFlow."}</p>
      <form onSubmit={submit} className="mt-8 flex flex-col gap-5">
        <label className="flex flex-col gap-2 text-sm font-medium">Email<input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} className="rounded-lg border border-line bg-surface px-4 py-3 text-ink" /></label>
        <label className="flex flex-col gap-2 text-sm font-medium">Password<input type="password" required autoComplete={mode === "signup" ? "new-password" : "current-password"} value={password} onChange={(event) => setPassword(event.target.value)} className="rounded-lg border border-line bg-surface px-4 py-3 text-ink" /></label>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {message && <p role="status" className="text-sm text-body">{message}</p>}
        <button type="submit" disabled={pending} className="btn btn-primary">{pending ? "Please wait…" : mode === "signup" ? "Create account" : "Sign in"}</button>
      </form>
      <div className="mt-6 flex flex-col items-start gap-3 text-sm">
        {mode !== "signup" && <button type="button" className="link-quiet" onClick={() => selectMode("signup")}>Create an account</button>}
        {mode !== "signin" && <button type="button" className="link-quiet" onClick={() => selectMode("signin")}>Sign in to your account</button>}
        {process.env.NODE_ENV === "development" && mode !== "preview" && <button type="button" className="link-quiet" onClick={() => selectMode("preview")}>Developer preview sign in</button>}
      </div>
    </main>
  );
}
