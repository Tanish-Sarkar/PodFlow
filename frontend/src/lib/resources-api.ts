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
    const message = response.status === 422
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
