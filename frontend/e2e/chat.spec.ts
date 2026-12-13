import { expect, test } from "@playwright/test";

test("pins multiple artifacts per turn, preserves old citations, swaps scope, retries, and clears", async ({ page }) => {
  const ownerId = "00000000-0000-4000-8000-000000000001";
  const user = { id: ownerId, aud: "authenticated", role: "authenticated", email: "test@example.com", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" };
  const payload = Buffer.from(JSON.stringify({ sub: ownerId, role: "authenticated", exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const token = `eyJhbGciOiJIUzI1NiJ9.${payload}.test`;
  const definitions = [
    { id: "artifact-a", title: "Artifact A", versions: ["version-a1", "version-a2"] },
    { id: "artifact-b", title: "Artifact B", versions: ["version-b1"] },
    { id: "artifact-c", title: "Artifact C", versions: ["version-c1"] },
  ];
  const versions = new Map<string, { id: string; artifact_id: string; version_number: number; originating_run_id: null; created_at: string; content: { title: string } }>();
  for (const artifact of definitions) {
    artifact.versions.forEach((id, index) => versions.set(id, {
      id, artifact_id: artifact.id, version_number: index + 1, originating_run_id: null,
      created_at: "2026-01-01T00:00:00Z", content: { title: artifact.title },
    }));
  }
  const conversationId = "conversation-1";
  let attached: string[] = [];
  let messages: Array<Record<string, unknown>> = [];
  let questionNumber = 0;
  let failOnce = true;
  const responseForScope = (scope: string[], id: string, retrievalMode: "hybrid" | "keyword_fallback" = "hybrid") => ({
    id, role: "assistant", content: `Evidence from the attached memory clips. ${scope.map((_, index) => `[${index + 1}]`).join("")}`,
    created_at: "2026-01-01T00:00:00Z", status: null, failure_code: null, attempt: 0,
    retrieval_mode: retrievalMode,
    artifact_version_ids: scope,
    citations: scope.map((versionId, index) => ({
      citation_order: index + 1,
      artifact_version_id: versionId,
      artifact_title: versions.get(versionId)?.content.title ?? "Artifact",
      source_version_id: `source-${versionId}`,
      source_title: `Source for ${versionId}`,
      excerpt: `Saved excerpt for ${versionId}`,
      locator: { items: [{ kind: "page", page: index + 1 }] },
      evidence_id: `${versionId}:0`,
    })),
  });
  const conversation = () => ({
    id: conversationId, title: "Artifact chat", artifact_version_ids: [...attached], messages: [...messages],
  });

  await page.route("**/auth/v1/token**", (route) => route.fulfill({ json: {
    access_token: token, refresh_token: "test-refresh", token_type: "bearer", expires_in: 3600, user,
  } }));
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathname = url.pathname;
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST, PUT, OPTIONS",
      "access-control-allow-headers": "authorization, content-type",
    };
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (pathname === "/api/v1/artifacts" && request.method() === "GET") {
      await route.fulfill({ headers, json: definitions.map((artifact) => {
        const latestId = artifact.versions.at(-1)!;
        return { id: artifact.id, title: artifact.title, lifecycle_status: "active", latest_version: versions.get(latestId) };
      }) });
    } else if (/^\/api\/v1\/artifacts\/[^/]+\/versions$/.test(pathname) && request.method() === "GET") {
      const artifact = definitions.find((item) => pathname.includes(item.id));
      await route.fulfill({ headers, json: artifact?.versions.map((id) => versions.get(id)) ?? [] });
    } else if (pathname === "/api/v1/conversations" && request.method() === "GET") {
      await route.fulfill({ headers, json: [{ ...conversation(), messages: [] }] });
    } else if (pathname === `/api/v1/conversations/${conversationId}/attachments` && request.method() === "PUT") {
      attached = request.postDataJSON().artifact_version_ids;
      await route.fulfill({ headers, json: conversation() });
    } else if (pathname === `/api/v1/conversations/${conversationId}` && request.method() === "GET") {
      await route.fulfill({ headers, json: conversation() });
    } else if (pathname === `/api/v1/conversations/${conversationId}/messages` && request.method() === "POST") {
      const body = request.postDataJSON() as { content: string; request_id: string };
      questionNumber += 1;
      const question = {
        id: `question-${questionNumber}`, role: "user", content: body.content,
        created_at: "2026-01-01T00:00:00Z", status: failOnce && questionNumber === 3 ? "failed" : "answered",
        failure_code: failOnce && questionNumber === 3 ? "provider_rate_limited" : null,
        retrieval_mode: null,
        attempt: 1, artifact_version_ids: [...attached], citations: [],
      };
      const answer = question.status === "answered"
        ? responseForScope([...attached], `answer-${questionNumber}`, questionNumber === 2 ? "keyword_fallback" : "hybrid")
        : null;
      messages = [...messages, question, ...(answer ? [answer] : [])];
      await route.fulfill({ headers, json: { question, answer } });
    } else if (pathname.endsWith("/messages/question-3/retry") && request.method() === "POST") {
      failOnce = false;
      const question = messages.find((item) => item.id === "question-3")!;
      question.status = "answered";
      question.failure_code = null;
      question.retrieval_mode = null;
      question.attempt = 2;
      const answer = responseForScope([...attached], "answer-3", "keyword_fallback");
      messages = messages.flatMap((item) => item.id === "question-3" ? [question, answer] : [item]);
      await route.fulfill({ headers, json: { question, answer } });
    } else {
      await route.fulfill({ status: 404, headers, json: { detail: "not_found" } });
    }
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("test@example.com");
  await page.getByLabel("Password").fill("test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await page.goto("/dashboard/chat");
  await expect(page.getByRole("heading", { name: "Artifact chat" })).toBeVisible();

  await page.getByLabel("Version for Artifact A").selectOption("version-a1");
  await page.getByLabel("Version for Artifact B").selectOption("version-b1");
  await page.getByRole("button", { name: "Save attachments" }).click();
  await expect(page.getByText(/Attached artifact versions updated/)).toBeVisible();
  await page.getByLabel("Ask about attached artifacts").fill("Compare the core ideas in A and B");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Evidence from the attached memory clips.")).toBeVisible();
  await page.getByRole("button", { name: "Open citation 1" }).click();
  await expect(page.getByText("Saved excerpt for version-a1")).toBeVisible();
  await page.getByRole("button", { name: "Open citation 2" }).click();
  await expect(page.getByText("Saved excerpt for version-b1")).toBeVisible();

  await page.reload();
  await expect(page.getByText("Scope: Artifact A · v1, Artifact B · v1").first()).toBeVisible();
  await page.getByLabel("Version for Artifact A").selectOption("");
  await page.getByLabel("Version for Artifact B").selectOption("");
  await page.getByLabel("Version for Artifact C").selectOption("version-c1");
  await page.getByRole("button", { name: "Save attachments" }).click();
  await page.getByLabel("Ask about attached artifacts").fill("What does C say?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Scope: Artifact C · v1").first()).toBeVisible();
  await expect(page.getByText(/Keyword-only retrieval was used because semantic embeddings were unavailable/)).toBeVisible();
  await expect(page.getByText("Scope: Artifact A · v1, Artifact B · v1").first()).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Keyword-only retrieval was used because semantic embeddings were unavailable/)).toBeVisible();
  await page.getByLabel("Ask about attached artifacts").fill("Retry this request");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/Answer failed \(provider_rate_limited\)/)).toBeVisible();
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
  await expect(page.getByText("Evidence from the attached memory clips.").last()).toBeVisible();

  await page.getByRole("button", { name: "Clear all" }).click();
  await page.getByRole("button", { name: "Save attachments" }).click();
  await expect(page.getByText("No artifacts are attached.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
});
