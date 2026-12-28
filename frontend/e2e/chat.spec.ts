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
  let conversationTitle = "Artifact chat";
  let conversationDeleted = false;
  let attached: string[] = [];
  let messages: Array<Record<string, unknown>> = [];
  let questionNumber = 0;
  let failOnce = true;
  let releaseFirstAnswer: () => void = () => {};
  const firstAnswerGate = new Promise<void>((resolve) => { releaseFirstAnswer = resolve; });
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
    id: conversationId, title: conversationTitle, artifact_version_ids: [...attached], messages: [...messages],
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
      "access-control-allow-methods": "GET, POST, PUT, DELETE, OPTIONS",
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
      await route.fulfill({ headers, json: conversationDeleted ? [] : [{ ...conversation(), messages: [] }] });
    } else if (pathname === `/api/v1/conversations/${conversationId}` && request.method() === "DELETE") {
      conversationDeleted = true;
      await route.fulfill({ status: 204, headers });
    } else if (pathname === `/api/v1/conversations/${conversationId}/attachments` && request.method() === "PUT") {
      attached = request.postDataJSON().artifact_version_ids;
      await route.fulfill({ headers, json: conversation() });
    } else if (pathname === `/api/v1/conversations/${conversationId}/title` && request.method() === "PUT") {
      conversationTitle = request.postDataJSON().title;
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
      if (questionNumber === 1) await firstAnswerGate;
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
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  const newChatDialog = page.getByRole("dialog", { name: "Name this chat" });
  await expect(newChatDialog.getByLabel("Chat name")).toHaveValue("New chat");
  await newChatDialog.getByRole("button", { name: "Cancel" }).click();
  await expect(newChatDialog).toBeHidden();
  const renameButton = page.getByRole("button", { name: "Rename chat" });
  await renameButton.click();
  const renameDialog = page.getByRole("dialog", { name: "Rename chat" });
  await expect(renameDialog.getByLabel("Chat name")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(renameDialog).toBeHidden();
  await expect(renameButton).toBeFocused();
  await renameButton.click();
  await renameDialog.getByLabel("Chat name").fill("RL research");
  await renameDialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(renameDialog).toBeHidden();
  await expect(page.getByLabel("Conversation", { exact: true }).locator("option:checked")).toHaveText("RL research");

  await page.getByLabel("Version for Artifact A").selectOption("version-a1");
  await page.getByLabel("Version for Artifact B").selectOption("version-b1");
  await page.getByRole("button", { name: "Save attachments" }).click();
  await expect(page.getByText(/Attached artifact versions updated/)).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  const scopeToggle = page.getByRole("button", { name: "Using 2 artifacts" });
  await expect(page.getByRole("textbox", { name: "Ask about attached artifacts" })).toBeInViewport();
  await scopeToggle.click();
  await expect(page.getByLabel("Version for Artifact A")).toHaveValue("version-a1");
  await scopeToggle.click();
  await expect(page.getByLabel("Version for Artifact A")).toBeHidden();
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByLabel("Ask about attached artifacts").fill("Compare the core ideas in A and B");
  await page.getByRole("button", { name: "Send" }).click();
  try {
    await expect(page.getByText("Compare the core ideas in A and B", { exact: true })).toBeVisible();
    await expect(page.getByRole("status", { name: "PodFlow is thinking" })).toBeVisible();
    await expect(page.getByText("Evidence from the attached memory clips.")).toHaveCount(0);
  } finally {
    releaseFirstAnswer();
  }
  await expect(page.getByText("Evidence from the attached memory clips.")).toBeVisible();
  await expect(page.getByRole("status", { name: "PodFlow is thinking" })).toHaveCount(0);
  await expect(page.getByText("Compare the core ideas in A and B", { exact: true })).toHaveCount(1);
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
  await page.getByRole("button", { name: "Delete chat" }).click();
  const deleteDialog = page.getByRole("dialog", { name: "Delete chat?" });
  await deleteDialog.getByRole("button", { name: "Cancel" }).click();
  expect(conversationDeleted).toBe(false);
  await page.getByRole("button", { name: "Delete chat" }).click();
  await deleteDialog.getByRole("button", { name: "Delete chat" }).click();
  await expect(page.getByText("Chat deleted.")).toBeVisible();
  expect(conversationDeleted).toBe(true);
});

