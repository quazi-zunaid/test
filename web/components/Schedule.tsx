"use client";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, pending } from "../lib/api";
import type { S } from "../lib/contracts";
import { useSpace } from "./Shell";
import {
  Badge,
  Button,
  Info,
  Issue,
  Loading,
  Panel,
  stamp,
  useToast,
} from "./ui";

export function Schedule() {
  const { url, base } = useSpace(),
    cache = useQueryClient(),
    toast = useToast();
  const path = url + "/scheduler";
  const status = useQuery({
    queryKey: [path],
    queryFn: ({ signal }) =>
      api<S["Scheduler"]>(path, "GET", undefined, signal),
    refetchInterval: (q) => (q.state.data?.enabled ? 4000 : false),
  });
  const change = useMutation({
    mutationFn: (patch: S["UpdatePreferences"]) =>
      api(url + "/settings", "PATCH", patch),
    onSuccess: async (_, patch) => {
      await cache.invalidateQueries({
        predicate: (q) => String(q.queryKey[0]).startsWith(url + "/"),
      });
      toast(
        patch.requestScheduledRun
          ? "Scheduled check requested"
          : "Schedule saved",
      );
    },
  });
  const data = status.data;
  if (status.error)
    return <Issue error={status.error} retry={status.refetch} />;
  if (!data) return <Loading />;
  if (data.frequency == null)
    return (
      <Panel title="Automatic analysis">
        Create a new client to enable scheduling. Replay workspaces use manual
        analysis.
      </Panel>
    );
  const busy = change.isPending || pending(data.status ?? undefined);
  return (
    <Panel
      title="Automatic analysis"
      action={<Badge value={data.enabled ? "Daily" : "Disabled"} />}
    >
      <div className="grid2">
        <form
          key={[
            data.frequency,
            data.executionTime,
            data.timezone,
            data.syncBeforeAnalysis,
          ].join()}
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            change.mutate({
              requestScheduledRun: false,
              analysisFrequency: form.has("daily") ? "daily" : "manual",
              executionTime: String(form.get("clock")),
              timezone: String(form.get("timezone")),
              syncBeforeAnalysis: form.has("sync"),
            });
          }}
        >
          <div className="fields">
            <label className="row">
              <input
                type="checkbox"
                name="daily"
                defaultChecked={data.enabled}
              />
              Enable daily analysis
            </label>
            <label>
              Local execution time
              <input
                type="time"
                required
                name="clock"
                defaultValue={data.executionTime || "07:00"}
              />
            </label>
            <label>
              Tenant timezone
              <input
                required
                name="timezone"
                list="tenant-zones"
                defaultValue={data.timezone}
              />
            </label>
            <datalist id="tenant-zones">
              {Intl.supportedValuesOf("timeZone").map((t) => (
                <option key={t} value={t} />
              ))}
            </datalist>
            <label className="row">
              <input
                type="checkbox"
                name="sync"
                defaultChecked={data.syncBeforeAnalysis}
              />
              Sync before analysis
            </label>
          </div>
          <p className="fine">
            This timezone also determines sales dates. Skipping sync uses the
            last saved data and marks the analysis partial.
          </p>
          {!data.serviceEnabled && (
            <p className="note">
              Scheduler service disabled. Saved schedules will wait until it is
              enabled.
            </p>
          )}
          <Issue error={change.error} />
          <div className="row mt-4">
            <Button disabled={busy}>Save schedule</Button>
            {data.demoAllowed && data.enabled && (
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => change.mutate({ requestScheduledRun: true })}
              >
                Run scheduled check now
              </Button>
            )}
          </div>
        </form>
        <div>
          <Info
            rows={[
              [
                "Schedule",
                data.enabled
                  ? "Daily at " + data.executionTime + " in " + data.timezone
                  : "Manual only",
              ],
              ["Latest scheduled status", data.status || "No executions"],
              ["Last execution", stamp(data.lastRunAt)],
              [
                "Next execution",
                data.enabled ? stamp(data.nextRunAt) : "Disabled",
              ],
              ["Last scheduled success", stamp(data.lastSuccessAt)],
              ["Last sync", stamp(data.lastSyncAt)],
              ["Last failure or warning", data.lastFailure || "None"],
            ]}
          />
          <div className="row mt-4">
            {data.runId && (
              <Link href={base + "/runs/" + encodeURIComponent(data.runId)}>
                Latest scheduled analysis
              </Link>
            )}
            <Link href={base + "/runs"}>Analysis history</Link>
          </div>
        </div>
      </div>
    </Panel>
  );
}

export function Changes({ report }: { report: S["Analysis"] }) {
  const d = report.changes;
  if (!d) return null;
  if (d.reason) return <p className="note">{d.reason}</p>;
  return (
    <Panel title="Changes since previous analysis">
      <Info
        rows={[
          ["New risks", d.newRisks?.join(", ") || "None"],
          ["New critical shortages", d.newCritical?.join(", ") || "None"],
          ["Resolved risks", d.resolved?.join(", ") || "None"],
          [
            "Gross exposure change",
            d.exposureDelta != null
              ? report.currency + " " + d.exposureDelta
              : "Unavailable",
          ],
        ]}
      />
      {(["restock", "deadlines"] as const).map((k) => (
        <details key={k}>
          <summary>
            {k === "restock" ? "Replenishment changes" : "Deadline changes"} (
            {d[k]?.length ?? 0})
          </summary>
          {d[k]?.map((v) => (
            <p key={v.sku}>
              {v.sku} / {v.from ?? "Unavailable"} to {v.to ?? "Unavailable"}
            </p>
          ))}
        </details>
      ))}
    </Panel>
  );
}
