import type { components } from "./types";

export type Schema = components["schemas"];
const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const res = await fetch(base + path, { signal, cache: "no-store" });
  if (!res.ok) throw new Error("API request failed (" + res.status + ")");
  return res.json();
}

export function bootstrap(signal: AbortSignal) {
  return Promise.all([get<Schema["Health"]>("/health", signal), get<Schema["Page_Client_"]>("/clients", signal)]);
}

export function clientStatus(id: string, signal: AbortSignal) {
  const path = "/clients/" + encodeURIComponent(id);
  return Promise.all([
    get<Schema["Integration"]>(path + "/integration", signal),
    get<Schema["Dashboard"]>(path + "/dashboard", signal),
  ]);
}
