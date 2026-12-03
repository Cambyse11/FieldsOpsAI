/**
 * Same-origin API client. `/api/*` is proxied to FastAPI by Next.js, so the httpOnly
 * session cookies are sent automatically and never readable here (ADR-0009).
 *
 * - every request carries `X-Requested-With` (the backend's anti-CSRF requirement);
 * - a 401 triggers one refresh-token rotation, shared by concurrent requests, then a retry;
 * - errors are RFC 9457 Problem Details, surfaced as `ApiError`.
 */
import type { z } from "zod";

export const API_PREFIX = "/api/v1";
const NO_REFRESH = new Set(["/auth/login", "/auth/refresh", "/auth/logout"]);

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly title: string,
    readonly detail: string,
    readonly extra: Record<string, unknown> = {},
  ) {
    super(detail || title);
    this.name = "ApiError";
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  let body: Record<string, unknown> = {};
  try {
    body = (await response.json()) as Record<string, unknown>;
  } catch {
    // not JSON (proxy error page, empty body)
  }
  const { title, detail, ...extra } = body;
  return new ApiError(
    response.status,
    typeof title === "string" ? title : response.statusText,
    typeof detail === "string" ? detail : "The request failed.",
    extra,
  );
}

let refreshing: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  refreshing ??= fetch(`${API_PREFIX}/auth/refresh`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-Requested-With": "fieldops-web" },
  })
    .then((response) => response.ok)
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export type RequestOptions = {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
};

/** Raw fetch with CSRF header and one refresh-and-retry on 401. */
export async function rawFetch(path: string, options: RequestOptions = {}): Promise<Response> {
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  const init: RequestInit = {
    method: options.method ?? (options.body === undefined ? "GET" : "POST"),
    credentials: "same-origin",
    signal: options.signal,
    headers: {
      "X-Requested-With": "fieldops-web",
      ...(options.body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
    body:
      options.body === undefined
        ? undefined
        : isForm
          ? (options.body as FormData)
          : JSON.stringify(options.body),
  };
  let response = await fetch(`${API_PREFIX}${path}`, init);
  if (response.status === 401 && !NO_REFRESH.has(path) && (await refreshSession())) {
    response = await fetch(`${API_PREFIX}${path}`, init);
  }
  return response;
}

export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestOptions = {},
): Promise<T> {
  const response = await rawFetch(path, options);
  if (!response.ok) throw await toApiError(response);
  return schema.parse(await response.json());
}

/** For 204 responses. */
export async function apiVoid(path: string, options: RequestOptions = {}): Promise<void> {
  const response = await rawFetch(path, options);
  if (!response.ok) throw await toApiError(response);
}

export function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}
