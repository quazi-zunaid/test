"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient, useQuery, useMutation } from "@tanstack/react-query";
import { RefreshCw, Play } from "lucide-react";
import { api, pending, useApi, readable } from "../lib/api";
import type { S, Integration, Settings } from "../lib/contracts";
import { useSpace } from "./Shell";
import { Badge, Button, Issue, Modal, useToast } from "./ui";
export function Sync({ inline = false }: { inline?: boolean }) {
  const { url, base, fixture } = useSpace(),
    [job, start] = useState(""),
    [open, set] = useState(false),
    cache = useQueryClient();
  const path = url + "/sync";
  const integration = useApi<Integration>(url + "/integration");
  const synthetic = integration.data?.adapterType === "synthetic";
  const [incremental, selectIncremental] = useState(false);
  const post = useMutation({
    mutationFn: () => {
      const end = new Date();
      end.setUTCDate(end.getUTCDate() + 1);
      end.setUTCHours(0, 0, 0, 0);
      const begin = new Date(end);
      begin.setUTCFullYear(end.getUTCFullYear() - 3);
      const body: S["SyncRequest"] = {
        incremental: synthetic && incremental,
        start: begin.toISOString(),
        end: end.toISOString(),
      };
      return api<S["SyncQueued"]>(path, "POST", body);
    },
    onSuccess: (data) => start(data.jobId),
  });
  const q = useQuery({
    queryKey: [path, job],
    enabled: !!job,
    queryFn: async ({ signal }) => {
      const data = await api<S["SyncJob"]>(
        path + "/" + encodeURIComponent(job),
        "GET",
        undefined,
        signal,
      );
      if (!pending(data.status))
        await cache.invalidateQueries({
          predicate: (q) => q.queryKey[0] !== path,
        });
      return data;
    },
    refetchInterval: (q) =>
      !q.state.error && pending(q.state.data?.status) ? 2000 : false,
    staleTime: Infinity,
  });
  const busy =
    post.isPending ||
    (!!job && !q.error && (q.isPending || pending(q.data?.status)));
  const content = (
    <div className="stack">
      <p>
        {fixture
          ? "Replays the synthetic snapshot. No live commerce data is requested."
          : synthetic
            ? "Generate the configured catalog, order history and inventory snapshots."
            : "Read the live catalog, inventory and the last three years of orders."}
      </p>
      {synthetic && !fixture && integration.data?.lastSyncAt && (
        <label className="row">
          <input
            type="checkbox"
            checked={incremental}
            disabled={busy}
            onChange={(e) => selectIncremental(e.target.checked)}
          />{" "}
          Refresh recent orders only
        </label>
      )}
      <Issue
        error={post.error || q.error}
        retry={q.error ? q.refetch : undefined}
      />
      {q.data && (
        <>
          <div className="row">
            <Badge value={q.data.status} />
            <small>Job {q.data.jobId}</small>
          </div>
          {q.data.metrics && (
            <div aria-live="polite">
              <progress
                aria-label="Synchronization progress"
                value={q.data.metrics.progress}
                max={100}
              />
              <p>
                {q.data.metrics.stage} · {q.data.metrics.progress}%
              </p>
              <small>
                {q.data.metrics.fetched} records fetched ·{" "}
                {q.data.metrics.inserted} inserted · {q.data.metrics.updated}{" "}
                updated · {q.data.metrics.skipped} unchanged
              </small>
            </div>
          )}
          <div className="row">
            {Object.entries(q.data.counts).map(([k, v]) => (
              <span key={k}>
                {v} {k}
              </span>
            ))}
          </div>
          {q.data.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
          {q.data.error && <p role="alert">{q.data.error.message}</p>}
        </>
      )}
      <div className="row">
        <Button
          busy={busy}
          onClick={() => {
            start("");
            cache.removeQueries({ queryKey: [path] });
            post.mutate();
          }}
        >
          <RefreshCw />
          {job ? "Sync again" : "Start sync"}
        </Button>
        {inline && q.data?.status === "completed" && (
          <Button asChild variant="outline">
            <Link href={base + "/dashboard"}>Open workspace</Link>
          </Button>
        )}
      </div>
    </div>
  );
  return inline ? (
    content
  ) : (
    <>
      <Button variant="outline" onClick={() => set(true)}>
        <RefreshCw className={busy ? "animate-spin" : ""} />
        Sync data
      </Button>
      <Modal title="Synchronize data" open={open} close={() => set(false)}>
        {content}
      </Modal>
    </>
  );
}
export function Operations() {
  const { url, base } = useSpace(),
    router = useRouter(),
    toast = useToast(),
    cache = useQueryClient();
  const config = useApi<Integration>(url + "/integration"),
    prefs = useApi<Settings>(url + "/settings");
  const list = useApi<S["Page_RunSummary_"]>(
    url + "/runs?limit=1",
    config.data?.status === "active",
  );
  const last = list.data?.items[0];
  const submit = useMutation({
    mutationFn: () =>
      api<S["RunQueued"]>(url + "/runs", "POST", {
        horizonDays: prefs.data!.forecastHorizonDays,
      } satisfies S["RunRequest"]),
    onError: (e) => toast(readable(e)),
    onSuccess: (r) => {
      cache.invalidateQueries({ queryKey: [url + "/runs?limit=1"] });
      router.push(base + "/runs/" + encodeURIComponent(r.runId));
    },
  });
  if (config.data?.status !== "active")
    return (
      <Button asChild>
        <Link href={base + "/onboarding"}>Finish onboarding</Link>
      </Button>
    );
  return (
    <>
      <Sync />
      {last && pending(last.status) ? (
        <Button asChild>
          <Link href={base + "/runs/" + last.runId}>View progress</Link>
        </Button>
      ) : (
        <Button
          disabled={
            !prefs.data ||
            (!config.data.lastSyncAt &&
              (config.data.sourceMode !== "fixture" ||
                !config.data.counts?.products)) ||
            submit.isSuccess
          }
          busy={submit.isPending}
          onClick={() => submit.mutate()}
        >
          <Play />
          Run analysis
        </Button>
      )}
    </>
  );
}
