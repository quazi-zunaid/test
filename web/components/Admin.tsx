"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  CheckCircle2,
  ChevronRight,
  Plug,
  Plus,
  UserPlus,
  Users,
  Boxes,
  ShieldCheck,
} from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, useApi } from "../lib/api";
import type { Tenant, Stats, Adapter, S } from "../lib/contracts";
import {
  Badge,
  Button,
  Head,
  Empty,
  Info,
  Issue,
  Loading,
  Metric,
  Modal,
  Panel,
  Password,
  date,
  stamp,
  useToast,
} from "./ui";
import { Filter, SearchBox, Table } from "./Table";
import { useSpace } from "./Shell";
const list = "/admin/clients";
function useTenants() {
  return useQuery({
    queryKey: [list],
    queryFn: async ({ signal }) => {
      const rows: Tenant[] = [];
      let cursor: string | null = null;
      do {
        const page: { items: Tenant[]; nextCursor?: string | null } = await api(
          list + (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
          "GET",
          undefined,
          signal,
        );
        rows.push(...page.items);
        cursor = page.nextCursor || null;
      } while (cursor);
      return rows;
    },
  });
}
export const useAdapters = () => useApi<{ items: Adapter[] }>("/adapters");
function Add() {
  return (
    <Button asChild>
      <Link href={list + "/new"}>
        <Plus />
        Onboard client
      </Link>
    </Button>
  );
}
function Name({ c }: { c: Tenant }) {
  return (
    <Link
      className="company"
      href={list + "/" + encodeURIComponent(c.clientId)}
    >
      <i className="tile">{c.name.slice(0, 2).toUpperCase()}</i>
      <span>
        {c.name}
        <small>{c.clientId}</small>
      </span>
    </Link>
  );
}
function Health() {
  const h = useApi<S["Health"]>("/health");
  return (
    <Panel
      title="Platform health"
      action={<Activity className="text-emerald-600" />}
    >
      <Issue error={h.error} retry={h.refetch} />
      {h.data ? (
        <Info
          rows={[
            ["API", <Badge key="api" value={h.data.status} />],
            ["Database", <Badge key="db" value={h.data.database} />],
            ["Analysis mode", <Badge key="mode" value={h.data.mode} />],
          ]}
        />
      ) : h.isPending ? (
        <Loading />
      ) : null}
    </Panel>
  );
}
function Overview() {
  const q = useTenants(),
    stats = useApi<Stats>("/admin/dashboard"),
    s = stats.data;
  if (q.isPending || stats.isPending) return <Loading />;
  if (!q.data || !s)
    return (
      <Issue
        error={q.error || stats.error}
        retry={() => {
          q.refetch();
          stats.refetch();
        }}
      />
    );
  const rows = q.data,
    group = (k: keyof Tenant, v: string) =>
      rows.filter((r) => r[k] === v).length;
  const newest = [...rows]
    .sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""))
    .slice(0, 5);
  return (
    <>
      <Head
        title="Platform overview"
        subtitle="Client lifecycle, integration readiness and system health."
      >
        <Add />
      </Head>
      <div className="metrics">
        <Metric
          icon={<Building2 />}
          title="Total clients"
          value={s.totalClients}
        />
        <Metric
          icon={<Users />}
          title="Active clients"
          tone="green"
          value={s.activeClients}
        />
        <Metric
          icon={<Plug />}
          title="Connected integrations"
          value={s.connectedIntegrations}
          tone="blue"
        />
        <Metric
          icon={<Activity />}
          title="Analysis runs"
          value={s.analysisRuns}
          tone="orange"
        />
      </div>
      <div className="wide-grid">
        <Panel
          title="Recent clients"
          action={<Link href={list}>View all →</Link>}
        >
          <Table
            rows={newest}
            rowKey={(r) => r.clientId}
            columns={[
              ["Company", (r) => <Name c={r} />],
              ["Adapter", (r) => <Badge value={r.adapterType} />],
              ["Status", (r) => <Badge value={r.status} />],
              ["Created", (r) => date(r.createdAt)],
            ]}
          />
        </Panel>
        <Panel title="Adapter distribution">
          {[...new Set(rows.map((c) => c.adapterType))].map((a) => (
            <div key={a} className="mb-5">
              <div className="between capitalize">
                <span>{a}</span>
                <strong>{group("adapterType", a)}</strong>
              </div>
              <progress value={group("adapterType", a)} max={rows.length} />
            </div>
          ))}
          <Info
            rows={[
              ["Unconfigured", group("integrationStatus", "unconfigured")],
              ["Failed", group("integrationStatus", "failed")],
            ]}
          />
        </Panel>
      </div>
      <div className="grid3">
        <Health />
        <Panel title="Recent syncs">
          {rows.some((c) => c.lastSyncAt) ? (
            <Info
              rows={rows
                .filter((c) => c.lastSyncAt)
                .sort((a, b) => b.lastSyncAt!.localeCompare(a.lastSyncAt!))
                .slice(0, 4)
                .map((c) => [c.name, stamp(c.lastSyncAt)])}
            />
          ) : (
            <Empty>No reported synchronization activity.</Empty>
          )}
        </Panel>
        <Panel title="Run outcomes">
          <Info
            rows={[
              ["Total runs", s.analysisRuns],
              ["Successful", s.successfulRuns],
              ["Failed", s.failedRuns],
            ]}
          />
        </Panel>
      </div>
    </>
  );
}
function Clients() {
  const q = useTenants();
  const [search, set] = useState(""),
    [status, filter] = useState(""),
    [adapter, platform] = useState("");
  const all = q.data || [],
    rows = all.filter(
      (c) =>
        (c.name + " " + c.clientId)
          .toLowerCase()
          .includes(search.toLowerCase()) &&
        (!status || status === c.status) &&
        (!adapter || adapter === c.adapterType),
    );
  return (
    <>
      <Head title="Clients" subtitle="Manage accounts and monitor activation.">
        <Add />
      </Head>
      <Panel>
        <div className="row filters">
          <SearchBox
            value={search}
            set={set}
            placeholder="Search company or client ID"
          />
          <Filter
            label="All statuses"
            value={status}
            set={filter}
            options={all.map((c) => c.status)}
          />
          <Filter
            label="All adapters"
            value={adapter}
            set={platform}
            options={all.map((c) => c.adapterType)}
          />
        </div>
        {q.isPending ? (
          <Loading />
        ) : q.error ? (
          <Issue error={q.error} retry={q.refetch} />
        ) : (
          <Table
            rows={rows}
            rowKey={(c) => c.clientId}
            columns={[
              ["Company / ID", (c) => <Name c={c} />, (c) => c.name],
              ["Account", (c) => <Badge value={c.status} />, (c) => c.status],
              ["Adapter", (c) => c.adapterType, (c) => c.adapterType],
              [
                "Integration",
                (c) => <Badge value={c.integrationStatus} />,
                (c) => c.integrationStatus,
              ],
              ["Region", (c) => c.region, (c) => c.region],
              ["Industry", (c) => c.industry],
              ["Last sync", (c) => stamp(c.lastSyncAt), (c) => c.lastSyncAt],
              [
                "Last analysis",
                (c) => stamp(c.lastAnalysisAt),
                (c) => c.lastAnalysisAt,
              ],
              ["Created", (c) => date(c.createdAt), (c) => c.createdAt],
              [
                "Actions",
                (c) => (
                  <Link href={list + "/" + encodeURIComponent(c.clientId)}>
                    Manage →
                  </Link>
                ),
              ],
            ]}
          />
        )}
      </Panel>
    </>
  );
}
const password = z.string().min(10, "Use at least 10 characters.");
const userSchema = z.object({
  email: z.email("Enter a valid email."),
  temporaryPassword: password,
});
const company = z.object({
  name: z.string().trim().min(2, "Enter the company name."),
  clientId: z
    .string()
    .regex(
      /^[a-z0-9][a-z0-9-]{1,62}$/,
      "Use lowercase letters, digits or hyphens.",
    ),
  region: z
    .string()
    .regex(
      /^[A-Z]{2}(-[A-Z0-9]{1,4})?$/,
      "Use a region code such as IN or US-NY.",
    ),
  timezone: z.string().refine((v) => {
    try {
      new Intl.DateTimeFormat("en", { timeZone: v });
      return true;
    } catch {
      return false;
    }
  }, "Choose a valid time zone."),
  currency: z.string().regex(/^[A-Z]{3}$/, "Use a currency code such as INR."),
  adapterType: z.string().min(1),
});
function Provision({ id }: { id: string }) {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof userSchema>>({
    resolver: zodResolver(userSchema),
  });
  const [created, set] = useState(""),
    [error, fail] = useState<unknown>();
  if (created)
    return (
      <div className="stack">
        <div className="notice">
          <CheckCircle2 />
          Account provisioned for {created}. The first login requires a password
          change.
        </div>
        <p>
          Share the temporary password privately. The client can now finish
          setup at <Link href="/login">client sign in</Link> after you sign out.
        </p>
        <div className="row">
          <Button asChild>
            <Link href={list}>Back to clients</Link>
          </Button>
          <Button variant="outline" onClick={() => set("")}>
            Add another user
          </Button>
        </div>
      </div>
    );
  return (
    <form
      noValidate
      onSubmit={handleSubmit(async (data) => {
        try {
          await api(
            list + "/" + encodeURIComponent(id) + "/users",
            "POST",
            data,
          );
          set(data.email);
          reset();
        } catch (e) {
          fail(e);
          reset({ email: data.email, temporaryPassword: "" });
        }
      })}
    >
      <label>
        Administrator email
        <input type="email" autoComplete="off" {...register("email")} />
        <small role="alert">{errors.email?.message}</small>
      </label>
      <Password
        label="Temporary password"
        autoComplete="new-password"
        error={errors.temporaryPassword?.message}
        {...register("temporaryPassword")}
      />
      <p className="fine">
        At least 10 characters. The password is never shown again.
      </p>
      <Issue error={error} />
      <Button busy={isSubmitting}>
        <UserPlus />
        Provision administrator
      </Button>
    </form>
  );
}
function NewClient() {
  const adapters = useAdapters(),
    router = useRouter(),
    cache = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof company>>({
    resolver: zodResolver(company),
    defaultValues: { region: "IN", currency: "INR", timezone: "Asia/Kolkata" },
  });
  const [error, set] = useState<unknown>();
  if (adapters.isPending) return <Loading />;
  return (
    <>
      <Head
        title="Onboard client"
        subtitle="Create a draft business, then provision its administrator."
      />
      <div className="wide-grid">
        <Panel title="1. Business information">
          <form
            noValidate
            onSubmit={handleSubmit(async (data) => {
              try {
                const c = await api<Tenant>(list, "POST", data);
                cache.invalidateQueries();
                router.replace(
                  list + "/" + encodeURIComponent(c.clientId) + "?provision=1",
                );
              } catch (e) {
                set(e);
              }
            })}
          >
            <div className="fields">
              {(
                [
                  ["name", "Company name"],
                  ["clientId", "Client ID"],
                  ["region", "Country / region code"],
                  ["currency", "Currency"],
                  ["timezone", "Time zone"],
                ] as const
              ).map(([key, label]) => (
                <label key={key}>
                  {label}
                  <input
                    {...register(key)}
                    list={key === "timezone" ? "zones" : undefined}
                  />
                  {errors[key] && (
                    <small role="alert">{errors[key].message}</small>
                  )}
                </label>
              ))}
              <datalist id="zones">
                {Intl.supportedValuesOf("timeZone").map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </datalist>
              <label>
                Commerce platform
                <select
                  defaultValue={
                    adapters.data?.items.find((a) => a.available)?.adapterType
                  }
                  {...register("adapterType")}
                >
                  {adapters.data?.items.map((a) => (
                    <option
                      key={a.adapterType}
                      disabled={!a.available}
                      value={a.adapterType}
                    >
                      {a.displayName}
                      {!a.available ? " · unavailable" : ""}
                    </option>
                  ))}
                </select>
                {errors.adapterType && (
                  <small role="alert">Choose a platform.</small>
                )}
              </label>
            </div>
            <Issue error={adapters.error || error} />
            <div className="row">
              <Button
                busy={isSubmitting}
                disabled={!adapters.data?.items.some((a) => a.available)}
              >
                Create draft <ChevronRight />
              </Button>
              <Button asChild variant="outline">
                <Link href={list}>Cancel</Link>
              </Button>
            </div>
          </form>
        </Panel>
        <Panel title="Next steps">
          <div className="stack">
            <p>
              2. Provision the client administrator with a temporary password.
            </p>
            <p>
              3. The administrator signs in, validates the connection and
              activates the workspace.
            </p>
            <p className="fine">
              Industry and administrator name aren’t part of the current
              creation contract.
            </p>
          </div>
        </Panel>
      </div>
    </>
  );
}
function Details({ id, provision }: { id: string; provision: boolean }) {
  const path = list + "/" + encodeURIComponent(id),
    q = useApi<Tenant>(path),
    cache = useQueryClient(),
    toast = useToast();
  const [tab, set] = useState(provision ? "Users" : "Overview"),
    [confirm, show] = useState(false);
  const change = useMutation({
    mutationFn: (status: string) => api(path, "PATCH", { status }),
    onSuccess: () => {
      cache.invalidateQueries();
      show(false);
      toast("Account updated");
    },
  });
  if (q.isPending) return <Loading />;
  if (!q.data) return <Issue error={q.error} retry={q.refetch} />;
  const c = q.data,
    disabled = c.status === "disabled",
    action = disabled ? "Enable" : "Disable";
  return (
    <>
      <Head
        title={c.name}
        subtitle={
          <>
            {c.clientId} · <Badge value={c.status} />
          </>
        }
      >
        <Button variant="outline" onClick={() => show(true)}>
          {action} client
        </Button>
      </Head>
      {provision && (
        <div className="notice">
          <CheckCircle2 />
          Draft saved. Provisioning can be retried here without recreating the
          business.
        </div>
      )}
      <div className="tabs">
        {[
          "Overview",
          "Integration",
          "Users",
          "Synchronization History",
          "Analysis History",
          "Settings",
        ].map((t) => (
          <button aria-pressed={tab === t} key={t} onClick={() => set(t)}>
            {t}
          </button>
        ))}
      </div>
      {tab === "Users" ? (
        <Panel className="narrow" title="Provision client administrator">
          <Provision id={id} />
        </Panel>
      ) : tab.includes("History") ? (
        <Panel title={tab}>
          <Info
            rows={[
              [
                "Latest reported activity",
                stamp(
                  tab.startsWith("Analysis") ? c.lastAnalysisAt : c.lastSyncAt,
                ),
              ],
            ]}
          />
          <Empty>
            Detailed history is available to authorized client members only.
          </Empty>
        </Panel>
      ) : (
        <div className="grid2">
          <Panel title="Business information">
            <Info
              rows={[
                ["Region", c.region],
                ["Industry", c.industry],
                ["Currency", c.currency],
                ["Time zone", c.timezone],
                ["Created", date(c.createdAt)],
              ]}
            />
          </Panel>
          <Panel title="Integration access">
            <Info
              rows={[
                ["Adapter", c.adapterType],
                [
                  "Connection",
                  <Badge key="connection" value={c.integrationStatus} />,
                ],
                ["Last sync", stamp(c.lastSyncAt)],
              ]}
            />
            <p className="fine">
              Client administrators manage configuration, validation and sync
              from their workspace. Business fields are read-only.
            </p>
          </Panel>
        </div>
      )}
      <Modal
        title={action + " " + c.name + "?"}
        open={confirm}
        close={() => show(false)}
      >
        <p>
          {disabled
            ? "Restore access for authorized users."
            : "This revokes client access and signs out its users."}
        </p>
        <Issue error={change.error} />
        <div className="row mt-6">
          <Button
            variant={disabled ? "primary" : "danger"}
            busy={change.isPending}
            onClick={() => change.mutate(disabled ? "active" : "disabled")}
          >
            {action} client
          </Button>
          <Button variant="outline" onClick={() => show(false)}>
            Cancel
          </Button>
        </div>
      </Modal>
    </>
  );
}
function Directory({ page }: { page: string }) {
  const registry = useAdapters(),
    stats = useApi<Stats>("/admin/dashboard"),
    { user, fixture } = useSpace(),
    platform = useApi<S["PlatformSettings"]>(
      "/admin/settings",
      !fixture && page === "settings",
    );
  if (page === "integrations")
    return (
      <>
        <Head
          title="Integrations"
          subtitle="Commerce adapters registered with this platform."
        />
        <Issue error={registry.error} retry={registry.refetch} />
        {registry.isPending ? (
          <Loading />
        ) : (
          <div className="grid2">
            {registry.data?.items.map((a) => (
              <Panel
                key={a.adapterType}
                title={a.displayName}
                action={
                  <Badge value={a.available ? "available" : "unavailable"} />
                }
              >
                <Boxes />
                <p>
                  {a.reason ||
                    (a.available
                      ? "Available during client onboarding."
                      : "Connection support is pending.")}
                </p>
              </Panel>
            ))}
          </div>
        )}
      </>
    );
  if (page === "runs")
    return (
      <>
        <Head title="Analysis runs" />
        <Issue error={stats.error} />
        <Panel title="Platform totals">
          <Info
            rows={[
              ["Total runs", stats.data?.analysisRuns],
              ["Successful", stats.data?.successfulRuns],
              ["Failed", stats.data?.failedRuns],
            ]}
          />
          <Empty>
            Execution details require workspace membership. Platform-wide run
            history is unavailable.
          </Empty>
        </Panel>
      </>
    );
  return (
    <>
      <Head title="Platform settings" />
      <div className="grid2">
        <Panel title="Administration" action={<ShieldCheck />}>
          <Info
            rows={[
              ["Account", user.email],
              ["Access", "Platform administrator"],
              [
                "Scheduler",
                platform.data
                  ? platform.data.schedulerEnabled
                    ? "Enabled"
                    : "Disabled"
                  : "Unavailable",
              ],
              [
                "AI provider mode",
                platform.data?.mode === "fixture"
                  ? "Offline"
                  : platform.data?.mode,
              ],
              ["Portal", fixture ? "Development fixtures" : "Backend API"],
            ]}
          />
        </Panel>
        <Health />
      </div>
    </>
  );
}
export function Admin({
  parts,
  provision,
}: {
  parts: string[];
  provision: boolean;
}) {
  const [page, id] = parts;
  return page === "dashboard" ? (
    <Overview />
  ) : page === "clients" ? (
    id === "new" ? (
      <NewClient />
    ) : id ? (
      <Details id={id} provision={provision} />
    ) : (
      <Clients />
    )
  ) : (
    <Directory page={page} />
  );
}
