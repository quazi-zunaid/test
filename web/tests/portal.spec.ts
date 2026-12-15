import { test, expect, type Page } from "@playwright/test";
const integrated = process.env.TEST_BACKEND === "1";
async function shot(p: Page, name: string) {
  if (process.env.SCREENSHOTS !== "1") return;
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(450);
  await p.screenshot({
    path: "../docs/screens/" + name + ".png",
    animations: "disabled",
    fullPage: true,
  });
}
async function login(p: Page, admin = false, mail?: string, pass?: string) {
  await p.goto(admin ? "/admin/login" : "/login");
  if (integrated)
    await expect(p.getByText(/Development fixtures/)).toHaveCount(0);
  else await expect(p.getByText(/Development fixtures/)).toBeVisible();
  if (!mail && p.viewportSize()?.width === 1440)
    await shot(p, admin ? "admin-login" : "login");
  await p
    .getByLabel("Work email")
    .fill(mail || (admin ? "admin@example.test" : "owner@example.test"));
  await p
    .locator("input[name=password]")
    .fill(pass || (admin ? "Demo-admin-42" : "Demo-owner-42"));
  await p.getByRole("button", { name: "Sign in", exact: true }).click();
}
const button = (p: Page, name: string) =>
  p.getByRole("button", { name, exact: true });
