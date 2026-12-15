// Development-only contract server. It never runs in the Next.js browser bundle.
import { createServer } from "node:http";
import {
  randomBytes,
  randomUUID,
  scryptSync,
  timingSafeEqual,
  createHash,
} from "node:crypto";
import { readFileSync, existsSync, writeFileSync, renameSync } from "node:fs";
import { resolve } from "node:path";
import { portal } from "./portal.mjs";

if (process.env.PORTAL_MODE !== "fixtures")
  throw Error("Set PORTAL_MODE=fixtures to start the local contract server.");
const origin = process.env.APP_ORIGIN || "http://localhost:3000";
const file = resolve(process.env.FIXTURE_STATE || ".portal-state.json");
const sessions = new Map(),
  rates = new Map();
const random = () => randomBytes(32).toString("hex");
const digest = (t) => createHash("sha256").update(t).digest("hex");
function password(value) {
  const salt = random();
  return { salt, hash: scryptSync(value, salt, 32).toString("hex") };
}
function account(email, pass, clientId) {
  return {
    userId: randomUUID(),
    email,
    platformRole: clientId ? null : "platform_admin",
    memberships: clientId ? [{ clientId, role: "client_admin" }] : [],
    mustChangePassword: Boolean(clientId),
    ...password(pass),
  };
}
function publicUser(user) {
  const { userId, email, platformRole, memberships, mustChangePassword } = user;
  return { userId, email, platformRole, memberships, mustChangePassword };
}
function tenant(
  { clientId, name, region, timezone, currency, adapterType },
  active = false,
) {
  return {
    clientId,
    name,
    region,
    timezone,
    currency,
    adapterType,
    status: active ? "active" : "draft",
    integrationStatus: active ? "active" : "unconfigured",
    forecastHorizonDays: 90,
    config: active ? { historyYears: 2, productCount: 1 } : {},
    configRevision: active ? 1 : 0,
    validatedRevision: active ? 1 : null,
  };
}
const db = existsSync(file)
  ? JSON.parse(readFileSync(file, "utf8"))
  : {
      users: [
        account("admin@example.test", "Demo-admin-42"),
        {
          ...account("owner@example.test", "Demo-owner-42", "demo-commerce"),
          mustChangePassword: false,
        },
      ],
      clients: [
        tenant(
          {
            clientId: "demo-commerce",
            name: "Demo Commerce",
            region: "IN",
            timezone: "Asia/Kolkata",
            currency: "INR",
            adapterType: "synthetic",
          },
          true,
        ),
        tenant({
          clientId: "kibo-demo",
          name: "Kibo Demo",
          region: "US",
          currency: "USD",
          timezone: "America/New_York",
          adapterType: "kibo",
        }),
      ],
    };
function save() {
  writeFileSync(file + ".tmp", JSON.stringify(db), { mode: 0o600 });
  renameSync(file + ".tmp", file);
}
function fail(status, code) {
  throw Object.assign(Error(code), { status, code });
}
function rate(key, limit) {
  const recent = (rates.get(key) || []).filter((t) => Date.now() - t < 60000);
  if (recent.length >= limit) fail(429, "RATE_LIMIT");
  rates.set(key, [...recent, Date.now()]);
}
function revoke(user) {
  for (const [key, session] of sessions)
    if (session.user === user) sessions.delete(key);
}
const server = createServer(async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("Content-Type", "application/json");
  function send(value, status = 200) {
    res.writeHead(status);
    res.end(JSON.stringify(value));
  }
  try {
    const method = req.method;
    const url = new URL(req.url, origin),
      path = url.pathname;
    const key = digest(
      req.headers.cookie?.match(/(?:^|; *)ss_demo=([a-f0-9]+)/)?.[1] || "",
    );
    let session = sessions.get(key);
    if (session?.expires < Date.now()) {
      sessions.delete(key);
      session = undefined;
    }
    function rotate(user) {
      const token = random();
      sessions.delete(key);
      session = {
        user,
        csrf: random(),
        expires:
          Date.now() + 1000 * Number(process.env.SESSION_TTL_SECONDS || 28800),
      };
      sessions.set(digest(token), session);
      res.setHeader(
        "Set-Cookie",
        "ss_demo=" +
          token +
          "; HttpOnly; SameSite=Lax; Path=/" +
          (origin.startsWith("https:") ? "; Secure" : ""),
      );
    }
    if (path === "/auth/csrf" && method === "GET") {
      if (!session) rotate(null);
      return send({ csrfToken: session.csrf });
    }
    if (
      method !== "GET" &&
      (req.headers.origin !== origin ||
        !session ||
        req.headers["x-csrf-token"] !== session.csrf)
    )
      fail(403, "CSRF");
    let raw = "";
    for await (const chunk of req) {
      raw += chunk;
      if (raw.length > 64000) fail(422, "INPUT");
    }
    const body = raw ? JSON.parse(raw) : {};
    const email = String(body.email || "")
      .trim()
      .toLowerCase();
    const match = (u, p) =>
      typeof p === "string" &&
      timingSafeEqual(scryptSync(p, u.salt, 32), Buffer.from(u.hash, "hex"));
    const allowed = (u) =>
      u.platformRole ||
      u.memberships.some((m) =>
        db.clients.some(
          (c) => c.clientId === m.clientId && c.status !== "disabled",
        ),
      );
    if (path === "/auth/login" && method === "POST") {
      rate("login", 40);
      const u = db.users.find((u) => u.email === email);
      if (!u || !match(u, body.password) || !allowed(u)) fail(401, "LOGIN");
      rotate(u);
      return send(publicUser(u));
    }
    const user = session?.user;
    if (!user || !allowed(user)) fail(401, "SESSION");
    if (path === "/auth/me" && method === "GET") return send(publicUser(user));
    if (path === "/auth/logout" && method === "POST") {
      sessions.delete(key);
      res.setHeader(
        "Set-Cookie",
        "ss_demo=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
      );
      return send({ success: true });
    }
    if (path === "/auth/change-password" && method === "POST") {
      if (
        !match(user, body.currentPassword) ||
        typeof body.newPassword !== "string" ||
        body.newPassword.length < 10 ||
        body.newPassword === body.currentPassword
      )
        fail(422, "PASSWORD");
      Object.assign(user, password(body.newPassword), {
        mustChangePassword: false,
      });
      save();
      revoke(user);
      rotate(user);
      return send({ success: true });
    }
    if (user.mustChangePassword) fail(403, "ROTATE");
    await portal({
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
    });
  } catch (e) {
    send(
      {
        error: {
          code: e.code && e.status ? e.code : "UNAVAILABLE",
          message: "Request could not be completed.",
        },
      },
      e.status || 503,
    );
  }
});
server.listen(
  Number(process.env.PORT || 4100),
  process.env.FIXTURE_HOST || "127.0.0.1",
);
