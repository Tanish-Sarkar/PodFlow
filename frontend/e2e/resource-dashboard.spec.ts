import { expect, test } from "@playwright/test";

test("a signed-out dashboard visit redirects to sign-in before calling resource APIs", async ({ page }) => {
  const privateRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/resources")) privateRequests.push(request.url());
  });

  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Add resources" })).toHaveCount(0);
  expect(privateRequests).toEqual([]);
});