test("provision and activate", async ({ page: p }) => {
  const id = "sample-" + Date.now(),
    email = id + "@example.test";
  if (integrated) {
    if (!process.env.ADMIN_EMAIL || !process.env.ADMIN_PASSWORD)
      throw Error("Supply disposable backend admin credentials");
    await login(p, true, process.env.ADMIN_EMAIL, process.env.ADMIN_PASSWORD);
  } else await login(p, true);
  await expect(
    p.getByRole("heading", { name: "Platform overview" }),
  ).toBeVisible();
  await expect(
    p.getByRole("heading", { name: "Recent clients" }),
  ).toBeVisible();
  await shot(p, "admin");
  expect(
    (await p.request.get("/api/clients/demo-commerce/dashboard")).status(),
  ).toBe(403);
  await p.getByRole("link", { name: "Onboard client" }).click();
  await p.getByLabel("Company name").fill("Summit Goods");
  await p.getByLabel("Client ID").fill(id);
  await button(p, "Create draft").click();
  await p.getByLabel("Administrator email").fill(email);
  await p.locator("[name=temporaryPassword]").fill("Sample-pass-23");
  await button(p, "Provision administrator").click();
  await expect(p.getByText(/Account provisioned/)).toBeVisible();
  await button(p, "Sign out").click();
  await p.waitForURL("**/admin/login");
  await login(p, false, email, "Sample-pass-23");
  await p.waitForURL("**/change-password");
  expect(
    (await p.request.get("/api/clients/" + id + "/settings")).status(),
  ).toBe(403);
  for (const [field, value] of Object.entries({
    currentPassword: "Sample-pass-23",
    newPassword: "Changed-pass-42",
    confirm: "Changed-pass-42",
  }))
    await p.locator("[name=" + field + "]").fill(value);
  await button(p, "Update password").click();
  await button(p, "Continue").click();
  const kibo = p.getByRole("button", { name: /Kibo Commerce/ });
  if (integrated) {
    await kibo.click();
    await button(p, "Continue").click();
    await expect(p.getByLabel(/Application shared secret/)).toHaveAttribute(
      "type",
      "password",
    );
    await expect(p.getByLabel(/^Tenant ID/)).toBeVisible();
    await p.getByRole("button", { name: /Back/ }).click();
    await p.getByRole("button", { name: /Synthetic Demo Commerce/ }).click();
  } else await expect(kibo).toBeDisabled();
  await button(p, "Continue").click();
  await expect(p.getByLabel(/Product count/)).toBeVisible();
  if (integrated) {
    await expect(p.getByLabel(/Product count/)).toHaveValue("100");
    await expect(p.getByLabel(/History in years/)).toHaveValue("3");
    await p.getByLabel(/Analysis date/).fill("2027-01-01");
  }
  await shot(p, "onboarding");
  await button(p, "Save configuration").click();
  await expect(button(p, "Validate connection")).toBeVisible();
  await p.reload();
  await button(p, "Validate connection").click();
  await expect(p.getByText("passed")).toHaveCount(3);
  await button(p, "Continue").click();
  await button(p, "Save and review").click();
  await button(p, "Activate integration").click();
  await button(p, "Start sync").click();
  await expect(p.getByRole("link", { name: "Open workspace" })).toBeVisible({
    timeout: 90000,
  });
  if (integrated) {
    await expect(
      p.getByRole("progressbar", { name: "Synchronization progress" }),
    ).toHaveAttribute("value", "100");
    const info = await (
      await p.request.get("/api/clients/" + id + "/integration")
    ).json();
    expect(info.counts.products).toBe(100);
    expect(info.counts.inventory).toBe(200);
    expect(info.counts.orders).toBeGreaterThan(10000);
    expect(info.lastSyncAt).toBeTruthy();
  }
  await p.getByRole("link", { name: "Open workspace" }).click();
  await expect(button(p, "Run analysis")).toBeEnabled();
  await button(p, "Run analysis").click();
  if (integrated) {
    await expect(p.locator("details.trace")).toHaveCount(8, { timeout: 60000 });
    const reportURL = p.url();
    const root = "/api/clients/" + id;
    const get = async (path: string) => {
      const res = await p.request.get(root + path);
      expect(res.ok()).toBeTruthy();
      return res.json();
    };
    const dash = await get("/dashboard");
    const run = await get("/runs/" + dash.runId);
    const report = await get("/runs/" + dash.runId + "/report");
    expect(report.calculationMode).toBe("computed");
    expect(report.horizonDays).toBe(90);
    expect(run.asOf).toBe("2027-01-01");
    expect(report.quality.eligibleOrders).toBeGreaterThan(10000);
    expect(report.evaluation.portfolio.adjusted.skus).toBeGreaterThan(0);
    const supported = report.mappings.find(
      (x: { evidenceStatus: string }) => x.evidenceStatus === "supported",
    );
    expect(supported).toBeTruthy();
    const seasonal = await get("/recommendations/" + supported.sku);
    expect(seasonal.method.adjustedTotal).toBeGreaterThan(
      seasonal.method.baselineTotal,
    );
    expect(seasonal.stockTimeline).toHaveLength(90);
    const control = await get("/recommendations/BAS-009");
    expect(control.method.adjustedTotal).toBe(control.method.baselineTotal);
    const led = await get("/recommendations/LED-001");
    if (process.env.REPORT_DEMO === "1") {
      console.log(
        JSON.stringify({
          run: dash.runId,
          elapsedMs: Date.parse(run.endedAt) - Date.parse(run.startedAt),
          quality: report.quality,
          kpis: dash.kpis,
          metrics: report.evaluation.portfolio,
          counts: report.steps.map(
            (s: { resultCount: number }) => s.resultCount,
          ),
          supported: report.mappings.filter(
            (m: { evidenceStatus: string }) => m.evidenceStatus === "supported",
          ).length,
        }),
      );
      for (const sku of [
        supported.sku,
        "BAS-009",
        "LED-011",
        "LED-001",
        "TEC-002",
        "TEE-004",
        "AIR-003",
      ]) {
        const d = await get("/recommendations/" + sku);
        const r = d.recommendation;
        console.log(
          JSON.stringify({
            sku,
            days: d.method.days,
            model: d.method.model,
            total: d.method.adjustedTotal,
            base: r.baselineQty,
            window: r.forecastQty,
            pre: r.preWindowDemand,
            available: r.availableQty,
            incoming: r.eligibleIncoming,
            shortage: r.shortageQty,
            safety: r.safetyStockQty,
            restock: r.restockQty,
            risk: r.risk,
            orderBy: r.orderBy,
            stockout: d.projection.firstStockout,
            exposure: r.revenueAtRisk,
            association: d.associations[0],
          }),
        );
      }
    }
    await p.getByRole("link", { name: "Ask about this run" }).click();
    await p
      .getByLabel("Question", { exact: true })
      .fill("Why is LED-001 critical?");
    await button(p, "Send question").click();
    await expect(p.getByRole("log")).toContainText("Computed analysis");
    await expect(p.getByRole("log")).toContainText(
      "restock " + led.recommendation.restockQty,
    );
    await p.goto("/app/" + id + "/dashboard");
    await expect(p.getByText(/Computed on synthetic commerce/)).toContainText(
      dash.kpis.forecastedSkus + " forecasted SKUs",
    );
    await p.goto("/app/" + id + "/forecasts");
    await p.getByLabel("Forecast product").selectOption(supported.sku);
    await expect(p.getByText("Rolling holdout")).toBeVisible();
    await expect(p.getByText("Holi / supported")).toBeVisible();
    await p.goto("/app/" + id + "/events");
    await expect(p.getByText(/median observed ratio/).first()).toBeVisible();
    if (process.env.TEST_SCHEDULER === "1") {
      await p.goto("/app/" + id + "/settings");
      await p.getByLabel("Enable daily analysis").check();
      await p.getByLabel("Local execution time").fill("07:30");
      await button(p, "Save schedule").click();
      await expect(p.getByText("Daily at 07:30 in Asia/Kolkata")).toBeVisible();
      await button(p, "Run scheduled check now").click();
      await expect
        .poll(async () => (await get("/scheduler")).status, {
          timeout: 90000,
          intervals: [1000, 2000],
        })
        .toBe("completed");
      const status = await get("/scheduler");
      const latest = await get("/dashboard");
      const automatic = await get("/runs/" + status.runId);
      const record = await get("/runs/" + status.runId + "/report");
      expect(status.lastSuccessAt).toBeTruthy();
      expect(status.nextRunAt).toBeTruthy();
      expect(automatic.trigger).toBe("scheduled");
      expect(automatic.asOf).toBe(run.asOf);
      expect(record.syncId).not.toBe(report.quality.syncId);
      expect(record.quality.syncId).toBe(record.syncId);
      expect(record.steps).toHaveLength(8);
      expect(latest.runId).toBe(status.runId);
      expect(latest.kpis).toEqual(dash.kpis);
      expect(record.changes.previousRunId).toBe(dash.runId);
      expect(record.changes.restock).toEqual([]);
      console.log(
        "Scheduled verification",
        JSON.stringify({
          status,
          changes: record.changes,
          totals: latest.kpis,
        }),
      );
      await p.goto("/app/" + id + "/runs");
      await expect(
        p.getByRole("cell", { name: "scheduled", exact: true }),
      ).toBeVisible();
      await expect(
        p.getByRole("cell", { name: "manual", exact: true }),
      ).toBeVisible();
      await p.goto("/app/" + id + "/dashboard");
      await expect(
        p.getByText("Changes since previous analysis"),
      ).toBeVisible();
      await p.goto("/app/" + id + "/integrations");
      await p.getByLabel("Enable daily analysis").uncheck();
      await button(p, "Save schedule").click();
      await expect(p.getByText("Manual only")).toBeVisible();
      expect((await get("/scheduler")).enabled).toBe(false);
    }
    await p.goto(reportURL);
  } else
    await expect(p.getByText("fixture_replay", { exact: true })).toBeVisible();
  await p.getByRole("link", { name: "View recommendations" }).click();
  if (integrated) {
    await p.getByRole("searchbox").fill("LED-001");
    await p.getByRole("button", { name: /LED Decorative Lights/ }).click();
    await expect(p.getByText("Pooled inventory projection")).toBeVisible();
    await p.keyboard.press("Escape");
  }
  await expect(
    p.getByRole("button", { name: /LED Decorative Lights/ }),
  ).toBeVisible();
  const url = "/api/clients/" + id + "/integration";
  const csrf = (await (await p.request.get("/api/auth/csrf")).json()).csrfToken;
  const headers = { "X-CSRF-Token": csrf, origin: new URL(p.url()).origin };
  const data = {
    adapterType: "synthetic",
    config: { historyYears: 1, productCount: 2 },
    secrets: {},
    expectedRevision: 0,
  };
  expect((await p.request.put(url, { data, headers })).status()).toBe(409);
  expect(
    (
      await p.request.put(url, {
        data: { ...data, expectedRevision: 1 },
        headers,
      })
    ).status(),
  ).toBe(200);
  expect(
    (
      await p.request.post(url + "/activate", {
        data: { configRevision: 2 },
        headers,
      })
    ).status(),
  ).toBe(409);
  expect(
    (await p.request.get("/api/clients/" + id + "/dashboard")).status(),
  ).toBe(403);
  expect(
    (await p.request.get("/api/clients/demo-commerce/dashboard")).status(),
  ).toBe(403);
  expect((await p.request.get("/api/admin/clients")).status()).toBe(403);
});
test("analytics screens and evidence", async ({ page: p }) => {
  await login(p);
  await expect(p.getByText("Inventory overview")).toBeVisible();
  await expect(p.getByText("Restock priorities")).toBeVisible();
  await shot(p, "overview");
  for (const [title, heading] of [
    ["Upcoming Events", "Demo Festival"],
    ["Demand Forecasts", "Forecast methodology"],
    ["Inventory Intelligence", "Location stock"],
    ["Recommendations", "Restock priorities"],
  ]) {
    await p.getByRole("link", { name: title, exact: true }).click();
    await expect(p.getByText(heading, { exact: true }).first()).toBeVisible();
    if (title === "Upcoming Events") await shot(p, "events");
  }
  await p.getByRole("searchbox").fill("missing");
  await expect(p.getByText("No matching records.")).toBeVisible();
  await p.getByRole("searchbox").fill("LED");
  await p.getByRole("button", { name: /LED Decorative Lights/ }).click();
  await expect(p.getByText("Forecast evidence")).toBeVisible();
  await shot(p, "evidence");
  await p.keyboard.press("Escape");
  await expect(p.getByRole("dialog")).toHaveCount(0);
});
test("actual report and assistant", async ({ page: p }) => {
  await login(p);
  const run = button(p, "Run analysis");
  await expect(run).toBeEnabled();
  const response = p.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/runs"),
  );
  await run.click();
  const { runId } = await (await response).json();
  await expect(p).toHaveURL(new RegExp(runId + "$"));
  await expect(p.getByText("100%")).toBeVisible();
  const report = await (
    await p.request.get("/api/clients/demo-commerce/runs/" + runId + "/report")
  ).json();
  await expect(p.locator("details.trace")).toHaveCount(report.steps.length);
  expect(report.steps.length).toBeGreaterThan(1);
  await shot(p, "execution");
  await p.locator("details.trace summary").first().click();
  await expect(p.locator("details.trace pre").first()).toBeVisible();
  await p.getByRole("link", { name: "Ask about this run" }).click();
  await p
    .getByLabel("Question", { exact: true })
    .fill("Why is LED-001 critical?");
  await button(p, "Send question").click();
  await expect(p.getByText(/Tools used/)).toBeVisible();
  await expect(p.getByRole("log")).toContainText("1800");
  await shot(p, "assistant");
  await p.getByRole("link", { name: "Analysis History" }).click();
  await expect(p.getByTitle(runId)).toBeVisible();
});
test("login, permissions, CSRF and expiry", async ({ page: p }) => {
  await p.goto("/app/demo-commerce/dashboard");
  await expect(p).toHaveURL(/login/);
  await login(p, false, "owner@example.test", "bad");
  await expect(p.getByText(/incorrect/)).toBeVisible();
  await button(p, "Show password").click();
  await expect(p.locator("[name=password]")).toHaveAttribute("type", "text");
  await login(p);
  await expect(p.getByText("Inventory overview")).toBeVisible();
  expect(await p.evaluate(() => Object.keys(localStorage))).toHaveLength(0);
  expect(
    (await p.context().cookies()).filter(
      (c) => c.name === "ss_demo" && c.httpOnly,
    ),
  ).toHaveLength(1);
  expect(
    (
      await p.request.post("/api/auth/logout", {
        headers: { origin: new URL(p.url()).origin },
        data: {},
      })
    ).status(),
  ).toBe(403);
  await p.goto("/admin/clients");
  await expect(p.getByText("Access denied")).toBeVisible();
  await p.goto("/app/kibo-demo/dashboard");
  await expect(p.getByText("Access denied")).toBeVisible();
  await p.goto("/app/demo-commerce/dashboard");
  await expect(p.getByText("Restock priorities")).toBeVisible();
  await p.context().clearCookies();
  await button(p, "Run analysis").click();
  await expect(p.getByText(/session expired/i)).toBeVisible();
});
for (const width of [390, 820]) {
  test("responsive workspace " + width, async ({ page: p }) => {
    await p.setViewportSize({ width, height: 900 });
    await login(p);
    await expect(p.getByText("Restock priorities")).toBeVisible();
    const fits = async () =>
      expect(
        await p.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    await fits();
    await shot(p, width === 390 ? "mobile" : "tablet");
    for (const item of [
      "Upcoming Events",
      "Demand Forecasts",
      "Inventory Intelligence",
      "Recommendations",
      "Analysis History",
      "AI Assistant",
      "Integrations",
      "Settings",
    ]) {
      await button(p, "Open menu").click();
      await p.getByRole("link", { name: item, exact: true }).click();
      await expect(p.locator("h1")).toHaveText(new RegExp(item, "i"));
      await fits();
    }
  });
}
test("polls a nonterminal job and stops at completion", async ({ page: p }) => {
  await login(p);
  await expect(p.getByText("Inventory overview")).toBeVisible();
  const dashboard = await (
    await p.request.get("/api/clients/demo-commerce/dashboard")
  ).json();
  const path = "/clients/demo-commerce/runs/" + dashboard.runId;
  let count = 0;
  await p.route("**/api" + path, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    count++;
    await route.fulfill({
      response,
      json:
        count === 1
          ? { ...data, status: "running", progress: 33, stage: "discovery" }
          : data,
    });
  });
  await p.goto("/app/demo-commerce/runs/" + dashboard.runId);
  await expect(p.getByText("33%")).toBeVisible();
  await expect(p.getByText("100%")).toBeVisible();
  await p.waitForTimeout(2300);
  expect(count).toBe(2);
});

