/**
 * The only place the app calls the API.
 *
 * - Same origin (`/api/...`, DESIGN_DECISIONS 4.2) with the session cookie;
 *   the cookie is HttpOnly, so this code never sees or stores the token.
 * - Adds the CSRF header to every state-changing request (2.2).
 * - `cache: "no-store"`: responses are never kept by the browser cache.
 * - Records each call for the evidence panel (4.4): kept in memory only,
 *   passwords redacted, cleared on logout.
 */

export interface Call {
  at: string;
  method: string;
  path: string;
  status: number | "network error";
  request?: unknown;
  response?: unknown;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(detail);
  }
}

/** The request never got an answer (offline, server down, response lost). */
export class NetworkError extends Error {}

const MAX_CALLS = 8;
let calls: Call[] = [];
const listeners = new Set<(calls: Call[]) => void>();

export function onEvidence(listener: (calls: Call[]) => void): () => void {
  listeners.add(listener);
  listener(calls);
  return () => listeners.delete(listener);
}

export function clearEvidence(): void {
  calls = [];
  listeners.forEach((l) => l(calls));
}

function record(call: Call): void {
  calls = [call, ...calls].slice(0, MAX_CALLS);
  listeners.forEach((l) => l(calls));
}

function redact(body: unknown): unknown {
  if (body && typeof body === "object" && "password" in body) {
    return { ...(body as Record<string, unknown>), password: "••••••" };
  }
  return body;
}

function detailOf(data: unknown, status: number): string {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  return `request failed (${status})`;
}

export async function api<T>(method: "GET" | "POST" | "PUT", path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-BIKI-CSRF"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const at = new Date().toISOString();

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    record({ at, method, path, status: "network error", request: redact(body) });
    throw new NetworkError("no response from the server");
  }

  const text = await response.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  record({ at, method, path, status: response.status, request: redact(body), response: data });
  if (!response.ok) throw new ApiError(response.status, detailOf(data, response.status));
  return data as T;
}
