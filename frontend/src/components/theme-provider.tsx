"use client";

import { createContext, useContext, useLayoutEffect, useMemo, useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";

type ThemeContextValue = { preference: ThemePreference; setPreference: (value: ThemePreference) => void };
const ThemeContext = createContext<ThemeContextValue | null>(null);
const STORAGE_KEY = "podflow-theme";
const THEME_CHANGE = "podflow-theme-change";
let inMemoryPreference: ThemePreference = "system";

function readPreference(): ThemePreference {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch {
    return inMemoryPreference;
  }
}

function setPreference(value: ThemePreference) {
  inMemoryPreference = value;
  try { localStorage.setItem(STORAGE_KEY, value); } catch { /* Theme still changes for this visit. */ }
  window.dispatchEvent(new Event(THEME_CHANGE));
}

function subscribe(onChange: () => void) {
  window.addEventListener(THEME_CHANGE, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(THEME_CHANGE, onChange);
    window.removeEventListener("storage", onChange);
  };
}

function readServerPreference(): ThemePreference | null {
  return null;
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const preference = useSyncExternalStore(subscribe, readPreference, readServerPreference);

  useLayoutEffect(() => {
    if (preference === null) return;
    const root = document.documentElement;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = preference === "dark" || (preference === "system" && media.matches);
      root.classList.toggle("dark", dark);
      root.dataset.theme = dark ? "dark" : "light";
      root.style.colorScheme = dark ? "dark" : "light";
    };
    apply();
    if (preference === "system") media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [preference]);

  const value = useMemo(() => ({ preference: preference ?? "system", setPreference }), [preference]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useThemePreference() {
  const context = useContext(ThemeContext);
  if (!context) throw new Error("useThemePreference must be used inside ThemeProvider");
  return context;
}

export function ThemePreferenceControl({ compact = false }: { compact?: boolean }) {
  const { preference, setPreference } = useThemePreference();
  return <label className={compact ? "flex items-center gap-2 text-sm text-body" : "mb-2 flex items-center justify-between gap-2 px-2 py-1 text-xs text-muted"}>
    <span>Appearance</span>
    <select aria-label="Color theme" value={preference} onChange={(event) => setPreference(event.target.value as ThemePreference)} className="rounded-md border border-line bg-surface px-2 py-1.5 text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">
      <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
    </select>
  </label>;
}