test("schema secret is masked, retained, replaced or explicitly cleared", async ({
  page: p,
}) => {
  await login(p);
  await p.waitForURL("**/dashboard");
  await p.route("**/api/adapters/synthetic/schema", async (route) => {
    const schema = await (await route.fetch()).json();
    schema.fields.push({
      key: "example",
      label: "Test credential",
      type: "password",
      required: true,
    });
    await route.fulfill({ json: schema });
  });
  const bodies: {
    secrets: Record<string, string | null>;
    config: Record<string, unknown>;
  }[] = [];
  await p.route("**/api/clients/demo-commerce/integration", async (route) => {
    if (route.request().method() === "GET") {
      const json = await (await route.fetch()).json();
      json.secretConfigured.example = true;
      return route.fulfill({ json });
    }
    bodies.push(route.request().postDataJSON());
    await route.fulfill({
      status: 422,
      json: { detail: "never-display-test-value" },
    });
  });
  await p.goto("/app/demo-commerce/onboarding?edit=1");
  const field = p.getByLabel(/Test credential/);
  await expect(field).toHaveAttribute("type", "password");
  const save = button(p, "Save configuration");
  for (const [index, want] of [
    {},
    { example: "never-display-test-value" },
    { example: null },
  ].entries()) {
    if (index === 1) await field.fill("never-display-test-value");
    if (index === 2) await p.getByLabel("Clear stored secret").check();
    await save.click();
    await expect.poll(() => bodies.length).toBe(index + 1);
    await expect(save).toBeEnabled();
    await expect(field).toHaveValue("");
    expect(bodies[index].secrets).toEqual(want);
    expect(bodies[index].config).not.toHaveProperty("example");
    await expect(p.locator("body")).not.toContainText(
      "never-display-test-value",
    );
    expect(
      await p.evaluate(() => location.href + JSON.stringify(localStorage)),
    ).not.toContain("never-display-test-value");
  }
});
