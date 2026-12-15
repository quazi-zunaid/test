"use client";
import { useQuery } from "@tanstack/react-query";
import { useSpace } from "../components/Shell";
import { api, ApiError, useApi, useRows } from "./api";
import type { S, Integration } from "./contracts";
export const runQuery = (run?: string | null) =>
  run ? "?runId=" + encodeURIComponent(run) : "";
export function useReport(id?: string | null) {
  const { url } = useSpace(),
    path = url + "/runs/" + encodeURIComponent(id || "") + "/report";
  return useQuery({
    queryKey: [path],
    enabled: !!id,
    queryFn: async ({ signal }) => {
      try {
        return await api<S["Analysis"]>(path, "GET", undefined, signal);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}
export function useData(runId?: string) {
  const { url } = useSpace();
  const dash = useApi<S["Dashboard"]>(url + "/dashboard");
  const run = runId || dash.data?.runId;
  const integration = useApi<Integration>(url + "/integration");
  const events = useRows<S["Event"]>(
    url + "/events" + runQuery(run),
    !!dash.data,
  );
  const recs = useRows<S["Recommendation"]>(
    url + "/recommendations" + runQuery(run),
    !!dash.data,
  );
  const products = useRows<S["Product"]>(url + "/products");
  const inventory = useRows<S["Inventory"]>(url + "/inventory");
  const report = useReport(run);
  const queries = [
    dash,
    integration,
    events,
    recs,
    products,
    inventory,
    report,
  ];
  return {
    run,
    loading: dash.isPending || events.isLoading || recs.isLoading,
    error: queries.find((q) => q.error)?.error,
    retry: () =>
      queries.forEach((q) => {
        if (q.error) q.refetch();
      }),
    dash: dash.data,
    integration: integration.data,
    report: report.data,
    events: events.data || [],
    rows: recs.data || [],
    products: products.data || [],
    stock: inventory.data || [],
  };
}
export type Data = ReturnType<typeof useData>;
export function useDetail(sku?: string, run?: string | null) {
  const { url } = useSpace();
  return useApi<S["RecommendationDetail"]>(
    url + "/recommendations/" + encodeURIComponent(sku || "") + runQuery(run),
    !!sku,
  );
}
export const riskOrder = ["critical", "high", "medium", "low", "unknown"];
export function days(day: string | null, asOf?: string | null) {
  if (!day) return null;
  return Math.round(
    (Date.parse(day) -
      Date.parse(asOf || new Date().toISOString().slice(0, 10))) /
      86400000,
  );
}
