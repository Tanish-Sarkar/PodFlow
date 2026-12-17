import { expect, test } from "@playwright/test";

test("signed-in dashboard shows extraction, saved text, and retry", async ({ page }) => {
  const user = { id: "00000000-0000-4000-8000-000000000001", aud: "authenticated", role: "authenticated", email: "test@example.com", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" };
  const payload = Buffer.from(JSON.stringify({ sub: user.id, role: "authenticated", exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const token = `eyJhbGciOiJIUzI1NiJ9.${payload}.test`;
  let status = { status: "not_started", run_id: null as string | null, failure_code: null as string | null, version_id: null as string | null };
  let statusCheckFailed = false;
  await page.route("**/auth/v1/token**", async (route) => {
    await route.fulfill({ json: { access_token: token, refresh_token: "test-refresh", token_type: "bearer", expires_in: 3600, user } });
  });
  await page.route("**/api/v1/resources**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-methods": "GET, POST, OPTIONS", "access-control-allow-headers": "authorization, content-type" } });
      return;
    }
    let result: unknown;
    if (url.pathname.endsWith("/extraction")) {
      if (request.method() === "GET" && !statusCheckFailed) {
        statusCheckFailed = true;
        await route.fulfill({ status: 503, json: {}, headers: { "access-control-allow-origin": "*" } });
        return;
      }
      if (request.method() === "POST") {
        status = status.status === "not_started"
          ? { status: "failed", run_id: "run-1", failure_code: "timeout", version_id: null }
          : { status: "queued", run_id: "run-2", failure_code: null, version_id: null };
      } else if (status.status === "queued") {
        status = { status: "succeeded", run_id: "run-2", failure_code: null, version_id: "version-1" };
      }
      result = status;
    } else if (url.pathname.includes("/versions/")) {
      result = { id: "version-1", text: "Saved source text", fetched_at: null, metadata: {} };
    } else {
      result = [{ id: "resource-1", owner_id: user.id, kind: "url", submitted_url: "https://example.com/article", title: "Example article", metadata: {}, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" }];
    }
    await route.fulfill({ json: result, headers: { "access-control-allow-origin": "*" } });
  });
  await page.goto("/login");
  await page.getByLabel("Email").fill("test@example.com");
  await page.getByLabel("Password").fill("test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("Example article")).toBeVisible();
  const sidebar = page.locator("details.workspace-sources-sidebar");
  const toggle = page.locator("#saved-sources-toggle");
  await toggle.click();
  await expect(sidebar).not.toHaveAttribute("open");
  await expect(page.getByText("Example article")).toBeHidden();
  await toggle.press("Enter");
  await expect(page.getByRole("button", { name: "Retry status check" })).toBeVisible();
  await expect(page.getByText("Loading extraction status…")).toBeHidden();
  await page.getByRole("button", { name: "Retry status check" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("textbox", { name: /one per line/i })).toBeInViewport();
  const menu = page.getByRole("button", { name: "Open navigation menu" });
  await menu.click();
  const drawer = page.getByRole("dialog", { name: "Navigation" });
  await expect(drawer.getByRole("button", { name: "Close navigation menu" })).toBeFocused();
  await expect(page.locator("#mobile-menu-open")).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(menu).toBeFocused();
  await menu.click();
  await drawer.getByRole("link", { name: "Sources" }).click();
  await expect(drawer).toBeHidden();
  await expect(page.getByRole("heading", { name: "Add sources" })).toBeFocused();
  await page.getByRole("button", { name: "Extract text" }).click();
  await expect(page.getByText("The source took too long to respond.")).toBeVisible();
  await page.getByRole("button", { name: "Retry extraction" }).click();
  await expect(page.getByText("Queued for extraction…")).toBeVisible();
  await expect(page.getByText("Text extracted.")).toBeVisible();
  await expect(page.locator("header dl").filter({ hasText: "Ready for a brief" }).getByText("1", { exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: "View text" }).click();
  await expect(page.getByText("Saved source text")).toBeVisible();
});
