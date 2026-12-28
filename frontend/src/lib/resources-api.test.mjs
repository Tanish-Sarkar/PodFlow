import { describe, expect, it } from "bun:test";
import {
  listResources,
  deleteResource,
  registerResources,
  ResourceApiError,
  splitResourceLines,
  describeResourceOutcome,
  duplicateNotice,
  resourceDisplayTitle,
  resourceFaviconUrl,
  refreshResourceTitle,
  getExtraction,
  startExtraction,
  getExtractedVersion,
  createKnowledgeRun,
  getKnowledgeRun,
  listArtifacts,
  listArtifactVersions,
  createChatConversation,
  getChatConversation,
  replaceChatAttachments,
  submitChatQuestion,
  retryChatQuestion,
  exportArtifactMarkdown,
} from "./resources-api";

const resource = {
  id: "resource-1",
  owner_id: "user-1",
  kind: "url",
  submitted_url: "https://example.com/",
  title: null,
  created_at: "2026-12-07T12:00:00Z",
  updated_at: "2026-12-07T12:00:00Z",
};

function jsonResponse(value, status = 200) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("resource API client", () => {
  it("submits an idempotent knowledge run and can reopen its status", async () => {
    const calls = [];
    const fetcher = async (url, init) => {
      calls.push({ url: String(url), init });
      return jsonResponse({
        run_id: "run-1", status: "running", failure_code: null,
        artifact_id: null, artifact_version_id: null,
      }, 202);
    };
    const started = await createKnowledgeRun("token", ["resource-a", "resource-b"], "key-1", fetcher);
    const current = await getKnowledgeRun("token", started.run_id, fetcher);

    expect(calls[0].url).toEndWith("/knowledge/runs");
    expect(calls[0].init.headers).toMatchObject({
      Authorization: "Bearer token",
      "Content-Type": "application/json",
      "Idempotency-Key": "key-1",
    });
    expect(JSON.parse(calls[0].init.body)).toEqual({ resource_ids: ["resource-a", "resource-b"] });
    expect(calls[1].url).toEndWith("/knowledge/runs/run-1");
    expect(current.status).toBe("running");
  });

  it("loads saved artifacts without caching them", async () => {
    let requestInit;
    const artifacts = await listArtifacts("token", async (_url, init) => {
      requestInit = init;
      return jsonResponse([]);
    });
    expect(artifacts).toEqual([]);
    expect(requestInit.cache).toBe("no-store");
    expect(requestInit.headers.Authorization).toBe("Bearer token");
  });

  it("loads every page of saved artifacts", async () => {
    const urls = [];
    const artifacts = await listArtifacts("token", async (url) => {
      urls.push(String(url));
      return jsonResponse(urls.length === 1 ? Array.from({ length: 100 }, (_, id) => ({ id })) : [{ id: 100 }]);
    });
    expect(artifacts).toHaveLength(101);
    expect(urls[1]).toContain("offset=100");
  });

  it("pins conversation versions, sends one idempotent question, and retries the same turn", async () => {
    const calls = [];
    const response = { question: { id: "question-1", status: "answered" }, answer: { id: "answer-1" } };
    const fetcher = async (url, init) => {
      calls.push({ url: String(url), init });
      return jsonResponse(String(url).includes("/versions") ? [] : response);
    };
    const versions = await listArtifactVersions("token", "artifact/a", fetcher);
    const conversation = await createChatConversation("token", "Artifact chat", fetcher);
    await replaceChatAttachments("token", "conversation-1", ["version-a", "version-b"], fetcher);
    await submitChatQuestion("token", "conversation-1", "request-1", "Compare these findings", fetcher);
    await retryChatQuestion("token", "conversation-1", "question-1", fetcher);
    await getChatConversation("token", "conversation-1", fetcher);

    expect(versions).toEqual([]);
    expect(conversation).toEqual(response);
    expect(calls[0].url).toContain("/artifacts/artifact%2Fa/versions");
    expect(JSON.parse(calls[2].init.body)).toEqual({ artifact_version_ids: ["version-a", "version-b"] });
    expect(JSON.parse(calls[3].init.body)).toEqual({ request_id: "request-1", content: "Compare these findings" });
    expect(calls[4].url).toEndWith("/messages/question-1/retry");
    expect(calls[5].url).toEndWith("/conversations/conversation-1");
  });

  it("downloads Markdown for a pinned artifact version", async () => {
    let requestUrl = "";
    const file = await exportArtifactMarkdown("token", "artifact/1", "version 1", async (url, init) => {
      requestUrl = String(url);
      expect(init.headers.Authorization).toBe("Bearer token");
      expect(init.cache).toBe("no-store");
      return new Response("# Cited artifact", {
        headers: {
          "Content-Type": "text/markdown; charset=utf-8",
          "Content-Disposition": "attachment; filename=knowledge-artifact-v1.md; filename*=UTF-8''Cited%20artifact-v1.md",
        },
      });
    });
    expect(requestUrl).toContain("/artifacts/artifact%2F1/versions/version%201/export/markdown");
    expect(file.filename).toBe("Cited artifact-v1.md");
    expect(file.content).toBe("# Cited artifact");
  });

  it("maps artifact input size failures to actionable text", async () => {
    await expect(createKnowledgeRun("token", ["resource"], "key", async () =>
      jsonResponse({ detail: "input_size_limit" }, 413)))
      .rejects.toThrow("Select fewer resources");
  });

  it("sends the expected run for extraction retries and reads saved text", async () => {
    const calls = [];
    const fetcher = async (url, init) => {
      calls.push({ url: String(url), init });
      return jsonResponse({ status: "succeeded", version_id: "version-1", text: "Saved text" });
    };
    await startExtraction("token", resource.id, "run-1", fetcher);
    await getExtraction("token", resource.id, fetcher);
    const version = await getExtractedVersion("token", resource.id, "version-1", fetcher);
    expect(JSON.parse(calls[0].init.body)).toEqual({ expected_run_id: "run-1" });
    expect(calls[0].init.headers.Authorization).toBe("Bearer token");
    expect(calls[1].url).toEndWith("/resources/resource-1/extraction");
    expect(calls[2].url).toEndWith("/resources/resource-1/versions/version-1");
    expect(version.text).toBe("Saved text");
  });
  it("uses only the HTTPS origin for website favicons", () => {
    expect(resourceFaviconUrl({ ...resource, submitted_url: "https://example.com/article?private=value" }))
      .toBe("https://example.com/favicon.ico");
    expect(resourceFaviconUrl({ ...resource, submitted_url: "https://127.0.0.1/" })).toBeNull();
    expect(resourceFaviconUrl({ ...resource, submitted_url: "https://host.local/" })).toBeNull();
    expect(resourceFaviconUrl({ ...resource, submitted_url: "http://example.com/" })).toBeNull();
    expect(resourceFaviconUrl({ ...resource, kind: "upload" })).toBeNull();
  });
  it("does not display a browser-check page as a saved resource title", () => {
    expect(resourceDisplayTitle({ ...resource, title: "A quick browser check, then you’re on your way." }))
      .toBe("Title unavailable");
    expect(resourceDisplayTitle({ ...resource, title: "An actual article" })).toBe("An actual article");
  });
  it("distinguishes saved URLs from repeated lines without claiming an unavailable URL was saved", () => {
    expect(duplicateNotice([{ status: "unavailable" }, { status: "duplicate_in_batch" }]))
      .toBe("1 URL is repeated in your list.");
    expect(duplicateNotice([{ status: "already_exists" }, { status: "duplicate_in_batch" }]))
      .toBe("1 URL is already registered. 1 URL is repeated in your list.");
    expect(duplicateNotice([{ status: "created" }])).toBeNull();
  });
  it("keeps original line numbers and ignores blank lines", () => {
    expect(splitResourceLines(" \r\nhttps://example.com\n\n  not a url  ")).toEqual([
      { lineNumber: 2, value: "https://example.com" },
      { lineNumber: 4, value: "not a url" },
    ]);
  });

  it("gives clear feedback for every backend outcome", () => {
    const outcome = (status, extras = {}) => ({
      line_number: 1,
      submitted_url: null,
      status,
      resource: null,
      duplicate_of_line: null,
      error_code: null,
      ...extras,
    });
    expect(describeResourceOutcome(outcome("created"))).toBe("Registered");
    expect(describeResourceOutcome(outcome("created", { error_code: "availability_unverified" })))
      .toBe("Registered; site access not verified");
    expect(describeResourceOutcome(outcome("already_exists"))).toBe("Already registered");
    expect(describeResourceOutcome(outcome("duplicate_in_batch", { duplicate_of_line: 2 })))
      .toBe("Duplicate in this list (line 2)");
    expect(describeResourceOutcome(outcome("unavailable", { error_code: "timeout" })))
      .toContain("timed out");
    expect(describeResourceOutcome(outcome("invalid", { error_code: "invalid_port" })))
      .toContain("unsupported port");
  });

  it("submits the multiline body to the batch endpoint and preserves partial outcomes", async () => {
    const response = {
      results: [
        { line_number: 1, submitted_url: resource.submitted_url, status: "created", resource, duplicate_of_line: null, error_code: null },
        { line_number: 3, submitted_url: resource.submitted_url, status: "duplicate_in_batch", resource, duplicate_of_line: 1, error_code: null },
        { line_number: 4, submitted_url: "https://offline.example/", status: "unavailable", resource: null, duplicate_of_line: null, error_code: "timeout" },
        { line_number: 5, submitted_url: null, status: "invalid", resource: null, duplicate_of_line: null, error_code: "invalid_url" },
      ],
    };
    let requestUrl = "";
    let requestInit;
    const result = await registerResources("verified-session-token", "https://example.com\n\nhttps://example.com/\nhttps://offline.example\nnope", async (input, init) => {
      requestUrl = String(input);
      requestInit = init;
      return jsonResponse(response);
    });

    expect(requestUrl).toContain("/api/v1/resources/batch");
    expect(requestInit?.method).toBe("POST");
    expect(requestInit?.headers).toMatchObject({ Authorization: "Bearer verified-session-token", "Content-Type": "application/json" });
    expect(JSON.parse(String(requestInit?.body))).toEqual({ text: "https://example.com\n\nhttps://example.com/\nhttps://offline.example\nnope" });
    expect(result.results.map((item) => item.status)).toEqual(["created", "duplicate_in_batch", "unavailable", "invalid"]);
    expect(result.results[2]?.error_code).toBe("timeout");
  });

  it("does not call the API for blank input or an empty token", async () => {
    let called = false;
    const fetcher = async () => {
      called = true;
      return jsonResponse([]);
    };

    expect(() => registerResources("token", " \n\r\n", fetcher)).toThrow(ResourceApiError);
    await expect(listResources("  ", fetcher)).rejects.toMatchObject({ status: 401 });
    expect(called).toBe(false);
  });

  it("loads saved resources without caching them", async () => {
    let requestInit;
    const saved = await listResources("verified-session-token", async (_input, init) => {
      requestInit = init;
      return jsonResponse([resource]);
    });

    expect(saved).toEqual([resource]);
    expect(requestInit?.cache).toBe("no-store");
    expect(requestInit?.headers).toMatchObject({ Authorization: "Bearer verified-session-token" });
  });

  it("refreshes a saved resource title with the session", async () => {
    let init;
    const updated = { ...resource, title: "Article title" };
    const result = await refreshResourceTitle("token", resource.id, async (input, options) => {
      expect(String(input)).toEndWith(`/api/v1/resources/${resource.id}/refresh-title`);
      init = options;
      return jsonResponse(updated);
    });
    expect(result.title).toBe("Article title");
    expect(init.method).toBe("POST");
    expect(init.headers).toMatchObject({ Authorization: "Bearer token" });
  });

  it("deletes a resource with the session and accepts the empty 204 response", async () => {
    let requestUrl;
    let requestInit;
    await expect(deleteResource("verified-session-token", resource.id, async (input, init) => {
      requestUrl = String(input);
      requestInit = init;
      return new Response(null, { status: 204 });
    })).resolves.toBeUndefined();
    expect(requestUrl).toEndWith(`/api/v1/resources/${resource.id}`);
    expect(requestInit.method).toBe("DELETE");
    expect(requestInit.headers).toMatchObject({ Authorization: "Bearer verified-session-token" });
  });

  it("reports delete failures without treating them as success", async () => {
    await expect(deleteResource("token", resource.id, async () => jsonResponse({}, 404)))
      .rejects.toMatchObject({ status: 404 });
    await expect(deleteResource("token", resource.id, async () => { throw new TypeError("offline"); }))
      .rejects.toMatchObject({ status: null });
  });

  it("maps authentication, validation, server, and network failures", async () => {
    for (const [status, expected] of [
      [401, "expired"],
      [422, "could not be accepted"],
      [500, "could not complete"],
    ]) {
      await expect(listResources("token", async () => jsonResponse({}, status)))
        .rejects.toThrow(expected);
    }
    await expect(listResources("token", async () => { throw new TypeError("offline"); }))
      .rejects.toMatchObject({ status: null });
  });
});
