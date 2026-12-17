import { expect, test } from "@playwright/test";

test("requests a recovery link and accepts a password only after a recovery session", async ({ page }) => {
  const user = { id: "fixture-user", aud: "authenticated", role: "authenticated", email: "fixture@example.com", app_metadata: {}, user_metadata: {} };
  const claims = Buffer.from(JSON.stringify({ sub: user.id, exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const token = `eyJhbGciOiJIUzI1NiJ9.${claims}.test`;
  await page.route("**/auth/v1/recover?**", (route) => route.fulfill({ json: {} }));
  await page.route("**/auth/v1/user", (route) => route.fulfill({ json: { user } }));
  await page.route("**/api/v1/**", (route) => route.fulfill({ headers: { "access-control-allow-origin": "*" }, json: [] }));

  await page.goto("/login?mode=reset");
  await expect(page.getByText(/reset link is unavailable/)).toBeVisible();
  await expect(page.getByLabel("New password")).toBeHidden();
  await page.getByRole("button", { name: "Request a new reset link" }).click();
  await page.getByLabel("Email").fill(user.email);
  const recoveryRequest = page.waitForRequest((request) => new URL(request.url()).pathname.endsWith("/auth/v1/recover"));
  await page.getByRole("button", { name: "Send reset link" }).click();
  const redirect = new URL((await recoveryRequest).url()).searchParams.get("redirect_to");
  expect(redirect).toBe(new URL("/login?mode=reset", page.url()).href);
  await expect(page.getByRole("status")).toContainText("If an account exists");

  const recoveryHash = new URLSearchParams({
    access_token: token, refresh_token: "fixture", expires_in: "3600", token_type: "bearer", type: "recovery",
  });
  await page.goto("/");
  await page.goto(`/login?mode=reset#${recoveryHash}`);
  await page.getByLabel("New password").fill("fixture-new-password");
  const updateRequest = page.waitForRequest((request) => new URL(request.url()).pathname.endsWith("/auth/v1/user") && request.method() === "PUT");
  await page.getByRole("button", { name: "Update password" }).click();
  expect((await updateRequest).postDataJSON()).toMatchObject({ password: "fixture-new-password" });
  await expect(page).toHaveURL(/\/dashboard$/);
});
