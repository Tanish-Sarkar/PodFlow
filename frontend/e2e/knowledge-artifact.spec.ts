import { expect, test } from "@playwright/test";

test("creates, reopens, and exports a cited artifact from two extracted resources", async ({ page }) => {
  const ownerId = "00000000-0000-4000-8000-000000000001";
  const user = { id: ownerId, aud: "authenticated", role: "authenticated", email: "test@example.com", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" };
  const payload = Buffer.from(JSON.stringify({ sub: ownerId, role: "authenticated", exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const token = `eyJhbGciOiJIUzI1NiJ9.${payload}.test`;
  const artifactId = "30000000-0000-4000-8000-000000000001";
  const artifactVersionId = "40000000-0000-4000-8000-000000000001";
  const sources = [
    { id: "10000000-0000-4000-8000-000000000001", title: "First source", version: "20000000-0000-4000-8000-000000000001" },
    { id: "10000000-0000-4000-8000-000000000002", title: "Second source", version: "20000000-0000-4000-8000-000000000002" },
  ];
  const reference = (index: number) => ({
    passage_id: `passage-${index}`,
    resource_id: sources[index].id,
    resource_version_id: sources[index].version,
    source_title: sources[index].title,
    source_url: `https://example.com/${index}`,
    excerpt: `Evidence excerpt ${index + 1}`,
    locators: [{ kind: "page", page: index + 1 }],
  });
  const content = {
    schema_version: "1.0", title: "A grounded brief", summary: "Brief summary",
    evidence_assessment: "sufficient",
    sections: [{ heading: "Evidence", content: "The sources establish this finding.", references: [reference(0), reference(1)] }],
    key_findings: [{ text: "Finding supported by both sources.", references: [reference(0), reference(1)] }],
    relationships: [], open_questions: [], limitations: [],
    sources: sources.map((source, index) => ({ resource_id: source.id, resource_version_id: source.version, version_number: 1, title: source.title, url: `https://example.com/${index}` })),
  };
  const shareToken = "one-time-share-token";
  const sharedSnapshot = {
    document_schema_version: "1.0",
    artifact_version_id: artifactVersionId,
    title: content.title,
    summary: content.summary,
    evidence_assessment: content.evidence_assessment,
    blocks: [{ kind: "finding", heading: null, text: "Finding supported by both sources.", citation_numbers: [1, 2] }],
    citations: sources.map((source, index) => ({ number: index + 1, ...reference(index) })),
    sources: content.sources,
  };
  let createCalls = 0;
  let deleted = false;
  await page.route("**/auth/v1/token**", (route) => route.fulfill({ json: { access_token: token, refresh_token: "test-refresh", token_type: "bearer", expires_in: 3600, user } }));
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathname = url.pathname;
    const headers = { "access-control-allow-origin": "*", "access-control-expose-headers": "Content-Disposition" };
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: { ...headers, "access-control-allow-methods": "GET, POST, DELETE, OPTIONS", "access-control-allow-headers": "authorization, content-type, idempotency-key" } });
      return;
    }
    if (pathname === "/api/v1/resources" && request.method() === "GET") {
      await route.fulfill({ headers, json: sources.map((source) => ({ id: source.id, owner_id: ownerId, kind: "url", submitted_url: `https://example.com/${source.id}`, title: source.title, metadata: {}, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" })) });
    } else if (pathname.endsWith("/extraction")) {
      await route.fulfill({ headers, json: { status: "succeeded", run_id: "run-extraction", failure_code: null, version_id: sources.find((source) => pathname.includes(source.id))?.version } });
    } else if (pathname === "/api/v1/artifacts" && request.method() === "GET") {
      const artifact = { id: artifactId, title: content.title, lifecycle_status: "active", latest_version: { id: artifactVersionId, artifact_id: artifactId, version_number: 1, originating_run_id: "50000000-0000-4000-8000-000000000001", content, created_at: "2026-01-01T00:00:00Z" } };
      const otherArtifacts = Array.from({ length: 4 }, (_, index) => ({
        ...artifact, id: `other-${index}`, title: `Other brief ${index}`,
        latest_version: { ...artifact.latest_version, id: `other-version-${index}`, artifact_id: `other-${index}`,
          content: { ...content, title: `Other brief ${index}` } },
      }));
      await route.fulfill({ headers, json: createCalls ? [...(!deleted ? [artifact] : []), ...otherArtifacts] : [] });
    } else if (pathname === `/api/v1/artifacts/${artifactId}` && request.method() === "DELETE") {
      deleted = true;
      await route.fulfill({ status: 204, headers });
    } else if (pathname === "/api/v1/knowledge/runs" && request.method() === "POST") {
      createCalls += 1;
      const body = request.postDataJSON() as { resource_ids: string[] };
      expect(body.resource_ids).toHaveLength(2);
      await route.fulfill({ headers, json: { run_id: "50000000-0000-4000-8000-000000000001", status: "succeeded", failure_code: null, artifact_id: artifactId, artifact_version_id: artifactVersionId } });
    } else if (pathname === `/api/v1/artifacts/${artifactId}/versions/${artifactVersionId}` && request.method() === "GET") {
      await route.fulfill({ headers, json: { id: artifactVersionId, artifact_id: artifactId, version_number: 1, originating_run_id: "50000000-0000-4000-8000-000000000001", content, created_at: "2026-01-01T00:00:00Z" } });
    } else if (pathname.endsWith("/document-shares") && request.method() === "GET") {
      await route.fulfill({ headers, json: [] });
    } else if (pathname.endsWith("/document-share") && request.method() === "POST") {
      await route.fulfill({ headers, json: { presentation_id: "60000000-0000-4000-8000-000000000001", share_id: "70000000-0000-4000-8000-000000000001", token: shareToken, expires_at: "2026-12-12T00:00:00Z" } });
    } else if (pathname === `/api/v1/shares/${shareToken}`) {
      await route.fulfill({ headers, json: { snapshot: sharedSnapshot } });
    } else if (pathname.endsWith("/export/markdown")) {
      await route.fulfill({ headers: { ...headers, "content-type": "text/markdown", "content-disposition": "attachment; filename*=UTF-8''a-grounded-brief.md" }, body: "# A grounded brief\n" });
    } else if (pathname.endsWith("/export/docx") || pathname.endsWith("/export/pdf")) {
      await route.fulfill({ headers: { ...headers, "content-type": "application/octet-stream" }, body: "generated document" });
    } else {
      await route.fulfill({ status: 404, headers, json: { detail: "not_found" } });
    }
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("test@example.com");
  await page.getByLabel("Password").fill("test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("First source")).toBeVisible();
  await expect(page.getByText("Second source")).toBeVisible();
  await page.getByLabel("Include First source in Knowledge").check();
  await page.getByLabel("Include Second source in Knowledge").check();
  await page.getByRole("button", { name: "Create research brief" }).click();
  await expect(page.getByRole("heading", { name: "A grounded brief" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Other brief/ })).toHaveCount(0);
  await page.getByRole("link", { name: "View all artifacts" }).click();
  await expect(page).toHaveURL(/\/dashboard\/artifacts$/);
  await expect(page.getByRole("heading", { name: /Other brief/ })).toHaveCount(4);
  await page.getByRole("article").filter({ has: page.getByRole("heading", { name: "A grounded brief" }) })
    .getByRole("button", { name: "Open knowledge artifact" }).click();
  await expect(page.locator(`#artifact-view-${artifactId}`)).toBeVisible();
  await expect(page.getByText("Page 1 · source version 20000000-0000-4000-8000-000000000001", { exact: true })).toHaveCount(2);
  await page.reload();
  await page.getByRole("article").filter({ has: page.getByRole("heading", { name: "A grounded brief" }) })
    .getByRole("button", { name: "Open knowledge artifact" }).click();
  await expect(page.locator(`#artifact-view-${artifactId}`)).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByText("Export", { exact: true }).click();
  await page.getByRole("button", { name: "Export Markdown" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("a-grounded-brief.md");
  expect(createCalls).toBe(1);
  await page.goto("/dashboard");
  await expect(page.getByRole("link", { name: "Open full document" }))
    .toHaveAttribute("href", `/dashboard/artifacts/${artifactId}/versions/${artifactVersionId}`);

  await page.getByRole("link", { name: "Open full document" }).click();
  await expect(page).toHaveURL(/\/dashboard\/artifacts\/.+\/versions\/.+/);
  await expect(page.locator(`#artifact-view-${artifactId}`)).toBeVisible();
  await page.getByText("Export", { exact: true }).click();
  const wordDownloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export Word" }).click();
  expect((await wordDownloadPromise).suggestedFilename()).toBe("knowledge-artifact.docx");
  const pdfDownloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export PDF" }).click();
  expect((await pdfDownloadPromise).suggestedFilename()).toBe("knowledge-artifact.pdf");
  await page.getByRole("button", { name: "Share for 24 hours" }).click();
  const shareUrl = await page.getByLabel("Share link").inputValue();
  expect(shareUrl).toContain(`/shared#${shareToken}`);
  await page.goto(shareUrl);
  await expect(page.getByRole("heading", { name: "A grounded brief" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Source references" })).toBeVisible();
  await page.goto("/dashboard/artifacts");
  const deleteButton = page.getByRole("button", { name: "Delete A grounded brief" });
  await deleteButton.click();
  const deleteDialog = page.getByRole("dialog", { name: "Delete research brief?" });
  await expect(deleteDialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await deleteDialog.getByRole("button", { name: "Cancel" }).click();
  await expect(deleteDialog).toBeHidden();
  await expect(deleteButton).toBeFocused();
  expect(deleted).toBe(false);
  await deleteButton.click();
  await deleteDialog.getByRole("button", { name: "Delete brief" }).click();
  await expect(deleteDialog).toBeHidden();
  await expect(deleteButton).toHaveCount(0);
  expect(deleted).toBe(true);
});
