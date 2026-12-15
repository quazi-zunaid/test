import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";
const catalog = [
  {
    adapterType: "synthetic",
    displayName: "Synthetic Demo Commerce",
    available: true,
  },
  {
    adapterType: "kibo",
    displayName: "Kibo Commerce",
    available: false,
    reason: "Waiting for the verified Kibo adapter.",
  },
];
const fields = [
  {
    key: "historyYears",
    label: "History in years",
    type: "integer",
    min: 1,
    max: 3,
    required: true,
    default: 2,
  },
  {
    key: "productCount",
    label: "Product count",
    type: "integer",
    min: 1,
    max: 1000,
    required: true,
    default: 1,
  },
  { key: "seed", label: "Random seed", type: "integer", required: false },
];
const sample = (name) =>
  JSON.parse(
    readFileSync(
      resolve(
        process.env.CONTRACTS_DIR || "../contracts/fixtures",
        name + ".json",
      ),
      "utf8",
    ),
  );
function summary(c) {
  const {
    clientId,
    name,
    status,
    adapterType,
    integrationStatus,
    lastSyncAt,
    lastAnalysisAt,
    createdAt,
  } = c;
  return {
    clientId,
    name,
    status,
    adapterType,
    integrationStatus,
    lastSyncAt,
    lastAnalysisAt,
    createdAt,
  };
}
function config(c) {
  const {
    clientId,
    adapterType,
    configRevision,
    validatedRevision,
    config,
    lastSyncAt,
  } = c;
  return {
    clientId,
    adapterType,
    status: c.integrationStatus,
    sourceMode: "fixture",
    configRevision,
    validatedRevision,
    config,
    secretConfigured: {},
    lastSyncAt: lastSyncAt || null,
    counts: c.lastSyncAt ? sample("sync").counts : undefined,
    warnings: [],
  };
}
function settings(c) {
  const { region, currency, timezone, forecastHorizonDays } = c;
  return {
    region,
    currency,
    timezone,
    forecastHorizonDays,
    analysisFrequency: "manual",
  };
}
async function backend(path, method = "GET", data) {
  const response = await fetch(
    (process.env.ANALYSIS_API_URL || "http://127.0.0.1:8000") + path,
    {
      method,
      headers: { "Content-Type": "application/json" },
      body: data ? JSON.stringify(data) : undefined,
      redirect: "error",
      signal: AbortSignal.timeout(60000),
    },
  );
  return { data: await response.json(), status: response.status };
}
export async function portal({
  db,
  user,
  path,
  method,
  body,
  url,
  send,
  save,
  fail,
  rate,
  revoke,
  account,
  tenant,
  email,
}) {
  const get = method === "GET",
    post = method === "POST",
    patch = method === "PATCH";
  const [, area, id, ...parts] = path.split("/");
  const route = parts.join("/");
  const bad = () => fail(422, "INPUT"),
    deny = () => fail(403, "FORBIDDEN"),
    missing = () => fail(404, "NOT_FOUND"),
    conflict = () => fail(409, "STALE");
  const member = (c) =>
    c.status !== "disabled" &&
    user.memberships.some((m) => m.clientId === c.clientId);
  const clients = db.clients;
  if (get && path === "/health") {
    const r = await backend(path);
    return send(r.data, r.status);
  }
  if (get && path === "/adapters") return send({ items: catalog });
  if (get && path === "/adapters/synthetic/schema")
    return send({ ...catalog[0], schemaVersion: 1, fields });
  if (area === "admin") {
    if (user.platformRole !== "platform_admin") deny();
    if (get && path === "/admin/dashboard") {
      const totals = await backend("/clients/demo-commerce/runs?limit=1").catch(
        () => null,
      );
      return send({
        totalClients: clients.length,
        activeClients: clients.filter((c) => c.status === "active").length,
        connectedIntegrations: clients.filter(
          (c) => c.integrationStatus === "active",
        ).length,
        analysisRuns:
          totals?.status === 200
            ? totals.data.total +
              clients.reduce((n, c) => n + (c.runs?.length || 0), 0)
            : null,
      });
    }
    if (id !== "clients") missing();
    if (!route && get)
      return send({
        items: clients.map((c) => ({ ...summary(c), region: c.region })),
        nextCursor: null,
      });
    if (!route && post) {
      if (
        !/^[a-z0-9][a-z0-9-]{1,62}$/.test(body.clientId || "") ||
        !body.name?.trim() ||
        !catalog.some(
          (a) => a.available && a.adapterType === body.adapterType,
        ) ||
        !body.region ||
        !body.timezone ||
        !body.currency
      )
        bad();
      if (clients.some((c) => c.clientId === body.clientId))
        fail(409, "DUPLICATE");
      const c = tenant(body);
      c.createdAt = new Date().toISOString();
      clients.unshift(c);
      save();
      return send(summary(c), 201);
    }
    const client = clients.find((c) => c.clientId === parts[0]);
    if (!client) missing();
    if (post && parts[1] === "users") {
      if (db.users.some((u) => u.email === email)) fail(409, "DUPLICATE");
      if (
        !email.includes("@") ||
        typeof body.temporaryPassword !== "string" ||
        body.temporaryPassword.length < 10
      )
        bad();
      const u = account(email, body.temporaryPassword, client.clientId);
      db.users.push(u);
      save();
      return send(
        { userId: u.userId, ...u.memberships[0], mustChangePassword: true },
        201,
      );
    }
    if (patch && parts.length === 1) {
      if (!["disabled", "active"].includes(body.status)) bad();
      if (body.status === "active" && client.status !== "disabled") conflict();
      client.status =
        body.status === "disabled"
          ? "disabled"
          : client.integrationStatus === "active"
            ? "active"
            : "draft";
      for (const u of db.users)
        if (u.memberships.some((m) => m.clientId === client.clientId))
          revoke(u);
      save();
    }
    if ((get || patch) && parts.length === 1)
      return send({ ...summary(client), ...settings(client) });
    missing();
  }
  if (area !== "clients") missing();
  if (get && !id) {
    const items = clients
      .filter(member)
      .map((c) => ({
        id: c.clientId,
        name: c.name,
        adapterType: c.adapterType,
        region: c.region,
        currency: c.currency,
        timezone: c.timezone,
        sourceMode: "fixture",
        integrationStatus:
          c.integrationStatus === "active" ? "ready" : "not_configured",
        lastSyncAt: c.lastSyncAt || null,
      }));
    return send({ items, total: items.length, limit: 50, offset: 0 });
  }
  const c = clients.find((t) => t.clientId === id);
  if (!c || !member(c)) deny();
  const seeded = id === "demo-commerce";
  if (route === "settings") {
    if (patch) {
      if (
        !Number.isInteger(body.forecastHorizonDays) ||
        body.forecastHorizonDays < 1 ||
        body.forecastHorizonDays > 180 ||
        body.analysisFrequency !== "manual"
      )
        bad();
      c.forecastHorizonDays = body.forecastHorizonDays;
      save();
    } else if (!get) missing();
    return send(settings(c));
  }
  if (route === "integration" && get) {
    const current = config(c);
    if (seeded) {
      const r = await backend(path);
      if (r.status !== 200) return send(r.data, r.status);
      return send({
        ...r.data,
        ...current,
        counts: r.data.counts,
        warnings: r.data.warnings,
      });
    }
    return send(current);
  }
  if (route === "integration" && method === "PUT") {
    if (body.expectedRevision !== c.configRevision) conflict();
    if (
      body.adapterType !== "synthetic" ||
      !body.config ||
      Object.keys(body.secrets || {}).length ||
      Object.keys(body.config).some((k) => !fields.some((f) => f.key === k))
    )
      bad();
    for (const f of fields) {
      const value = body.config[f.key];
      if (!f.required && value === undefined) continue;
      if (!Number.isSafeInteger(value) || value < f.min || value > f.max) bad();
    }
    Object.assign(c, {
      config: body.config,
      configRevision: c.configRevision + 1,
      validatedRevision: null,
      status: "draft",
      integrationStatus: "configured",
      lastSyncAt: null,
      sync: null,
    });
    save();
    return send(config(c));
  }
  if (post && route.startsWith("integration/")) {
    if (
      body.configRevision !== c.configRevision ||
      !c.configRevision ||
      c.adapterType !== "synthetic"
    )
      conflict();
    if (route === "integration/validate") {
      rate("validate:" + id, 15);
      const checks = [
        { name: "authentication", status: "not_applicable" },
        ...["products", "orders", "inventory"].map((name) => ({
          name,
          status: "passed",
          sampleCount: sample(name).items.length,
        })),
      ];
      c.validatedRevision = c.configRevision;
      c.integrationStatus = "validated";
      save();
      return send({
        clientId: id,
        configRevision: c.configRevision,
        status: "validated",
        checks,
        canActivate: true,
      });
    }
    if (route === "integration/activate") {
      if (
        c.validatedRevision !== c.configRevision ||
        c.integrationStatus !== "validated"
      )
        conflict();
      c.status = c.integrationStatus = "active";
      save();
      return send({
        clientId: id,
        status: c.status,
        configRevision: c.configRevision,
      });
    }
  }
  if (c.integrationStatus !== "active") deny();
  if (post && route === "runs" && !seeded && !c.lastSyncAt) conflict();
  if (seeded) {
    if (
      !/^(products|inventory|orders|events|dashboard|recommendations|runs|scheduler|sync|chat)(\/|$)/.test(
        route,
      )
    )
      missing();
    if (post && !["runs", "sync", "chat"].includes(route)) missing();
    if (!get && !post) missing();
    if (
      route === "chat" &&
      Object.keys(body).some((k) => !["question", "runId"].includes(k))
    )
      bad();
    const result = await backend(
      path + url.search,
      method,
      post ? body : undefined,
    );
    if (
      result.status === 200 &&
      route.startsWith("sync/") &&
      result.data.status === "completed" &&
      c.sync !== result.data.jobId
    ) {
      c.sync = result.data.jobId;
      c.lastSyncAt = new Date().toISOString();
      save();
    }
    if (
      result.status === 200 &&
      parts[0] === "runs" &&
      parts.length === 2 &&
      result.data.endedAt
    ) {
      c.lastAnalysisAt = result.data.endedAt;
      save();
    }
    return send(result.data, result.status);
  }
  // Newly provisioned tenants replay canonical files only. Never alias another tenant's backend.
  const scoped = (name, runId) =>
    JSON.parse(JSON.stringify(sample(name)), (k, v) =>
      k === "clientId" ? id : k === "runId" && runId ? runId : v,
    );
  if (post && route === "sync") {
    c.sync = randomUUID();
    c.lastSyncAt = new Date().toISOString();
    save();
    return send({ ...scoped("sync-queued"), jobId: c.sync }, 202);
  }
  if (get && c.sync && route === "sync/" + c.sync)
    return send({ ...scoped("sync"), jobId: c.sync });
  if (post && route === "runs") {
    const runId = "replay-" + randomUUID();
    c.runs = [runId, ...(c.runs || [])];
    c.lastAnalysisAt = new Date().toISOString();
    save();
    return send(scoped("run-queued", runId), 202);
  }
  const requested = body.runId || url.searchParams.get("runId");
  if (requested && !c.runs?.includes(requested)) missing();
  const runId = requested || c.runs?.[0];
  if (get && route === "runs") {
    const all = (c.runs || []).map((key) => scoped("runs", key).items[0]);
    const offset = Number(url.searchParams.get("offset") || 0),
      limit = Number(url.searchParams.get("limit") || 50);
    return send({
      items: all.slice(offset, offset + limit),
      total: all.length,
      offset,
      limit,
    });
  }
  if (
    get &&
    parts[0] === "runs" &&
    parts.length === 2 &&
    c.runs?.includes(parts[1])
  )
    return send(scoped("run", parts[1]));
  if (get && route === "dashboard")
    return send(
      runId
        ? scoped("dashboard", runId)
        : {
            clientId: id,
            sourceMode: "fixture",
            asOf: null,
            stale: false,
            summary: "Run a simulation to see results.",
            kpis: null,
            coverage: c.lastSyncAt
              ? sample("sync").counts
              : { products: 0, inventory: 0, orders: 0 },
            runId: null,
            nextScheduledRunAt: null,
          },
    );
  if (
    get &&
    ["products", "inventory", "orders", "events", "recommendations"].includes(
      route,
    )
  )
    return send(
      (["events", "recommendations"].includes(route) ? runId : c.lastSyncAt)
        ? scoped(route, runId)
        : { items: [], limit: 50, total: 0, offset: 0 },
    );
  if (get && runId && route === "recommendations/LED-001")
    return send(scoped("detail", runId));
  if (get && route === "scheduler")
    return send({ ...sample("scheduler"), timezone: c.timezone });
  if (post && runId && route === "chat") return send(scoped("chat", runId));
  missing();
}
