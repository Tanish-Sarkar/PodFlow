export interface Resource {
  id: string;
  owner_id: string;
  kind: "url" | "upload";
  submitted_url: string | null;
  title: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const ACCEPTED_UPLOAD_EXTENSIONS = [".pdf", ".doc", ".docx", ".md", ".markdown"];

export function validateResourceFile(file: Pick<File, "name" | "size">): string | null {
  const extension = file.name.toLowerCase().match(/\.[^.]+$/)?.[0];
  if (!extension || !ACCEPTED_UPLOAD_EXTENSIONS.includes(extension)) {
    return "Choose a PDF, DOC, DOCX, or Markdown file.";
  }
  if (file.size <= 0 || file.size > MAX_UPLOAD_BYTES) {
    return "Files must be smaller than 10 MB and cannot be empty.";
  }
  return null;
}

export type ResourceOutcomeStatus =
  | "created"
  | "already_exists"
  | "duplicate_in_batch"
  | "unavailable"
  | "invalid";

export interface ResourceOutcome {
  line_number: number;
  submitted_url: string | null;
  status: ResourceOutcomeStatus;
  resource: Resource | null;
  duplicate_of_line: number | null;
  error_code: string | null;
}

export interface ResourceBatchResponse {
  results: ResourceOutcome[];
}

export function duplicateNotice(results: ResourceOutcome[]): string | null {
  const saved = results.filter((result) => result.status === "already_exists").length;
  const repeated = results.filter((result) => result.status === "duplicate_in_batch").length;
  const messages: string[] = [];
  if (saved) messages.push(`${saved} ${saved === 1 ? "URL is" : "URLs are"} already registered.`);
  if (repeated) messages.push(`${repeated} ${repeated === 1 ? "URL is" : "URLs are"} repeated in your list.`);
  return messages.length ? messages.join(" ") : null;
}

export function describeResourceOutcome(outcome: ResourceOutcome): string {
  switch (outcome.status) {
    case "created":
      if (outcome.error_code === "availability_unverified") {
        return "Registered; site access not verified";
      }
      return "Registered";
    case "already_exists":
      return "Already registered";
    case "duplicate_in_batch":
      return `Duplicate in this list${outcome.duplicate_of_line ? ` (line ${outcome.duplicate_of_line})` : ""}`;
    case "unavailable":
      if (outcome.error_code === "certificate_error") {
        return "The site's security certificate could not be verified; not registered";
      }
      if (outcome.error_code === "site_challenge") {
        return "Site requires a browser check; not registered";
      }
      return outcome.error_code === "timeout"
        ? "Unreachable, not registered (timed out)"
        : "Unreachable, not registered";
    case "invalid":
      return outcome.error_code === "invalid_port"
        ? "Invalid URL, not registered (unsupported port)"
        : "Invalid URL, not registered";
  }
}

export function resourceDisplayTitle(resource: Resource): string {
  const normalized = resource.title?.toLocaleLowerCase().replaceAll("’", "'").replace(/\.$/, "");
  if (normalized === "a quick browser check, then you're on your way") {
    return "Title unavailable";
  }
  return resource.title ?? (resource.kind === "url" ? "Title unavailable" : "Uploaded file");
}

export function resourceFaviconUrl(resource: Resource): string | null {
  if (resource.kind !== "url" || !resource.submitted_url) return null;
  try {
    const url = new URL(resource.submitted_url);
    const hostname = url.hostname.toLowerCase().replace(/\.$/, "");
    // Only public-looking hostnames are used for a browser-side image request.
    // Numeric and local names are excluded to avoid requests to local services.
    if (url.protocol !== "https:" || url.port || url.username || url.password ||
        !hostname.includes(".") || hostname.endsWith(".local") ||
        hostname.endsWith(".localhost") || /^[\d.]+$/.test(hostname) || hostname.includes(":")) {
      return null;
    }
    return `${url.origin}/favicon.ico`;
  } catch {
    return null;
  }
}

export class ResourceApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
  ) {
    super(message);
    this.name = "ResourceApiError";
  }
}

