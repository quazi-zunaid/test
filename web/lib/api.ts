"use client";
import { useQuery } from "@tanstack/react-query";
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(
      (
        {
          401: "Email or password is incorrect.",
          403: "Access denied for this account.",
          404: "This resource is unavailable.",
          409: "The record changed. Review the current version and retry.",
          422: "Check the required fields and allowed values.",
          429: "Too many requests. Wait a minute and try again.",
          503: "Service unavailable. Check the connection and retry.",
        } as Record<number, string>
      )[status] || "The request could not be completed. Please retry.",
    );
    if (code === "DUPLICATE")
      this.message = "This client ID or email is already in use.";
    if (code === "PASSWORD")
      this.message =
        "Check the current password and choose a different new password.";
    if (code === "ACTIVE_JOB")
      this.message = "A sync or analysis is already in progress.";
  }
}
export const endpoint = (id: string) => "/clients/" + encodeURIComponent(id);
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") {
    const csrf = await api<{ csrfToken: string }>("/auth/csrf").catch((e) => {
      if (e instanceof ApiError && e.status === 404)
        throw new ApiError(503, "AUTH_NOT_CONFIGURED");
      throw e;
    });
    if (!csrf.csrfToken) throw new ApiError(503, "CSRF");
    headers["X-CSRF-Token"] = csrf.csrfToken;
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch("/api" + path, {
    method,
    signal,
    credentials: "same-origin",
    cache: "no-store",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login")
      window.location.replace(
        (location.pathname.startsWith("/admin") ? "/admin/login" : "/login") +
          "?expired=1",
      );
    throw new ApiError(res.status, json?.error?.code || json?.code || "ERROR");
  }
  return json as T;
}
export function useApi<T>(path: string, enabled = true) {
  return useQuery<T>({
    queryKey: [path],
    queryFn: ({ signal }) => api<T>(path, "GET", undefined, signal),
    enabled,
  });
}
export async function collect<T>(path: string, signal: AbortSignal) {
  const rows: T[] = [];
  for (;;) {
    const page = await api<{ items: T[]; total: number }>(
      path +
        (path.includes("?") ? "&" : "?") +
        "limit=200&offset=" +
        rows.length,
      "GET",
      undefined,
      signal,
    );
    rows.push(...page.items);
    if (!page.items.length || rows.length >= page.total) return rows;
  }
}
export function useRows<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path, "all"],
    queryFn: ({ signal }) => collect<T>(path, signal),
    enabled,
  });
}
export const pending = (s?: string) => s === "queued" || s === "running";
export const readable = (e: unknown) =>
  e instanceof ApiError ? e.message : "Unable to connect. Please try again.";
