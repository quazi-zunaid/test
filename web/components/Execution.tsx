"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  ChevronRight,
  Clock3,
  TriangleAlert,
  MessagesSquare,
} from "lucide-react";
import type { S } from "../lib/contracts";
import { api, pending } from "../lib/api";
import { runQuery, useReport } from "../lib/data";
import { useSpace } from "./Shell";
import {
  Badge,
  Button,
  date,
  Head,
  Info,
  Issue,
  Loading,
  Panel,
  stamp,
  Empty,
} from "./ui";
import { Sources } from "./Evidence";
import { Changes } from "./Schedule";
import { Operations } from "./Operations";
import { Table } from "./Table";
const descriptions: Record<string, string> = {
  get_catalog_summary: "Read the active catalog and categories",
  discover_events: "Discover relevant dates and check regional sources",
  map_event_products: "Map events to products for review",
  get_sales_evidence: "Retrieve sales evidence for matched products",
  forecast_demand: "Request demand projections",
  analyze_inventory: "Compare projected demand with available stock",
  get_run_recommendations: "Read consolidated recommendations",
  generate_summary: "Summarize priorities and supporting evidence",
  fixture_replay: "Replay a saved contract example",
};
const short = (s: string) =>
  s.length > 22 ? s.slice(0, 17) + "…" + s.slice(-5) : s;