export interface ArtifactReference {
  passage_id: string;
  resource_id: string;
  resource_version_id: string;
  source_title: string;
  source_url: string | null;
  excerpt: string;
  locators: Array<Record<string, string | number>>;
}

export interface ArtifactStatement {
  text: string;
  references: ArtifactReference[];
}

export interface KnowledgeArtifactContent {
  schema_version: "1.0";
  title: string;
  summary: string;
  evidence_assessment: "sufficient" | "insufficient";
  sections: Array<{
    heading: string;
    content: string;
    references: ArtifactReference[];
  }>;
  key_findings: ArtifactStatement[];
  relationships: ArtifactStatement[];
  open_questions: string[];
  limitations: string[];
  sources: Array<{
    resource_id: string;
    resource_version_id: string;
    version_number: number;
    title: string;
    url: string | null;
  }>;
}

export interface ArtifactVersion {
  id: string;
  artifact_id: string;
  version_number: number;
  originating_run_id: string | null;
  content: KnowledgeArtifactContent;
  created_at: string;
}

export interface KnowledgeArtifact {
  id: string;
  title: string;
  lifecycle_status: string;
  latest_version: ArtifactVersion | null;
}

export interface KnowledgeRun {
  run_id: string;
  status: "running" | "succeeded" | "failed";
  failure_code: string | null;
  artifact_id: string | null;
  artifact_version_id: string | null;
}

export interface ChatCitation {
  citation_order: number;
  artifact_version_id: string | null;
  artifact_title: string | null;
  source_version_id: string | null;
  source_title: string | null;
  excerpt: string | null;
  locator: Record<string, unknown>;
  evidence_id: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
  status: "pending" | "generating" | "answered" | "failed" | null;
  failure_code: string | null;
  retrieval_mode: "hybrid" | "keyword_fallback" | null;
  attempt: number;
  artifact_version_ids: string[];
  citations: ChatCitation[];
}

export interface ChatConversation {
  id: string;
  title: string | null;
  artifact_version_ids: string[];
  messages: ChatMessage[];
}

export interface ChatTurn {
  question: ChatMessage;
  answer: ChatMessage | null;
}

type Fetcher = typeof fetch;

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

function authHeaders(accessToken: string): HeadersInit {
  const token = accessToken.trim();
  if (!token) throw new ResourceApiError("Sign in to load and register resources.", 401);
  return { Authorization: `Bearer ${token}` };
}

