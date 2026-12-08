export interface Resource {
  id: string;
  owner_id: string;
  kind: "url" | "upload";
  submitted_url: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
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
      return "Registered";
    case "already_exists":
      return "Already registered";
    case "duplicate_in_batch":
      return `Duplicate in this list${outcome.duplicate_of_line ? ` (line ${outcome.duplicate_of_line})` : ""}`;
    case "unavailable":
      return outcome.error_code === "timeout"
        ? "Unreachable, not registered (timed out)"
        : "Unreachable, not registered";
    case "invalid":
      return outcome.error_code === "invalid_port"
        ? "Invalid URL, not registered (unsupported port)"
        : "Invalid URL, not registered";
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

export function deleteResource(accessToken: string, resourceId: string, fetcher?: Fetcher): Promise<void> {
  return request<void>(`/resources/${encodeURIComponent(resourceId)}`, accessToken, { method: "DELETE" }, fetcher);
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
