# StockSense AI · Stage 1A

FastAPI now owns identity, membership, administration, integration configuration and activation. This branch includes the Agentic AI pipeline at `cc54039`. The full Next.js dashboard remains on `feat/dashboard`. The Stage 0 web shell in this checkout has no sign-in screens. Use [the API walkthrough and complete route inventory](docs/stage-1a.md) or connect the dashboard as described below.

## Start locally

Use Docker Compose v2 with Linux containers. Reserve loopback ports 8000 and 3000. Copy `.env.example` to `.env` once, preserving any existing configuration. Use a private local file or deployment secret manager. Never commit its contents.

| Variable | Purpose |
| --- | --- |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial platform account. Supply both for first boot. Choose a unique password of 10–256 characters. Remove both after creation. The same email never resets the stored password. |
| `SESSION_SECRET` | At least 32 bytes of random server-side material for session digests and CSRF signatures. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Rotation invalidates sessions. |
| `CONFIG_ENCRYPTION_KEY` | Independent URL-safe base64 encoding of 32 random bytes. Generate with `python -c "import secrets; print(secrets.token_urlsafe(32)+'=')"`. Preserve this key across restarts and backups. Missing or invalid keys block credential operations. Synthetic has no secrets. |
| `SESSION_TTL_SECONDS` | Absolute lifetime, default 28800 seconds. Range 60–2592000. |
| `APP_ORIGIN` | Exact browser origin, default `http://localhost:3000`. Use HTTPS outside localhost or loopback. Omit trailing slash. Set the same value in the Next.js proxy. |
| `APP_MODE`, `SYNTHETIC_INTELLIGENCE_ENABLED` | Use `fixture` and `false` for offline execution. Provider opt-in is described below. |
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

### Replace the development portal fixtures

1. Run the backend and database from this branch using `docker compose up -d --build --wait service`. Free port 3000 if a Stage 0 shell is running.
2. From a separate checkout of `feat/dashboard` at `cbbd328`, use Node 22, `cd web`, `npm ci` and `npm run dev -- --webpack --port 3000`. Set server-side `PORTAL_API_URL=http://127.0.0.1:8000` and `APP_ORIGIN=http://localhost:3000`. Leave `PORTAL_MODE` unset. In a shared Compose network the upstream is `http://service:8000`. Omit the fixture overlay and Node fixture server.
3. Visit [admin sign-in](http://localhost:3000/admin/login) with your bootstrap account. Create a draft and provision a unique owner email and temporary password. Sign out, visit [client sign-in](http://localhost:3000/login), change the password, configure synthetic commerce, validate, save preferences, activate and sync. Choose region IN and at least 32 forecast days for the included festival. Run analysis and open the trace. Ask the assistant why LED-001 is critical.
4. The dashboard proxy forwards cookies, Origin and X-CSRF-Token. Existing fixture accounts and JSON files are independent of this database. To use Demo Commerce, provision its owner through the admin Users tab. Platform access alone grants no tenant analysis rights.
5. During integration use the generated [TypeScript schemas](web/lib/types.ts) in place of temporary declarations in dashboard `lib/contracts.ts`. Keep routing helpers. The existing dashboard can use the generated types unchanged. The fixture-only Playwright suite expects a fixture banner, seeded passwords and a single replay step. A backend test must use provisioned accounts and the eight recorded steps.

### Persistence and safeguards

Migration [92d24c80af71](service/alembic/versions/92d24c80af71_saas.py) follows `0a4b77f5e112`. It adds `users`, `client_memberships`, `sessions`, `client_integrations`, `integration_validation_runs` and `audit_events`. Existing clients gain status, industry and creation time. Unknown creation dates remain null. Existing client settings JSON stores preferences. Integration state and revision counters persist onboarding progress. The seeded synthetic catalog retains its replay eligibility. The migration preserves business tables and analysis snapshots. Back up production databases and keys before upgrade. Downgrading removes SaaS state.

The service uses Argon2id, opaque HttpOnly SameSite=Lax cookies, session-bound CSRF signatures and exact Origin checks. HTTPS origins enable Secure cookies. Login and validation limits are process-local. Login also limits requests per immediate peer, which may be a shared proxy. Run one service process for the in-process job runner. Before scaling, add shared rate limiting, durable workers, session cleanup and managed key rotation. Deployment requires TLS and appropriate network controls. Never enable request-body or cookie logging.

AES-256-GCM binds each encrypted value to a tenant, adapter and field. Only presence flags are returned. Omission retains a same-adapter secret, replacement encrypts with a fresh nonce and null clears it. The synthetic schema accepts no secrets. Tests use an isolated descriptor to exercise encrypted writes and tamper rejection. Kibo remains unavailable. All tenant-supplied service URLs are rejected before DNS or HTTP. A future network adapter needs verified endpoints, restricted egress, address pinning and redirect policy before enabling its descriptor.

Full dataset generation and production forecasting remain separate workstreams. Sync imports a fixed scenario through the tenant adapter. The wizard stores generation preferences, lead time, safety policy, additional regions and category filters for future engines. GET settings identifies those limitations. The primary region, timezone, currency and default forecast horizon are applied where supported. Manual analysis is the only accepted frequency.

## Run and inspect a simulation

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
- Web discovery uses up to three Responses requests for candidates, a second date check by name, and past occurrences. Only inline HTTPS citation annotations on the matching line count. An upcoming web event must match region, normalized name and inclusive dates across both searches and have citations from two distinct domain groups. This is corroboration of search results. It does not independently audit the publisher's page. Tentative events are excluded from mapping. Historical dates require their own citations. The API exposes source links in the report and event list. The dashboard shows links alongside sourced results.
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

Coordinate shared migrations and generated contract changes before merging. The new nullable runs.analysis JSONB column keeps the existing replay compatible.