async function request<T>(
  path: string,
  accessToken: string,
  init: RequestInit = {},
  fetcher: Fetcher = fetch,
): Promise<T> {
  const headers = authHeaders(accessToken);
  let response: Response;
  try {
    response = await fetcher(`${API_BASE_URL}/api/v1${path}`, {
      ...init,
      cache: "no-store",
      headers: {
        ...headers,
        ...init.headers,
      },
    });
  } catch {
    throw new ResourceApiError("Could not reach PodFlow. Check your connection and try again.", null);
  }

  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      throw new ResourceApiError("Your session is missing or expired. Sign in again to continue.", response.status);
    }
    const detail = await response.clone().json().catch(() => null) as { detail?: unknown } | null;
    const detailMessages: Record<string, string> = {
      empty_artifact_scope: "Attach at least one saved knowledge artifact before asking a question.",
      embedding_not_configured: "Chat retrieval is not configured yet.",
      embedding_auth_failed: "Chat retrieval could not authenticate with its embedding provider.",
      embedding_access_denied: "The embedding model is unavailable for this provider account.",
      embedding_rate_limited: "Chat retrieval is busy. Retry in a moment.",
      embedding_daily_quota_exhausted: "The embedding provider's daily limit is reached. Try later or review its project limits.",
      embedding_billing_required: "The embedding provider requires billing before this request can run.",
      embedding_retry_later: "The embedding provider asked PodFlow to wait longer. Retry this question later.",
      embedding_unavailable: "Chat retrieval is temporarily unavailable. Retry this question.",
      embedding_timeout: "Retrieval took too long. Retry this question.",
      invalid_model_citation: "The model returned a citation outside the supplied evidence. Retry.",
      idempotency_conflict: "This request ID was already used for different question text.",
      pinned_artifact_unavailable: "A pinned artifact version is unavailable. Update attachments and retry.",
      artifact_evidence_limit_exceeded: "These artifacts contain too much evidence for one question. Detach an artifact and retry.",
      source_not_extracted: "Extract text for each selected resource before creating Knowledge.",
      browser_verification_required: "A selected source contains a browser verification page. Upload an accessible copy and extract it first.",
      input_size_limit: "These sources exceed the input limit. Select fewer resources and retry.",
      source_count_limit: "Select no more than 10 extracted resources.",
      provider_not_configured: "Knowledge generation is not configured yet.",
      provider_auth_failed: "Knowledge generation could not authenticate with its provider.",
      provider_access_denied: "The configured model is unavailable for this provider account.",
      provider_rate_limited: "The model is busy. Retry in a moment.",
      provider_unavailable: "The model service is temporarily unavailable. Retry this request.",
      provider_invalid_response: "The model returned an invalid response. Retry generation.",
      invalid_model_output: "The model returned an invalid answer or artifact. Retry.",
      generation_timeout: "Generation took too long. Retry this request.",
      generation_failed: "PodFlow could not finish this artifact. Retry generation.",
      output_size_limit: "The generated artifact exceeded the save limit. Retry with fewer sources.",
    };
    const message = typeof detail?.detail === "string" && detailMessages[detail.detail]
      ? detailMessages[detail.detail]
      : response.status === 413
        ? "Selected source text exceeds the generation size limit. Select fewer resources."
        : response.status === 409
          ? "This request conflicts with an earlier generation. Try again."
          : response.status === 422
      ? "The request could not be accepted. Check the URL list and try again."
      : "PodFlow could not complete the request. Try again.";
    throw new ResourceApiError(message, response.status);
  }

  if (response.status === 204) return undefined as T;

  try {
    return (await response.json()) as T;
  } catch {
    throw new ResourceApiError("PodFlow returned an invalid response. Try again.", response.status);
  }
}

export async function listArtifacts(accessToken: string, fetcher?: Fetcher): Promise<KnowledgeArtifact[]> {
  const artifacts: KnowledgeArtifact[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await request<KnowledgeArtifact[]>(`/artifacts?limit=100&offset=${offset}`, accessToken, {}, fetcher);
    artifacts.push(...page);
    if (page.length < 100) return artifacts;
  }
}

export function deleteArtifact(accessToken: string, artifactId: string): Promise<void> {
  return request(`/artifacts/${encodeURIComponent(artifactId)}`, accessToken, { method: "DELETE" });
}

export function getArtifactVersion(accessToken: string, artifactId: string, versionId: string): Promise<ArtifactVersion> {
  return request(`/artifacts/${encodeURIComponent(artifactId)}/versions/${encodeURIComponent(versionId)}`, accessToken);
}

export function listArtifactVersions(
  accessToken: string,
  artifactId: string,
  fetcher?: Fetcher,
): Promise<ArtifactVersion[]> {
  return request(`/artifacts/${encodeURIComponent(artifactId)}/versions`, accessToken, {}, fetcher);
}

export function listChatConversations(accessToken: string): Promise<ChatConversation[]> {
  return request("/conversations?limit=100", accessToken);
}

export function renameChatConversation(accessToken: string, id: string, title: string): Promise<ChatConversation> {
  return request(`/conversations/${encodeURIComponent(id)}/title`, accessToken, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }),
  });
}

export function deleteChatConversation(accessToken: string, id: string): Promise<void> {
  return request(`/conversations/${encodeURIComponent(id)}`, accessToken, { method: "DELETE" });
}

export function createChatConversation(
  accessToken: string,
  title?: string,
  fetcher?: Fetcher,
): Promise<ChatConversation> {
  return request("/conversations", accessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title ?? null, artifact_version_ids: [] }),
  }, fetcher);
}

