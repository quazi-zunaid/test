"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import {
  Boxes,
  Check,
  ChevronRight,
  Cloud,
  KeyRound,
  Plug,
  ShieldCheck,
} from "lucide-react";
import { api, ApiError, useApi } from "../lib/api";
import type {
  S,
  Adapter,
  Descriptor,
  Settings,
  Integration,
  Validation,
} from "../lib/contracts";
import { useSpace } from "./Shell";
import {
  Badge,
  Button,
  Head,
  Info,
  Issue,
  Loading,
  Panel,
  stamp,
  useToast,
} from "./ui";
import { Sync } from "./Operations";
const steps = [
  "Business",
  "Platform",
  "Configuration",
  "Validation",
  "Preferences",
  "Activation",
];
function Preferences({ data, after }: { data: Settings; after?: () => void }) {
  const { url } = useSpace(),
    cache = useQueryClient(),
    toast = useToast();
  const {
    register,
    handleSubmit,
    formState: { isSubmitting },
  } = useForm({
    defaultValues: {
      forecastHorizonDays: data.forecastHorizonDays,
      analysisFrequency: data.analysisFrequency,
    },
  });
  const [error, set] = useState<unknown>();
  return (
    <form
      onSubmit={handleSubmit(async (values) => {
        try {
          const saved = await api<Settings>(url + "/settings", "PATCH", values);
          cache.setQueryData([url + "/settings"], saved);
          toast("Preferences saved");
          after?.();
        } catch (e) {
          set(e);
        }
      })}
    >
      <div className="fields">
        <label>
          Forecast horizon (days)
          <input
            type="number"
            min={1}
            max={180}
            required
            {...register("forecastHorizonDays", { valueAsNumber: true })}
          />
        </label>
        <label>
          Analysis frequency
          <select {...register("analysisFrequency")}>
            <option value="manual">Manual</option>
          </select>
        </label>
      </div>
      <p className="fine">
        Automatic scheduling, safety stock, lead time and event categories are
        not configurable on this service.
      </p>
      <Issue error={error} />
      <div>
        <Button busy={isSubmitting}>
          {after ? "Save and review" : "Save settings"}
        </Button>
      </div>
    </form>
  );
}
function Profile({ data }: { data: Settings }) {
  return (
    <Info
      rows={[
        ["Operating region", data.region],
        ["Time zone", data.timezone],
        ["Currency", data.currency],
      ]}
    />
  );
}
function Fields({
  schema,
  initial,
  save,
}: {
  schema: Descriptor;
  initial: Integration;
  save: (
    config: Integration["config"],
    secrets: Record<string, string | null>,
  ) => Promise<void>;
}) {
  const [busy, set] = useState(false);
  return (
    <form
      autoComplete="off"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = e.currentTarget,
          values = new FormData(form);
        const config: Integration["config"] = {},
          secrets: Record<string, string | null> = {};
        for (const f of schema.fields) {
          const raw = String(values.get(f.key) ?? "");
          if (f.secret || f.type === "password") {
            if (values.has("clear:" + f.key)) secrets[f.key] = null;
            else if (raw) secrets[f.key] = raw;
            continue;
          }
          if (f.type === "boolean") config[f.key] = values.has(f.key);
          else if (raw !== "")
            config[f.key] = ["integer", "number"].includes(f.type)
              ? Number(raw)
              : raw;
        }
        set(true);
        try {
          await save(config, secrets);
        } finally {
          form
            .querySelectorAll<HTMLInputElement>("input[type=password]")
            .forEach((el) => (el.value = ""));
          set(false);
        }
      }}
    >
      {initial.status === "active" && (
        <p className="note">
          Saving changes pauses access until you validate and activate this
          revision again.
        </p>
      )}
      <div className="fields">
        {schema.fields.map((f) => {
          const secret = f.secret || f.type === "password",
            stored =
              initial.adapterType === schema.adapterType &&
              initial.secretConfigured[f.key];
          const value = secret
            ? ""
            : ((initial.adapterType === schema.adapterType
                ? initial.config[f.key]
                : undefined) ?? f.default);
          const attrs = {
            name: f.key,
            required: !!f.required && !stored && f.type !== "boolean",
          };
          return (
            <div key={f.key}>
              <label>
                {f.label}
                {f.required ? " *" : " (optional)"}
                {secret ? (
                  <input
                    type="password"
                    {...attrs}
                    placeholder={
                      stored ? "Stored · leave blank to retain" : "Enter secret"
                    }
                    autoComplete="new-password"
                  />
                ) : f.type === "boolean" ? (
                  <input
                    type="checkbox"
                    {...attrs}
                    defaultChecked={value === true}
                  />
                ) : f.type === "select" ? (
                  <select {...attrs} defaultValue={String(value ?? "")}>
                    <option value="">Choose…</option>
                    {f.options?.map((o) =>
                      typeof o === "string" ? (
                        <option key={o}>{o}</option>
                      ) : (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ),
                    )}
                  </select>
                ) : (
                  <input
                    {...attrs}
                    defaultValue={String(value ?? "")}
                    type={
                      f.type === "url"
                        ? "url"
                        : ["integer", "number"].includes(f.type)
                          ? "number"
                          : "text"
                    }
                    step={f.type === "number" ? "any" : 1}
                    min={f.min ?? f.minimum}
                    max={f.max ?? f.maximum}
                  />
                )}
              </label>
              {secret && stored && (
                <label className="row mt-2">
                  <input type="checkbox" name={"clear:" + f.key} />
                  Clear stored secret
                </label>
              )}
            </div>
          );
        })}
      </div>
      <div>
        <Button busy={busy}>
          Save configuration <ChevronRight />
        </Button>
      </div>
    </form>
  );
}
function Wizard({
  integration,
  settings,
  adapters,
  company,
  edit,
}: {
  integration: Integration;
  settings: Settings;
  adapters: Adapter[];
  company: string;
  edit: boolean;
}) {
  const { url, fixture, base } = useSpace(),
    cache = useQueryClient(),
    toast = useToast();
  const [step, go] = useState(
    edit
      ? 2
      : integration.status === "active"
        ? 6
        : integration.configRevision
          ? 3
          : 0,
  );
  const [type, select] = useState(integration.adapterType || "");
  const [validation, record] = useState<Validation>(),
    [error, issue] = useState<unknown>(),
    [busy, wait] = useState(false);
  const selected = adapters.find((a) => a.adapterType === type);
  const schema = useApi<Descriptor>(
    "/adapters/" + encodeURIComponent(type) + "/schema",
    step === 2 && !!selected?.available,
  );
  const path = url + "/integration",
    current = integration.configRevision;
  const ready =
    !busy &&
    validation?.canActivate &&
    validation.status === "validated" &&
    !validation.checks.some((c) => c.status === "failed") &&
    validation.configRevision === current &&
    integration.validatedRevision === current;
  async function send(action: string, data: unknown) {
    wait(true);
    issue(null);
    if (action === "validate") record(undefined);
    try {
      if (action === "validate") {
        const check = await api<Validation>(path + "/validate", "POST", {
          configRevision: current,
        });
        record(check);
      } else if (action === "activate") {
        if (!ready) return;
        await api(path + "/activate", "POST", { configRevision: current });
        toast("Integration activated");
        go(6);
      } else {
        await api(path, "PUT", data);
        record(undefined);
        go(3);
      }
      await cache.invalidateQueries({ queryKey: [path] });
      await cache.invalidateQueries({ queryKey: ["/clients"] });
    } catch (e) {
      issue(e);
      record(undefined);
      if (e instanceof ApiError && e.status === 409) {
        await cache.invalidateQueries({ queryKey: [path] });
        go(2);
      }
    } finally {
      wait(false);
    }
  }
  const next = (
    <div>
      <Button
        onClick={() => go(step + 1)}
        disabled={step === 1 && !selected?.available}
      >
        Continue <ChevronRight />
      </Button>
    </div>
  );
  return (
    <>
      <Head
        title={step === 6 ? "Integration activated" : "Set up your workspace"}
        subtitle={
          company +
          " · " +
          (step === 6
            ? "Sync your catalog to start."
            : "Step " + (step + 1) + " of 6")
        }
      />
      <div className="wizard">
        <Panel>
          <ol>
            {steps.map((name, i) => (
              <li
                className={i === step ? "current" : i < step ? "complete" : ""}
                key={name}
              >
                <span>{i < step ? <Check /> : i + 1}</span>
                {name}
              </li>
            ))}
          </ol>
        </Panel>
        <Panel
          title={
            [
              "Business information",
              "Select a commerce platform",
              "Configure " + (selected?.displayName || "integration"),
              "Validate connection",
              "Intelligence preferences",
              "Review and activate",
              "Initial synchronization",
            ][step]
          }
        >
          <div className="stack">
            <Issue error={error} />
            {step === 0 && (
              <>
                <p>
                  Confirm the account provisioned by your platform
                  administrator.
                </p>
                <Profile data={settings} />
                {next}
              </>
            )}
            {step === 1 && (
              <>
                {adapters.map((a) => (
                  <button
                    key={a.adapterType}
                    className="option"
                    aria-pressed={type === a.adapterType}
                    disabled={
                      !a.available ||
                      (!!integration.counts?.products &&
                        integration.adapterType !== a.adapterType)
                    }
                    onClick={() => select(a.adapterType)}
                  >
                    <i className="tile">
                      {a.adapterType === "synthetic" ? <Boxes /> : <Cloud />}
                    </i>
                    <span>
                      <strong>{a.displayName}</strong>
                      <small>
                        {a.reason ||
                          (a.available
                            ? "Available for connection"
                            : "Unavailable")}
                      </small>
                    </span>
                    {type === a.adapterType && <Check />}
                  </button>
                ))}
                {next}
              </>
            )}
            {step === 2 && (
              <>
                {fixture && (
                  <div className="note">
                    Development fixtures store these preferences. The replay
                    contains one sample SKU regardless of the requested dataset
                    size.
                  </div>
                )}
                {!selected?.available ? (
                  <p>Choose an available adapter first.</p>
                ) : schema.isPending ? (
                  <Loading />
                ) : schema.error ? (
                  <Issue error={schema.error} retry={schema.refetch} />
                ) : (
                  <Fields
                    key={current + type}
                    schema={schema.data}
                    initial={integration}
                    save={(config, secrets) =>
                      send("save", {
                        adapterType: type,
                        config,
                        secrets,
                        expectedRevision: current,
                      })
                    }
                  />
                )}
              </>
            )}
            {step === 3 && (
              <>
                <p>
                  Check read access for configuration revision {current}.
                  Changes require a new validation.
                </p>
                {validation?.checks.map((c) => (
                  <div className="between check" key={c.name}>
                    <span className="capitalize">
                      {c.name.replaceAll("_", " ")}{" "}
                      {c.sampleCount != null && (
                        <small>
                          · {c.sampleCount} sample{" "}
                          {c.sampleCount === 1 ? "record" : "records"}
                        </small>
                      )}
                    </span>
                    <Badge value={c.status} />
                    {c.sampleCount === 0 && (
                      <p>Access confirmed. More data is needed for analysis.</p>
                    )}
                    {c.status === "failed" && (
                      <p>Check credentials and read permissions, then retry.</p>
                    )}
                  </div>
                ))}
                <div className="row">
                  <Button
                    variant={ready ? "outline" : "primary"}
                    busy={busy}
                    disabled={!selected?.available}
                    onClick={() => send("validate", {})}
                  >
                    <ShieldCheck />
                    {validation ? "Retry validation" : "Validate connection"}
                  </Button>
                  {ready && next}
                </div>
              </>
            )}
            {step === 4 && <Preferences data={settings} after={() => go(5)} />}
            {step === 5 && (
              <>
                <Info
                  rows={[
                    ["Company", company],
                    ["Commerce platform", selected?.displayName],
                    ["Configuration revision", current],
                    ["Validation", ready ? "Passed" : "Required"],
                    [
                      "Forecast horizon",
                      settings.forecastHorizonDays + " days",
                    ],
                    ["Frequency", settings.analysisFrequency],
                    ["Administrator", "Signed in"],
                  ]}
                />
                <p className="fine">
                  Activation enables synchronization. No purchases will be
                  placed.
                </p>
                <div>
                  <Button
                    busy={busy}
                    disabled={!ready}
                    onClick={() => send("activate", {})}
                  >
                    Activate integration
                  </Button>
                </div>
              </>
            )}
            {step === 6 && (
              <>
                <Sync inline />
                <Link href={base + "/dashboard"}>Go to overview →</Link>
              </>
            )}
            {step > 0 && step < 6 && (
              <div>
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() => {
                    issue(null);
                    go(step - 1);
                  }}
                >
                  ← Back
                </Button>
              </div>
            )}
          </div>
        </Panel>
      </div>
    </>
  );
}
export function Setup({
  page,
  edit = false,
}: {
  page: string;
  edit?: boolean;
}) {
  const { url, base, id } = useSpace(),
    s = useApi<Settings>(url + "/settings"),
    i = useApi<Integration>(url + "/integration"),
    a = useApi<{ items: Adapter[] }>("/adapters"),
    clients = useApi<S["Page_Client_"]>("/clients");
  if (s.error || i.error || a.error)
    return (
      <Issue
        error={s.error || i.error || a.error}
        retry={() => {
          s.refetch();
          i.refetch();
          a.refetch();
        }}
      />
    );
  if (!s.data || !a.data || !i.data) return <Loading />;
  const current = i.data,
    company = clients.data?.items.find((c) => c.id === id)?.name || id;
  if (page === "onboarding")
    return (
      <Wizard
        settings={s.data}
        integration={current}
        adapters={a.data.items}
        company={company}
        edit={edit}
      />
    );
  if (page === "settings")
    return (
      <>
        <Head title="Settings" subtitle={company} />
        <div className="grid2">
          <Panel title="Business profile">
            <Profile data={s.data} />
          </Panel>
          <Panel title="Analysis preferences">
            <Preferences data={s.data} />
          </Panel>
        </div>
      </>
    );
  return (
    <>
      <Head
        title="Integrations"
        subtitle="Connection settings and catalog readiness."
      >
        {current.status === "active" && <Sync />}
      </Head>
      <div className="grid2">
        <Panel title="Commerce connection" action={<Plug />}>
          <Info
            rows={[
              ["Adapter", current.adapterType],
              ["Status", <Badge key="status" value={current.status} />],
              ["Revision", current.configRevision],
              ["Validated revision", current.validatedRevision],
              ...Object.entries(current.secretConfigured).map(
                ([k, v]): [string, string] => [
                  k,
                  v ? "Configured" : "Not configured",
                ],
              ),
            ]}
          />
          <Button className="mt-5" asChild>
            <Link
              href={
                base +
                "/onboarding" +
                (current.status === "active" ? "?edit=1" : "")
              }
            >
              <KeyRound />
              {current.status === "active"
                ? "Edit and revalidate"
                : "Resume onboarding"}
            </Link>
          </Button>
        </Panel>
        <Panel title="Synchronization">
          <Info
            rows={[
              ["Last sync", stamp(current.lastSyncAt)],
              ["Products", current.counts?.products],
              ["Orders", current.counts?.orders],
              ["Inventory records", current.counts?.inventory],
            ]}
          />
          <p className="fine">
            Only the latest sync is available. Start a sync to view its job
            details.
          </p>
        </Panel>
      </div>
    </>
  );
}
