# StockSense AI · Platform and client portals

The Next.js App Router UI talks to a same-origin `/api` proxy. This checkout includes the working FastAPI analysis service at `cc54039`. The Stage 1A authentication, administration, registry, configuration and settings APIs are only specified in the revised Foundation Contracts. Use the local fixture overlay below to demonstrate the complete portal flow. There is no automatic fallback on network errors.

## Quick start for the local demonstration

Use Docker Desktop with Linux containers or Docker Engine with Compose v2. Keep ports 3000 and 8000 available. The first build downloads images and locked packages. If .env does not exist yet, run `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` in Bash. Keep `APP_MODE=fixture`. No provider keys are needed.

```sh
docker compose -f compose.yaml -f compose.portal.yaml up --build -d --wait
docker compose -f compose.yaml -f compose.portal.yaml ps
```

Use localhost for the browser origin. These public test credentials belong only to the development fixture service. Use fictitious data throughout.

| Portal | Email | Password |
| --- | --- | --- |
| [Platform administration](http://localhost:3000/admin/login) | admin@example.test | Demo-admin-42 |
| [Demo Commerce](http://localhost:3000/login) | owner@example.test | Demo-owner-42 |

1. Sign in as platform administrator, choose **Onboard client**, supply a unique slug, create the draft, then provision an administrator with a unique email and temporary password of at least 10 characters. A failed account request can be retried in **Clients → Users**.
2. Sign out. Use client sign-in with the temporary credentials. Change the password, confirm business details, choose Synthetic Demo Commerce, save the schema-driven fields, validate, review preferences and activate. Draft state survives reloads. Replacing configuration invalidates validation.
3. Start sync, open the workspace and run an analysis. New tenants replay their own copy of the one-SKU contract scenario. Their run trace records fixture replay only. Dataset preferences do not generate new sales history. Their chat returns the contract answer. Their requests are never forwarded to Demo Commerce.
4. For the complete eight-tool pipeline sign in as **owner@example.test** and choose **Run analysis**. Inspect the expandable execution trace, source evidence and recommendation drawer. Ask **Why is LED-001 critical?** in AI Assistant. This tenant uses existing FastAPI sync, analysis, report and chat endpoints with synthetic data and mock analytics.
5. Stop with `docker compose -f compose.yaml -f compose.portal.yaml down`. PostgreSQL and the separate portal-demo state volume persist. Restarting the fixture service expires its in-memory sessions.

**Local use only.** The fixture server is a separate development process on an internal Docker network. It checks sessions, CSRF, Origin, role, tenant membership and configuration revisions, stores salted password hashes, and accepts no integration secrets. Its code and state are excluded from the web image. The existing standalone FastAPI service still has no Stage 1A authorization and is reachable directly over loopback at [Swagger UI](http://localhost:8000/docs). Do not expose either service remotely.

## Routes and implementation

| Routes | Purpose |
| --- | --- |
| `/`, `/login`, `/admin/login`, `/change-password`, `/denied` | Session routing, sign-in, password replacement and access denial |
| `/admin/dashboard`, `/admin/clients`, `/admin/clients/new`, `/admin/clients/[clientId]` | Operational metrics, client management and account provisioning |
| `/admin/integrations`, `/admin/runs`, `/admin/settings` | Adapter availability, supported run totals and platform settings |
| `/app/[clientId]/onboarding`, `/integrations`, `/settings` | Six-step setup, revision-aware configuration and preferences under the client prefix |
| `/app/[clientId]/dashboard`, `/events`, `/forecasts`, `/inventory`, `/recommendations` | Analytics pages under the same client prefix |
| `/app/[clientId]/runs`, `/runs/[runId]`, `/assistant` | History, execution details and session-only chat under the client prefix |

- [Shared components](web/components) include Shell, membership switcher, Auth, Button, Modal/drawer, Password, Metric, Panel, Badge, Info, skeleton, toast, Table, SearchBox and Filter. The button and Radix dialog primitives follow shadcn/ui composition patterns. Inter is bundled locally.
- Operations handles sync and analysis. Execution reads the status and report. Charts, Evidence and Intelligence share product, event, forecast and recommendation views. Setup consumes registry descriptors. Admin and Assistant are scoped to their respective portals.
- [API helpers](web/lib/api.ts), [server session guards](web/lib/server.ts) and [data hooks](web/lib/data.ts) centralize errors, typed requests and tenant-scoped TanStack Query caches. Existing types come from [generated OpenAPI types](web/lib/types.ts). [Pending contracts](web/lib/contracts.ts) describe only missing Stage 1A additions.
- [Screenshots](docs/screens) cover the login screens, admin overview, onboarding, desktop/tablet/mobile dashboard, events, evidence drawer, tool trace and assistant.

## Backend handoff

Without the overlay, use `docker compose up --build -d --wait` with a Stage 1A-capable service. Set server-only `PORTAL_API_URL` to that service origin and `APP_ORIGIN` to the exact browser origin. The default internal service address is http://service:8000. Current Stage 0 alone cannot sign users in. The proxy forwards HttpOnly cookies and the `X-CSRF-Token` header. Never put secrets in public Next.js variables. Reconcile the pending contract types with regenerated OpenAPI types when Stage 1A lands.

The current contracts omit administrator names, industry updates, arbitrary business edits, full user lists, platform-wide run history, sync job history and scheduled analysis preferences beyond manual. Platform role alone cannot administer tenant integration secrets or launch tenant analysis. Kibo is unavailable until a real descriptor and validated adapter exist. Missing metrics, time series, confidence bands and historical comparisons remain unavailable. Daily sales, forecast charts and independent tenant analysis require backend data. Only a successful validation of the current revision enables activation.

## Developer checks

```sh
docker compose exec service pytest -q
docker compose exec service alembic current
docker compose exec service alembic check
cd web
npm ci
npm run typecheck
npm run lint
npm run build
```

Playwright tests use Edge by default. Run against a **local disposable fixture setup** because the tests provision a client, change its settings and create synthetic analysis runs. From web in PowerShell use `$env:TEST_ORIGIN="http://localhost:3000"; npm run test:browser`. In Bash use `TEST_ORIGIN=http://localhost:3000 npm run test:browser`. To use bundled Chromium, install it with `npx playwright install chromium` and set `BROWSER_CHANNEL=chromium`. Set `SCREENSHOTS=1` to refresh screenshots. The default test origin for a standalone dev server is http://localhost:3100.

For hot reload, run `docker compose up -d service`, then in two web terminals set `PORTAL_MODE=fixtures` and `APP_ORIGIN=http://localhost:3100`. Start `npm run fixtures` in one terminal and `npm run dev -- --webpack --port 3100` in the other. Local state goes to ignored web/.portal-state.json. Use Node 22.

## Run and inspect a simulation

PowerShell example for the default offline mode

```powershell
$api = "http://localhost:8000/clients/demo-commerce"
$job = Invoke-RestMethod -Method Post "$api/runs" -ContentType application/json -Body '{"horizonDays":90}'
$path = "$api/runs/$($job.runId)"
do {
    Start-Sleep -Seconds 2
    $run = Invoke-RestMethod $path
    $run | Select-Object status,stage,progress
} while ($run.status -in "queued","running")
$report = Invoke-RestMethod "$path/report"
$report.steps | Format-Table tool,driver,progress,resultCount,status,durationMs
$report.events | ConvertTo-Json -Depth 8
$report.summary | ConvertTo-Json -Depth 5
$report.warnings
Invoke-RestMethod "$api/recommendations?runId=$($job.runId)"
$body = @{ question = "Why is LED-001 critical?"; runId = $job.runId } | ConvertTo-Json
Invoke-RestMethod -Method Post "$api/chat" -ContentType application/json -Body $body
```

The API accepts `asOf` only in offline mode. Its default is `DEMO_AS_OF`. The search window includes the start date and excludes the end. A short horizon can produce no events. The original seed has a compact replay trace only. The report endpoint applies to newly executed runs. A concurrent request gets 409. An interrupted analysis is marked failed when this single service process restarts.

**Default offline run.** `APP_MODE=fixture` never contacts providers. The server runs the tools against the existing synthetic files and database records. The fixture maps Demo Festival to LED-001. The scenario has an event forecast of 1,800 units, available stock of 450 and a mock restock recommendation of 1,530. The report driver is `server`. There are no invented model calls. The local assistant routes questions about events, inventory, risks, forecasts and summaries to the same read-only tools used in provider mode.

**Optional provider integration.** To test external discovery against the synthetic catalog set these fields in the untracked root .env and recreate the service with `docker compose up -d --force-recreate --wait service`.

```dotenv
APP_MODE=live
SYNTHETIC_INTELLIGENCE_ENABLED=true
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_SEARCH_MODEL=
```

Supply the key and model names server-side. The general model must support Responses function calling and structured output. The search model must support the web search tool. This opt-in sends region, category and product metadata, compact analytical facts, and chat questions to the configured providers as appropriate. Do not include personal information in chat. API usage may incur charges. Provider mode uses today's date in the client timezone. Omit `asOf`. Without the synthetic opt-in, live mode seeds metadata only. Kibo remains unconfigured.

The run and chat stay labeled `fixture` because all stock inputs and analytics are simulated. The report distinguishes `discoveryMode`, `mockAnalytics`, each step's driver, and each event's source mode. A `partial` run includes warnings and can still expose grounded results. A failed run does not replace the last usable dashboard. If switching modes, the API isolates the two sets of run IDs.

### Evidence and model boundaries

- The calendar client checks country, year, public-holiday type and subdivision. It obtains prior dates from previous years. Unsupported coverage, empty responses, throttling and timeouts surface as partial coverage. Search runs independently.
- Web discovery uses up to three Responses requests for candidates, a second date check by name, and past occurrences. Only inline HTTPS citation annotations on the matching line count. An upcoming web event must match region, normalized name and inclusive dates across both searches and have citations from two distinct domain groups. This is corroboration of search results. It does not independently audit the publisher's page. Tentative events are excluded from mapping. Historical dates require their own citations. The API exposes source links in the report and event list. The portal displays citations alongside search results.
- Provider caches are in memory for 24 hours and scoped by client, region and window. On provider failure only previously verified entries can be served stale. The registry merges duplicate occurrences, and each run retains a snapshot of its own evidence. Discovery returns up to five events. Mapping uses up to 50 active SKUs and rejects invented IDs and duplicate matches. Relevance remains a hypothesis.
- The server enforces the stage order. OpenAI can prioritize an eligible event and select read-only chat tools. The run agent is bounded to eight requests and the assistant to four selection rounds. Model failures trigger local fallbacks where possible. Tool outputs return with matching call IDs. The run report stores summarized results and sources without provider keys, raw order lines or prompts.
- Reporting uses a constrained model-selected title, action wording and ranking. The server renders all figures from persisted recommendations. Arbitrary model prose cannot change quantities, currency or revenue. Chat is single-turn. Hypothetical stock changes are explicitly unsupported by the mock.
- Developer 3 can replace the engine factory in [pipeline.py](service/app/intelligence/pipeline.py). [MockAnalytics](service/app/intelligence/mock_analytics.py) implements the existing `analyze_history`, `forecast_demand` and `calculate_restock` signatures. Its consolidation method reuses a single fixed LED example across matched events. It does not measure uplift, extrapolate to new SKUs or calculate a real procurement deadline for live events. Replace consolidation and simulation labels when integrating actual analytics.

## Shared contracts

- [OpenAPI](contracts/openapi.json) and [generated TypeScript](web/lib/types.ts) describe the HTTP API. Canonical JSON lives under [contracts/fixtures](contracts/fixtures). The files under [contracts/external](contracts/external) are illustrative provider examples only. No credentials or verified provider payloads are included.
- [Pydantic schemas](service/app/schemas.py) use camelCase on the wire, aware UTC timestamps, ISO dates, decimal strings and explicit nullable values. Order filters include start and exclude end. SKU comparison is case-sensitive. Unknown stock and inbound quantities stay null. An empty shipment array means known empty.
- [Database models](service/app/models.py) use composite tenant keys. The extra `run_events` association scopes event lists by run. `inbound_shipments` stores individual shipments and `inventory.inbound_known` distinguishes null from an empty list. Times are stored with timezone and money uses Numeric(18,2).
- The server derives client context from the requested client and the database. The [adapter protocol](service/app/adapters/base.py) yields normalized records. The synthetic adapter reads canonical files. Kibo raises `NotConfigured` until the read contract is verified.

Coordinate schema changes before editing shared files. Regenerate OpenAPI and types together, update matching fixtures, rebuild and rerun the tests. With Python 3.12 and Node 22 installed, run from the root after creating .env.

```sh
cd service
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash.

```sh
python -m pip install -r requirements.txt
python -m app.main
cd ../web
npm ci
npm run types
npm run lint
npm run build
```

The OpenAPI export does not connect to the database. Run database commands inside Compose because the default database hostname is internal. If backend dependencies change, regenerate the lock from the service directory with `uv pip compile requirements.in --universal --python-version 3.12 -o requirements.txt`.

## Workstream ownership

| Owner | Planned branch | First handoff |
| --- | --- | --- |
| Developer 1 | `feat/data-adapters` | Verify authorized Kibo reads and SKU joins, build the larger synthetic dataset and sync, then coordinate run persistence and scheduling. |
| Developer 2 | `feat/agent-intelligence` | Maintain event discovery, mapping, orchestration, reporting and chat. Verify model access with authorized credentials. |
| Developer 3 | `feat/forecast-inventory` | Use dated order lines and inventory contracts for seasonal evidence, forecasting, restock calculations and tests. |
| Developer 4 | `feat/dashboard` | Use the generated types and fixtures for the dashboard, polling, evidence views and client-switch regression checks. |

Coordinate shared migrations and generated contract changes before merging. The nullable runs.analysis JSONB column keeps the existing replay compatible.
