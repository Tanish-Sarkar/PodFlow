import { expect, test } from "@playwright/test";

test("moves focus to a shared reference and back without changing the share link", async ({ page }) => {
  await page.route("**/api/v1/shares/fixture-share", (route) => route.fulfill({
    headers: { "access-control-allow-origin": "*" },
    json: {
      snapshot: {
        document_schema_version: "1.0",
        title: "Decisions across team handoffs",
        summary: "Illustrative research for this test.",
        evidence_assessment: "Moderate",
        blocks: [{ kind: "finding", heading: null, text: "A written rationale helps.", citation_numbers: [1] }],
        citations: [{
          number: 1,
          source_title: "Interview transcript",
          source_url: null,
          resource_version_id: "fixture-version",
          excerpt: "The reasons were still there in the notes.",
          locators: [{ kind: "page", page: 4 }],
        }],
      },
    },
  }));

  await page.goto("/shared#fixture-share");
  const claim = page.getByRole("button", { name: "Go to reference 1" });
  await claim.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#reference-1")).toBeFocused();
  await expect(page.locator("#reference-1")).toContainText("Page 4");
  await page.getByRole("button", { name: "Back to the claim" }).click();
  await expect(claim).toBeFocused();
  await expect(page).toHaveURL(/#fixture-share$/);
});
