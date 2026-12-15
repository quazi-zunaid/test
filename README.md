# StockSense AI

The Next.js dashboard and FastAPI service run together with PostgreSQL. The dashboard uses its same-origin `/api` proxy for authentication, administration, onboarding, analysis and chat. See the [API walkthrough and complete route inventory](docs/stage-1a.md).

## Stage 4 proactive analysis

[Daily schedules, live AI setup and authenticated verification](docs/proactive-intelligence.md)

Compose starts a dedicated scheduler after API migrations. Automatic execution defaults to off. Set `SCHEDULER_ENABLED=true` in the server environment and enable daily analysis under Settings or Integrations for each active tenant. For a local synthetic demonstration only, set `SCHEDULER_DEMO_ENABLED=true` before starting Compose.

## Stage 3 forecasting and inventory

[Analytical policy, measured results, reproduction steps and limitations](docs/forecasting-inventory.md)

Use the standard Compose stack below with APP_MODE=fixture for the offline demonstration. All new clients use computed analytics. The default 90-day example produced forecasts for 100 products, with holdout coverage for 95. Daily forecast error was high. Treat recommendations as planning scenarios and verify supplier constraints before acting.

## Stage 2 data adapters

[Adapter guide, field mappings, synchronization and official Kibo sources](docs/data-adapters.md)

For the demonstration, create a **new** synthetic client. Use region IN, Asia/Kolkata, INR, 100 products, three years, seed 42 and analysis date 2027-01-01. Start sync and wait for completion. The measured database result is 100 products, 14,134 orders, 22,959 lines, 200 location snapshots and 50 incoming shipments. The original Demo Commerce seed retains the small replay for regression checks. Run a 90-day analysis for [computed demand, holdouts and replenishment](docs/forecasting-inventory.md). The offline calendar covers Holi in March 2027.

For Kibo, enter the tenant ID, site ID, application client ID and shared secret in the wizard. Optional catalog IDs and returns access are documented in the guide. Live validation and sync contact Kibo even when AI discovery is offline. Only mocked Kibo HTTP has been verified.

## Start locally

Use Docker Compose v2 with Linux containers. Reserve loopback ports 8000 and 3000. Copy `.env.example` to `.env` once, preserving any existing configuration. Set the bootstrap and session variables below before starting. Use a private local file or deployment secret manager. Never commit its contents.

| Variable | Purpose |
| --- | --- |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial platform account. Supply both for first boot. Choose a unique password of 10–256 characters. Remove both after creation. The same email never resets the stored password. |
| `SESSION_SECRET` | At least 32 bytes of random server-side material for session digests and CSRF signatures. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Rotation invalidates sessions. |
| `CONFIG_ENCRYPTION_KEY` | Independent URL-safe base64 encoding of 32 random bytes. Generate with `python -c "import secrets; print(secrets.token_urlsafe(32)+'=')"`. Preserve this key across restarts and backups. Missing or invalid keys block credential operations. Synthetic has no secrets. |
| `SESSION_TTL_SECONDS` | Absolute lifetime, default 28800 seconds. Range 60–2592000. |
| `PORTAL_API_URL` | Server-only API origin. Compose defaults to `http://service:8000`. |
| `APP_ORIGIN` | Exact browser origin, default `http://localhost:3000`. Use HTTPS outside localhost or loopback. Omit trailing slash. Set the same value in the Next.js proxy. |
| `APP_MODE`, `SYNTHETIC_INTELLIGENCE_ENABLED` | Use `fixture` and `false` for offline AI with synthetic commerce. Provider opt-in is described below. |
| `DATABASE_URL`, `POSTGRES_*` | PostgreSQL connection and initial database settings. Replace the local example password before deployment. |
| `DEMO_REGION`, `KIBO_REGION`, `ANALYSIS_TIMEZONE`, `DEMO_AS_OF`, `FORECAST_HORIZON_DAYS` | Initial metadata, fixture date and fallback horizon. Tenant configuration lives in PostgreSQL. |

```sh
docker compose up --build -d --wait
docker compose ps
docker compose exec service alembic heads
docker compose exec service alembic current
docker compose exec service alembic check
docker compose exec service pytest -q
```