test("late turns, retries, loads, and attachment saves stay with their conversation", async ({ page }) => {
  const user = { id: "test-user", email: "test@example.com", aud: "authenticated", role: "authenticated" };
  const version = (id: string, artifactId: string, title: string) => ({
    id, artifact_id: artifactId, version_number: 1, originating_run_id: null,
    created_at: "2026-01-01T00:00:00Z", content: { title },
  });
  const aVersion = version("version-a", "artifact-a", "Artifact A");
  const bVersion = version("version-b", "artifact-b", "Artifact B");
  const conversations = {
    a: { id: "conversation-a", title: "Conversation A", artifact_version_ids: [aVersion.id], messages: [] as Record<string, unknown>[] },
    b: { id: "conversation-b", title: "Conversation B", artifact_version_ids: [bVersion.id], messages: [] as Record<string, unknown>[] },
  };
  let holdNextBLoad = false;
  const pending = new Map<string, () => void>();
  const hold = (key: string) => new Promise<void>((resolve) => pending.set(key, resolve));
  const release = (key: string) => {
    const resolve = pending.get(key);
    expect(resolve, `request ${key} was intercepted`).toBeDefined();
    pending.delete(key);
    resolve!();
  };
  const message = (id: string, role: "user" | "assistant", content: string, status: string | null = null) => ({
    id, role, content, created_at: "2026-01-01T00:00:00Z", status, failure_code: status === "failed" ? "provider_rate_limited" : null,
    attempt: 1, retrieval_mode: null, artifact_version_ids: [aVersion.id], citations: role === "assistant" ? [{
      citation_order: 1, artifact_version_id: aVersion.id, artifact_title: "Artifact A",
      source_version_id: "source-a", source_title: "Source A", excerpt: "A saved excerpt",
      locator: { items: [{ kind: "page", page: 2 }] }, evidence_id: "evidence-a",
    }] : [],
  });
  conversations.b.messages.push({ ...message("question-b", "user", "B's saved question"), artifact_version_ids: [bVersion.id] });
  const question = message("question-a", "user", "Question for A", "answered");
  const answer = message("answer-a", "assistant", "Answer for A [1]");
  const failed = message("question-failed", "user", "Retry A", "failed");
  const retryAnswer = message("answer-retry", "assistant", "Retried answer for A [1]");
  const headers = {
    "access-control-allow-origin": "*", "access-control-allow-methods": "GET, POST, PUT, OPTIONS",
    "access-control-allow-headers": "authorization, content-type",
  };
  await page.route("**/auth/v1/token**", (route) => route.fulfill({ json: {
    access_token: "test-token", refresh_token: "test-refresh", token_type: "bearer", expires_in: 3600, user,
  } }));
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (path === "/api/v1/artifacts") return route.fulfill({ headers, json: [
      { id: "artifact-a", title: "Artifact A", lifecycle_status: "active", latest_version: aVersion },
      { id: "artifact-b", title: "Artifact B", lifecycle_status: "active", latest_version: bVersion },
    ] });
    if (path.endsWith("/artifact-a/versions")) return route.fulfill({ headers, json: [aVersion] });
    if (path.endsWith("/artifact-b/versions")) return route.fulfill({ headers, json: [bVersion] });
    if (path === "/api/v1/conversations" && method === "GET") return route.fulfill({ headers, json: [conversations.a, conversations.b] });
    if (path === "/api/v1/conversations/conversation-a" && method === "GET") {
      return route.fulfill({ headers, json: { ...conversations.a, messages: [...conversations.a.messages] } });
    }
    if (path === "/api/v1/conversations/conversation-b" && method === "GET") {
      const snapshot = { ...conversations.b, messages: [...conversations.b.messages] };
      if (holdNextBLoad) {
        holdNextBLoad = false;
        await hold("load-b");
      }
      return route.fulfill({ headers, json: snapshot });
    }
    if (path === "/api/v1/conversations/conversation-a/attachments" && method === "PUT") {
      await hold("save-a");
      conversations.a.artifact_version_ids = request.postDataJSON().artifact_version_ids;
      return route.fulfill({ headers, json: conversations.a });
    }
    if (path === "/api/v1/conversations/conversation-a/messages" && method === "POST") {
      const content = request.postDataJSON().content;
      if (content === "Question for A") {
        await hold("send-a");
        conversations.a.messages.push(question, answer);
        return route.fulfill({ headers, json: { question, answer } });
      }
      if (content === "Retry A") {
        conversations.a.messages.push(failed);
        return route.fulfill({ headers, json: { question: failed, answer: null } });
      }
      await hold("error-a");
      return route.fulfill({ status: 500, headers, json: { detail: "A only error" } });
    }
    if (path === "/api/v1/conversations/conversation-a/messages/question-failed/retry" && method === "POST") {
      await hold("retry-a");
      conversations.a.messages = conversations.a.messages.filter((item) => item.id !== failed.id);
      conversations.a.messages.push({ ...failed, status: "answered", failure_code: null }, retryAnswer);
      return route.fulfill({ headers, json: { question: { ...failed, status: "answered", failure_code: null }, answer: retryAnswer } });
    }
    return route.fulfill({ status: 404, headers, json: { detail: "not_found" } });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("test@example.com");
  await page.getByLabel("Password").fill("test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.goto("/dashboard/chat");
  const selector = page.getByLabel("Conversation", { exact: true });
  await expect(selector).toHaveValue(conversations.a.id);
  await page.getByLabel("Ask about attached artifacts").fill("Question for A");
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => pending.has("send-a")).toBe(true);
  await selector.selectOption(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  await expect(page.getByText("B's saved question")).toBeVisible();
  const sent = page.waitForResponse((response) => response.url().endsWith("/conversation-a/messages") && response.request().method() === "POST");
  release("send-a");
  await sent;
  await expect(page.getByText("Answer for A")).toHaveCount(0);
  await expect(page.getByText("Question for A")).toHaveCount(0);
  await expect(page.getByText("B's saved question")).toBeVisible();
  await expect(selector).toHaveValue(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  await selector.selectOption(conversations.a.id);
  await expect(page.getByText("Answer for A", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open citation 1" }).click();
  await expect(page.getByRole("region", { name: "Citation 1 details" })).toContainText("A saved excerpt");

  await page.getByLabel("Ask about attached artifacts").fill("Retry A");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/Answer failed/)).toBeVisible();
  await page.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => pending.has("retry-a")).toBe(true);
  await selector.selectOption(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  const retried = page.waitForResponse((response) => response.url().endsWith("/question-failed/retry"));
  release("retry-a");
  await retried;
  await expect(page.getByText("Retried answer for A")).toHaveCount(0);
  await expect(selector).toHaveValue(conversations.b.id);
  await selector.selectOption(conversations.a.id);
  await expect(page.getByText("Retried answer for A")).toBeVisible();

  await page.getByLabel("Ask about attached artifacts").fill("Fail A");
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => pending.has("error-a")).toBe(true);
  await selector.selectOption(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  const errored = page.waitForResponse((response) => response.url().endsWith("/conversation-a/messages") && response.status() === 500);
  release("error-a");
  await errored;
  await expect(page.locator("section[aria-labelledby='chat-title'] [role='alert']")).toHaveCount(0);
  await expect(selector).toHaveValue(conversations.b.id);

  await selector.selectOption(conversations.a.id);
  await page.getByLabel("Version for Artifact A").selectOption("");
  await page.getByRole("button", { name: "Save attachments" }).click();
  await expect.poll(() => pending.has("save-a")).toBe(true);
  await selector.selectOption(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  const saved = page.waitForResponse((response) => response.url().endsWith("/conversation-a/attachments"));
  release("save-a");
  await saved;
  await expect(selector).toHaveValue(conversations.b.id);
  await expect(page.getByLabel("Version for Artifact B")).toHaveValue(bVersion.id);
  await selector.selectOption(conversations.a.id);
  await expect(page.getByLabel("Version for Artifact A")).toHaveValue("");
  holdNextBLoad = true;
  await selector.selectOption(conversations.b.id);
  await expect.poll(() => pending.has("load-b")).toBe(true);
  await selector.selectOption(conversations.a.id);
  await expect(page.getByText("Answer for A", { exact: true })).toBeVisible();
  const loaded = page.waitForResponse((response) => response.url().endsWith("/conversation-b") && response.request().method() === "GET");
  release("load-b");
  await loaded;
  await expect(selector).toHaveValue(conversations.a.id);
  await expect(page.getByLabel("Version for Artifact A")).toHaveValue("");
  await expect(page.getByText("Answer for A", { exact: true })).toBeVisible();
});
