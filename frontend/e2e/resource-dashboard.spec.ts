import { expect, test } from "@playwright/test";

test("developer preview does not call private resource APIs", async ({ page }) => {
  const privateRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/resources")) privateRequests.push(request.url());
  });

  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Add resources" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign-in required" })).toBeDisabled();
  await expect(page.getByText(/Developer preview is not authenticated/).first()).toBeVisible();
  await expect(page.getByText(/Sign in with a real account to load your saved resources/)).toBeVisible();

  await page.getByLabel("Resource URLs, one per line").fill("https://example.com");
  await page.getByRole("button", { name: "From device" }).click();
  await expect(page.getByRole("button", { name: /Add your files here/ })).toBeDisabled();
  await expect(page.getByText("Sign in with a real account to upload files.")).toBeVisible();
  await page.getByRole("button", { name: "Links", exact: true }).click();
  await expect(page.getByLabel("Resource URLs, one per line")).toHaveValue("https://example.com");
  expect(privateRequests).toEqual([]);
});