Open [health](http://localhost:8000/health) or [API schemas](http://localhost:8000/docs). Startup upgrades the database, inserts missing canonical fixtures and bootstraps the administrator. No tenant credentials are seeded. Without bootstrap variables, existing users remain usable with the correct session secret. A missing session secret disables authentication. Stop with `docker compose down`. Keep the volume for subsequent runs.

### Sign in and run an analysis

1. Visit [admin sign-in](http://localhost:3000/admin/login) with your bootstrap account. Create a draft and provision a unique owner email and temporary password. Sign out, visit [client sign-in](http://localhost:3000/login), change the password, configure synthetic commerce, validate, save preferences, activate and sync. Choose region IN and 90 forecast days for the offline calendar. Run analysis and open the trace. Ask the assistant which SKUs may run out and how accurate the forecasts were.
2. The dashboard proxy forwards cookies, Origin and X-CSRF-Token. Existing fixture accounts and JSON files are independent of this database. To use Demo Commerce, provision its owner through the admin Users tab. Platform access alone grants no tenant analysis rights.

Use standard `compose.yaml` and leave `PORTAL_MODE` unset. `APP_MODE=fixture` selects offline synthetic analysis while FastAPI continues to enforce authentication and tenant access. By default the legacy `compose.portal.yaml` overlay and browser suite target the earlier fixture service. Use TEST_BACKEND=1 with the [authenticated browser procedure](docs/data-adapters.md#verify) for the integrated demonstration. Its sample credentials do not authenticate with FastAPI.

For local web development, start only the backend with `docker compose up -d --build --wait service`. With Node 22, set `PORTAL_API_URL=http://127.0.0.1:8000` and `APP_ORIGIN=http://localhost:3000` in the web server environment. Run `npm ci` and `npm run dev -- --webpack --port 3000` from `web`. Check the frontend with `npm run typecheck`, `npm run lint` and `npm run build`.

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
- [API helpers](web/lib/api.ts), [server session guards](web/lib/server.ts) and [data hooks](web/lib/data.ts) centralize errors, typed requests and tenant-scoped TanStack Query caches. Existing types come from [generated OpenAPI types](web/lib/types.ts). [Portal contracts](web/lib/contracts.ts) provide dashboard-specific types and routing helpers.
- [Screenshots](docs/screens) cover the login screens, admin overview, onboarding, desktop/tablet/mobile dashboard, events, evidence drawer, tool trace and assistant.

## Persistence and safeguards

Migration [2fae18cb501a](service/alembic/versions/2fae18cb501a_sync.py) adds sync metrics and configuration checkpoints. Its parent [92d24c80af71](service/alembic/versions/92d24c80af71_saas.py) follows `0a4b77f5e112`. It adds `users`, `client_memberships`, `sessions`, `client_integrations`, `integration_validation_runs` and `audit_events`. Existing clients gain status, industry and creation time. Unknown creation dates remain null. Existing client settings JSON stores preferences. Integration state and revision counters persist onboarding progress. The seeded synthetic catalog retains its replay eligibility. The migration preserves business tables and analysis snapshots. Back up production databases and keys before upgrade. Downgrading removes SaaS state.

The service uses Argon2id, opaque HttpOnly SameSite=Lax cookies, session-bound CSRF signatures and exact Origin checks. HTTPS origins enable Secure cookies. Login and validation limits are process-local. Login also limits requests per immediate peer, which may be a shared proxy. Run one service process for the in-process job runner. Before scaling, add shared rate limiting, durable workers, session cleanup and managed key rotation. Deployment requires TLS and appropriate network controls. Never enable request-body or cookie logging.

AES-256-GCM binds each encrypted value to a tenant, adapter and field. Only presence flags are returned. Omission retains a same-adapter secret, replacement encrypts with a fresh nonce and null clears it. The synthetic schema accepts no secrets. Tests use an isolated descriptor to exercise encrypted writes and tamper rejection. Kibo uses a fixed OAuth host, verified tenant routing, public IP checks and pinned HTTPS connections. Client-supplied service URLs are rejected.

The generator stores raw business data. Lead time preferences, safety policy, secondary regions and event filters remain reserved for future engines. Active clients support manual and daily analysis.

## Simulation and provider modes

The API accepts `asOf` only in offline mode. Synthetic runs default to the integration reference date or `DEMO_AS_OF`. The search window includes the start date and excludes the end. A short horizon can produce no events. The original seed has a compact replay trace only. The report endpoint applies to newly executed runs. A concurrent request gets 409. An interrupted analysis is marked failed when this single service process restarts.

**Default offline run.** Set APP_MODE=fixture. New clients calculate forecasts from synchronized sales without provider keys. Only the original Demo Commerce replay uses fixed recommendations. Open Demand Forecasts for the rolling holdout, then select a recommendation for daily stock, receipts and deadlines. In chat try 'Why HOL-010 for Holi?' or 'What happens if incoming stock is 7 days late for TEC-002?'

**Optional provider integration.** To test external discovery against the synthetic catalog set these fields in the untracked root .env and recreate the service with `docker compose up -d --force-recreate --wait service`.

```dotenv
APP_MODE=live
SYNTHETIC_INTELLIGENCE_ENABLED=true
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_SEARCH_MODEL=
```

Supply the key and model names server-side. The general model must support Responses function calling and structured output. The search model must support the web search tool. This opt-in sends region, category and product metadata, compact analytical facts, and chat questions to the configured providers as appropriate. Do not include personal information in chat. API usage may incur charges. Live commerce uses today's date in the client timezone. New synthetic clients keep their configured reference date even with live providers. Omit `asOf`. Without the synthetic opt-in, live mode seeds metadata only. Kibo requires an activated tenant configuration.

Synthetic runs and chat retain the `fixture` label. Kibo commerce inputs are labeled `live`. Use `calculationMode`, `commerceMode`, `mappingMode` and `modelVersion` for provenance. The report distinguishes `discoveryMode`, `mockAnalytics`, each step's driver, and each event's source mode. A `partial` run includes warnings and can still expose grounded results. A failed run does not replace the last usable dashboard. If switching modes, the API isolates the two sets of run IDs.

### Evidence and model boundaries

- The calendar client checks country, year, public-holiday type and subdivision. It obtains prior dates from previous years. Unsupported coverage, empty responses, throttling and timeouts surface as partial coverage. Search runs independently.
- Web discovery uses up to three Responses requests for candidates, a second date check by name, and past occurrences. Only inline HTTPS citation annotations on the matching line count. An upcoming web event must match region, normalized name and inclusive dates across both searches and have citations from two distinct domain groups. This is corroboration of search results. It does not independently audit the publisher's page. Tentative events are excluded from mapping. Historical dates require their own citations. The API exposes source links in the report and event list. The dashboard shows links alongside sourced results.
- Provider caches are in memory for 24 hours and scoped by client, region and window. On provider failure only previously verified entries can be served stale. The registry merges duplicate occurrences, and each run retains a snapshot of its own evidence. Discovery returns up to five events. Provider mapping uses up to two batches of 50 active SKUs per event and rejects invented IDs and duplicate matches. Relevance remains a hypothesis.
- The server enforces the stage order. OpenAI can prioritize an eligible event and select read-only chat tools. The run agent is bounded to eight requests and the assistant to four selection rounds. Model failures trigger local fallbacks where possible. Tool outputs return with matching call IDs. The run report stores summarized results and sources without provider keys, raw order lines or prompts.
- Reporting uses a constrained model-selected title, action wording and ranking. The server renders all figures from persisted recommendations. Arbitrary model prose cannot change quantities, currency or revenue. Chat is single-turn. Computed runs support hypothetical delays to confirmed receipts.
- [ComputedPipeline](service/app/intelligence/computed.py) runs batched normalized demand, event associations, model selection and stock projections. The [analytical guide](docs/forecasting-inventory.md) explains settings and limitations. Migration ab38ec0d75fe adds a nullable SKU snapshot column. Startup applies migrations automatically.

## Shared contracts

- [OpenAPI](contracts/openapi.json) and [generated TypeScript](web/lib/types.ts) describe the HTTP API. Canonical JSON lives under [contracts/fixtures](contracts/fixtures). The files under [contracts/external](contracts/external) are illustrative provider examples only. No credentials or verified provider payloads are included.
- [Pydantic schemas](service/app/schemas.py) use camelCase on the wire, aware UTC timestamps, ISO dates, decimal strings and explicit nullable values. Order filters include start and exclude end. SKU comparison is case-sensitive. Unknown stock and inbound quantities stay null. An empty shipment array means known empty.
- [Database models](service/app/models.py) use composite tenant keys. The extra `run_events` association scopes event lists by run. `inbound_shipments` stores individual shipments and `inventory.inbound_known` distinguishes null from an empty list. Times are stored with timezone and money uses Numeric(18,2).
- The server derives client context from the requested client and the database. The [adapter protocol](service/app/adapters/base.py) yields normalized records. The factory builds a fresh adapter for each tenant operation and configuration revision.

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
| Developer 1 | `feat/data-adapters` | Verify live Kibo reads and SKU joins against an authorized tenant. Coordinate final scheduling. |
| Developer 2 | `feat/agent-intelligence` | Maintain event discovery, mapping, orchestration, reporting and chat. Verify model access with authorized credentials. |
| Developer 3 | `feat/forecast-inventory` | Use dated order lines and inventory contracts for seasonal evidence, forecasting, restock calculations and tests. |
| Developer 4 | `feat/dashboard` | Use the generated types and fixtures for the dashboard, polling, evidence views and client-switch regression checks. |

Coordinate shared migrations and generated contract changes before merging. The nullable runs.analysis and recommendations.snapshot columns keep the existing replay compatible.