export function getChatConversation(
  accessToken: string,
  conversationId: string,
  fetcher?: Fetcher,
): Promise<ChatConversation> {
  return request(`/conversations/${encodeURIComponent(conversationId)}`, accessToken, {}, fetcher);
}

export function replaceChatAttachments(
  accessToken: string,
  conversationId: string,
  artifactVersionIds: string[],
  fetcher?: Fetcher,
): Promise<ChatConversation> {
  return request(`/conversations/${encodeURIComponent(conversationId)}/attachments`, accessToken, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ artifact_version_ids: artifactVersionIds }),
  }, fetcher);
}

export function submitChatQuestion(
  accessToken: string,
  conversationId: string,
  requestId: string,
  content: string,
  fetcher?: Fetcher,
): Promise<ChatTurn> {
  return request(`/conversations/${encodeURIComponent(conversationId)}/messages`, accessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request_id: requestId, content }),
  }, fetcher);
}

export function retryChatQuestion(
  accessToken: string,
  conversationId: string,
  messageId: string,
  fetcher?: Fetcher,
): Promise<ChatTurn> {
  return request(
    `/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/retry`,
    accessToken,
    { method: "POST" },
    fetcher,
  );
}

export function createKnowledgeRun(
  accessToken: string,
  resourceIds: string[],
  idempotencyKey: string,
  fetcher?: Fetcher,
): Promise<KnowledgeRun> {
  return request<KnowledgeRun>("/knowledge/runs", accessToken, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": idempotencyKey,
    },
    body: JSON.stringify({ resource_ids: resourceIds }),
  }, fetcher);
}

export function getKnowledgeRun(
  accessToken: string, runId: string, fetcher?: Fetcher,
): Promise<KnowledgeRun> {
  return request<KnowledgeRun>(`/knowledge/runs/${encodeURIComponent(runId)}`, accessToken, {}, fetcher);
}

export interface MarkdownArtifactExport {
  filename: string;
  content: string;
}

export async function downloadArtifactFile(
  accessToken: string, artifactId: string, versionId: string, format: "docx" | "pdf",
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/artifacts/${encodeURIComponent(artifactId)}` +
      `/versions/${encodeURIComponent(versionId)}/export/${format}`, {
      cache: "no-store", headers: authHeaders(accessToken),
    });
  } catch { throw new ResourceApiError("Could not reach PodFlow.", null); }
  if (!response.ok) throw new ResourceApiError("Could not export this document. Try again.", response.status);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = `knowledge-artifact.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export interface DocumentShare {
  presentation_id: string;
  share_id: string;
  token: string;
  expires_at: string;
}

export type DocumentShareMetadata = Omit<DocumentShare, "token">;

export function listDocumentShares(accessToken: string, artifactId: string, versionId: string): Promise<DocumentShareMetadata[]> {
  return request(`/artifacts/${encodeURIComponent(artifactId)}/versions/${encodeURIComponent(versionId)}/document-shares`, accessToken);
}

export function createDocumentShare(accessToken: string, artifactId: string, versionId: string): Promise<DocumentShare> {
  return request(`/artifacts/${encodeURIComponent(artifactId)}/versions/${encodeURIComponent(versionId)}/document-share`, accessToken, { method: "POST" });
}

export function revokeDocumentShare(accessToken: string, share: DocumentShareMetadata): Promise<void> {
  return request(`/presentations/${encodeURIComponent(share.presentation_id)}/shares/${encodeURIComponent(share.share_id)}`, accessToken, { method: "DELETE" });
}

export async function exportArtifactMarkdown(
  accessToken: string,
  artifactId: string,
  versionId: string,
  fetcher: Fetcher = fetch,
): Promise<MarkdownArtifactExport> {
  const headers = authHeaders(accessToken);
  let response: Response;
  try {
    response = await fetcher(
      `${API_BASE_URL}/api/v1/artifacts/${encodeURIComponent(artifactId)}` +
      `/versions/${encodeURIComponent(versionId)}/export/markdown`,
      { cache: "no-store", headers },
    );
  } catch {
    throw new ResourceApiError("Could not reach PodFlow. Check your connection and try again.", null);
  }
  if (!response.ok) {
    throw new ResourceApiError(
      response.status === 401 || response.status === 403
        ? "Your session is missing or expired. Sign in again to continue."
        : "Could not export this knowledge artifact. Try again.",
      response.status,
    );
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  return {
    filename: filename ? decodeURIComponent(filename) : "knowledge-artifact.md",
    content: await response.text(),
  };
}

export function splitResourceLines(text: string): Array<{ lineNumber: number; value: string }> {
  return text
    .split(/\r?\n/)
    .flatMap((line, index) => {
      const value = line.trim();
      return value ? [{ lineNumber: index + 1, value }] : [];
    });
}

export function listResources(accessToken: string, fetcher?: Fetcher): Promise<Resource[]> {
  return request<Resource[]>("/resources?limit=100", accessToken, {}, fetcher);
}

export interface ExtractionStatus {
  status: "not_started" | "queued" | "running" | "succeeded" | "failed" | "interrupted";
  run_id: string | null;
  failure_code: string | null;
  version_id: string | null;
}

export interface ExtractedVersion {
  id: string;
  text: string | null;
  fetched_at: string | null;
  metadata: Record<string, unknown>;
}

export function getExtraction(
  accessToken: string, id: string, fetcher?: Fetcher,
): Promise<ExtractionStatus> {
  return request(`/resources/${encodeURIComponent(id)}/extraction`, accessToken, {}, fetcher);
}

export function startExtraction(
  accessToken: string, id: string, expectedRunId: string | null, fetcher?: Fetcher,
): Promise<ExtractionStatus> {
  return request(`/resources/${encodeURIComponent(id)}/extraction`, accessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_run_id: expectedRunId }),
  }, fetcher);
}