function historyDelay(n: number) {
  return Math.min(10000, 1500 * 2 ** Math.floor(n / 5));
}
export function History() {
  const { url, base } = useSpace(),
    [offset, set] = useState(0);
  const path = url + "/runs?limit=10&offset=" + offset;
  const q = useQuery({
    queryKey: [path],
    queryFn: ({ signal }) =>
      api<S["Page_RunSummary_"]>(path, "GET", undefined, signal),
    refetchInterval: (q) =>
      !q.state.error && q.state.data?.items.some((r) => pending(r.status))
        ? historyDelay(q.state.dataUpdateCount)
        : false,
  });
  return (
    <>
      <Head
        title="Analysis history"
        subtitle="Open an analysis to inspect its tool calls and evidence."
      >
        <Operations />
      </Head>
      <Panel
        title="Analysis runs"
        action={q.data && <small>{q.data.total} records</small>}
      >
        {q.isPending ? (
          <Loading />
        ) : q.error ? (
          <Issue error={q.error} retry={q.refetch} />
        ) : (
          <>
            <Table
              rows={q.data.items}
              rowKey={(r) => r.runId}
              columns={[
                [
                  "Run",
                  (r) => (
                    <Link
                      title={r.runId}
                      href={base + "/runs/" + encodeURIComponent(r.runId)}
                    >
                      {short(r.runId)}
                    </Link>
                  ),
                ],
                ["As of", (r) => date(r.asOf), (r) => r.asOf],
                ["Trigger", (r) => r.trigger],
                [
                  "Commerce",
                  (r) => <Badge value={r.commerceMode ?? r.sourceMode} />,
                ],
                [
                  "AI mode",
                  (r) =>
                    r.discoveryMode === "fixture"
                      ? "Offline"
                      : (r.discoveryMode ?? "Replay"),
                ],
                ["Calculations", (r) => r.calculationMode ?? "Fixture"],
                ["Status", (r) => <Badge value={r.status} />],
                [
                  "Details",
                  (r) => (
                    <Link href={base + "/runs/" + encodeURIComponent(r.runId)}>
                      View execution →
                    </Link>
                  ),
                ],
              ]}
            />
            {q.data.total > 10 && (
              <div className="row mt-4">
                <Button
                  variant="outline"
                  disabled={!offset}
                  onClick={() => set(offset - 10)}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  disabled={offset + 10 >= q.data.total}
                  onClick={() => set(offset + 10)}
                >
                  Next
                </Button>
              </div>
            )}
          </>
        )}
      </Panel>
    </>
  );
}
function resultText(value: S["Step"]["result"]) {
  const fields = [
    "categories",
    "skus",
    "excludedSkus",
    "batches",
    "status",
    "providers",
    "events",
    "matches",
    "mock",
    "quality",
    "coverageDays",
    "eligibleOrders",
    "totalOrders",
    "unknownTestFlags",
    "unknownNetQuantities",
    "observations",
    "supported",
    "insufficientSkus",
    "version",
    "holdout",
    "baseline",
    "adjusted",
    "naive",
    "mae",
    "rmse",
    "wape",
    "bias",
    "forecasted",
    "critical",
    "unknown",
    "policy",
    "safetyPct",
    "protection",
    "rows",
    "recommendations",
    "actions",
    "summary",
    "sku",
    "eventId",
    "eventIds",
    "name",
    "verified",
    "sourceMode",
    "usableOccurrences",
    "forecastQty",
    "availableQty",
    "shortageQty",
    "id",
    "risk",
    "restockQty",
    "revenueAtRisk",
    "currency",
    "recommendationId",
    "reason",
    "calendar",
    "web_search",
    "calendar_cache",
    "web_search_cache",
    "web_search_stale_cache",
    "calendar_stale_cache",
  ];
  return JSON.stringify(value, fields, 2);
}
function Trace({
  run,
  report,
}: {
  run: S["Run"];
  report?: S["Analysis"] | null;
}) {
  return (
    <Panel
      title="Execution trace"
      action={
        <small>
          {run.trace.length}{" "}
          {run.trace.length === 1 ? "tool record" : "tool records"}
        </small>
      }
    >
      {!run.trace.length && (
        <Empty>
          {pending(run.status)
            ? "Waiting for the first tool result…"
            : "No tool activity recorded."}
        </Empty>
      )}
      {run.trace.map((t, index) => {
        const step = report?.steps?.[index],
          detail = step?.tool === t.tool ? step : null;
        const Icon =
          t.status === "completed"
            ? CheckCircle2
            : t.status === "running"
              ? Clock3
              : TriangleAlert;
        return (
          <details key={index} className="trace">
            <summary>
              <Icon
                className={
                  t.status === "completed"
                    ? "text-emerald-600"
                    : "text-amber-600"
                }
              />
              <div>
                <strong>{t.tool}</strong>
                <small>{descriptions[t.tool] || t.status}</small>
              </div>
              <div className="row">
                <Badge value={t.status} />
                <span>
                  {t.resultCount} {t.resultCount === 1 ? "result" : "results"}
                </span>
                <span>{t.durationMs} ms</span>
                <strong>{detail ? detail.progress + "%" : "—"}</strong>
              </div>
              <ChevronRight />
            </summary>
            {detail ? (
              <>
                <div className="row mb-3">
                  <Badge value={detail.stage} />
                  <span>Driver · {detail.driver}</span>
                </div>
                {detail.providerCalls?.map((c, i) => (
                  <p className="fine" key={i}>
                    {c.operation} / {c.model} / {c.status}
                  </p>
                ))}
                <pre>{resultText(detail.result)}</pre>
              </>
            ) : (
              <p>No additional result payload was recorded.</p>
            )}
          </details>
        );
      })}
    </Panel>
  );
}
export function Execution({ runId }: { runId: string }) {
  const { url, base } = useSpace(),
    cache = useQueryClient(),
    path = url + "/runs/" + encodeURIComponent(runId);
  const q = useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => api<S["Run"]>(path, "GET", undefined, signal),
    refetchInterval: (q) =>
      !q.state.error && pending(q.state.data?.status)
        ? historyDelay(q.state.dataUpdateCount)
        : false,
    staleTime: 0,
  });
  const r = q.data,
    report = useReport(r?.runId),
    snapshot = report.data;
  useEffect(() => {
    if (!r) return;
    cache.invalidateQueries({ queryKey: [path + "/report"] });
    if (!pending(r.status))
      cache.invalidateQueries({
        predicate: (q) =>
          String(q.queryKey[0]).startsWith(url + "/") &&
          !String(q.queryKey[0]).startsWith(path),
      });
  }, [cache, r, path, url]);
  if (q.error) return <Issue error={q.error} retry={q.refetch} />;
  if (!r) return <Loading />;
  const replay = r.trace.some((t) => t.tool === "fixture_replay");
  return (
    <>
      <Head
        title="Analysis execution"
        subtitle={<span className="break-all">{runId}</span>}
      >
        <Button variant="outline" asChild>
          <Link href={base + "/runs"}>Analysis history</Link>
        </Button>
        {["completed", "partial"].includes(r.status) && (
          <Button asChild>
            <Link href={base + "/assistant" + runQuery(runId)}>
              <MessagesSquare />
              Ask about this run
            </Link>
          </Button>
        )}
      </Head>
      <Panel>
        <div className="between">
          <div className="row">
            <Activity />
            <h2 className="capitalize">{r.stage}</h2>
            <Badge value={r.status} />
          </div>
          <strong>{r.progress}%</strong>
        </div>
        <progress value={r.progress} max={100} aria-label="Run progress" />
        <div className="between mt-4">
          <div className="row">
            <Badge value={replay ? "Fixture replay" : r.sourceMode} />
            {snapshot && (
              <>
                <Badge
                  value={
                    (snapshot.discoveryMode === "fixture"
                      ? "Offline"
                      : "Live") + " discovery"
                  }
                />
                <Badge
                  value={
                    (snapshot.mappingMode === "fixture"
                      ? "Offline"
                      : (snapshot.mappingMode ?? "Unknown")) + " mapping"
                  }
                />
                {snapshot.summaryProvider && (
                  <Badge value={snapshot.summaryProvider + " summary"} />
                )}
                {snapshot.mockAnalytics ? (
                  <Badge value="Mock analytics" />
                ) : (
                  <Badge
                    value={
                      "Computed / " +
                      snapshot.commerceMode +
                      " / " +
                      snapshot.modelVersion
                    }
                  />
                )}
              </>
            )}
          </div>
          <small>
            As of {date(r.asOf)} · {r.trigger}
          </small>
        </div>
        {snapshot?.quality?.coverageDays != null && (
          <p className="note">
            {String(snapshot.quality.eligibleOrders)} eligible of{" "}
            {String(snapshot.quality.totalOrders)} orders /{" "}
            {String(snapshot.quality.coverageDays)} covered days. Unknown test
            flags {String(snapshot.quality.unknownTestFlags)}, unknown
            quantities {String(snapshot.quality.unknownNetQuantities)}.{" "}
            Insufficient history{" "}
            {String(snapshot.quality.insufficientSkus ?? "pending")},
            unavailable stock{" "}
            {String(snapshot.quality.unknownInventorySkus ?? "pending")}.{" "}
            {String(snapshot.quality.availability)}
          </p>
        )}
        {r.error && (
          <div className="issue" role="alert">
            {r.error.message}
          </div>
        )}
        {snapshot?.warnings?.map((w, i) => (
          <p className="note mt-3" key={i}>
            {w}
          </p>
        ))}
        <Issue error={report.error} retry={report.refetch} />
      </Panel>
      <div className="wide-grid">
        <div className="stack">
          {snapshot && <Changes report={snapshot} />}
          <Trace run={r} report={snapshot} />
        </div>
        <div className="stack self-start">
          <Panel title="Analysis summary">
            <p>
              {snapshot?.summary?.summary ||
                (replay
                  ? "This run replays the saved fixture. No live tool sequence was recorded."
                  : "No consolidated summary available yet.")}
            </p>
            {snapshot?.summary?.actions.slice(0, 10).map((a) => (
              <p className="note my-3" key={a.recommendationId}>
                {a.reason}
              </p>
            ))}
            {["completed", "partial"].includes(r.status) && (
              <Link
                className="block mt-4"
                href={base + "/recommendations" + runQuery(runId)}
              >
                View recommendations →
              </Link>
            )}
          </Panel>
          <Panel title="Timing">
            <Info
              rows={[
                ["Started", stamp(r.startedAt)],
                ["Ended", stamp(r.endedAt)],
                ["Horizon", snapshot ? snapshot.horizonDays + " days" : null],
              ]}
            />
          </Panel>
        </div>
      </div>
      {snapshot?.events?.map((e) => (
        <Panel key={e.id}>
          <Sources event={e} />
          {snapshot.mappings
            ?.filter((m) => m.eventId === e.id)
            .map((m) => (
              <p className="note mt-4" key={m.sku}>
                {m.sku} · {m.relevance} relevance · {m.evidenceStatus} ·{" "}
                {m.reason}
              </p>
            ))}
        </Panel>
      ))}
    </>
  );
}
