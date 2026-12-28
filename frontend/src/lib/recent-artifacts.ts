// Recent activity is kept on this browser, separately for each signed-in account.
function storageKey(accessToken: string): string | null {
  try {
    const payload = accessToken.split(".")[1];
    const claims = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as { sub?: unknown };
    return typeof claims.sub === "string" && claims.sub ? `podflow:recent-artifacts:${claims.sub}` : null;
  } catch {
    return null;
  }
}

export function recentArtifactIds(accessToken: string): string[] {
  const key = storageKey(accessToken);
  if (!key) return [];
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? value.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

export function recordArtifactUse(accessToken: string, artifactId: string): void {
  const key = storageKey(accessToken);
  if (!key) return;
  try {
    const ids = [artifactId, ...recentArtifactIds(accessToken).filter((id) => id !== artifactId)].slice(0, 100);
    localStorage.setItem(key, JSON.stringify(ids));
    window.dispatchEvent(new Event("podflow:recent-artifacts"));
  } catch {
    // Browsing remains available when storage is disabled.
  }
}