export function getExtractedVersion(
  accessToken: string, id: string, versionId: string, fetcher?: Fetcher,
): Promise<ExtractedVersion> {
  return request(
    `/resources/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}`,
    accessToken,
    {},
    fetcher,
  );
}

export function deleteResource(accessToken: string, resourceId: string, fetcher?: Fetcher): Promise<void> {
  return request<void>(`/resources/${encodeURIComponent(resourceId)}`, accessToken, { method: "DELETE" }, fetcher);
}

export async function uploadResource(accessToken: string, file: File): Promise<Resource> {
  const validation = validateResourceFile(file);
  if (validation) throw new ResourceApiError(validation, 422);
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/resources/upload?filename=${encodeURIComponent(file.name)}`, {
      method: "POST", headers: authHeaders(accessToken), body: file,
    });
  } catch {
    throw new ResourceApiError("Could not reach PodFlow. Check your connection and try again.", null);
  }
  if (response.status === 409) throw new ResourceApiError("This file is already registered.", 409);
  if (response.status === 401 || response.status === 403) throw new ResourceApiError("Sign in again to upload files.", response.status);
  if (response.status === 413) throw new ResourceApiError("File exceeds the 10 MB limit.", 413);
  if (response.status === 422) throw new ResourceApiError("This file is invalid or unsupported.", 422);
  if (!response.ok) throw new ResourceApiError("Could not upload the file. Try again.", response.status);
  return await response.json() as Resource;
}

export function refreshResourceTitle(accessToken: string, resourceId: string, fetcher?: Fetcher): Promise<Resource> {
  return request<Resource>(`/resources/${encodeURIComponent(resourceId)}/refresh-title`, accessToken, { method: "POST" }, fetcher);
}

export function registerResources(
  accessToken: string,
  text: string,
  fetcher?: Fetcher,
): Promise<ResourceBatchResponse> {
  if (!splitResourceLines(text).length) {
    throw new ResourceApiError("Paste at least one URL, with one URL on each line.", 422);
  }
  return request<ResourceBatchResponse>(
    "/resources/batch",
    accessToken,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    },
    fetcher,
  );
}
