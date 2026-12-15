# StockSense AI · Agentic AI and event intelligence

This branch extends [Stage 0](StockSense_AI_Foundation_Contracts.md) with a client-scoped analysis pipeline and a read-only assistant. The [MVP](StockSense_AI_MVP.md) and [parallel plan](StockSense_AI_Parallel_Work_Plan.md) describe the wider project. The Next.js shell remains minimal. Use the API or Swagger UI to run analysis and chat.

## Start with Docker Compose

Use Docker Desktop with Linux containers or Docker Engine with Compose v2. Keep ports 3000 and 8000 available. The initial build downloads images and locked packages. Leave provider settings blank. From the repository root, create the local environment once.

PowerShell
```powershell
Copy-Item .env.example .env
```

macOS or Linux
```sh
cp .env.example .env
```

Then run on either platform.

```sh
docker compose up --build -d --wait
docker compose ps
docker compose logs service
```

Open [StockSense](http://localhost:3000) and [Swagger UI](http://localhost:8000/docs). Use localhost to match the configured CORS origin. The API runs one process. Startup waits for PostgreSQL 16, migrates to Alembic head, seeds the database and starts Uvicorn. The web container waits for API readiness.

- **Demo Commerce** shows a fixture replay dated 2027-01-01, one SKU, one order, one inventory record, one simulated festival and a recommendation for 1,530 units. The arithmetic example establishes the wire format. It makes no prediction about real sales.
- **Kibo Demo** reports `not_configured`. It has empty lists and null KPIs. Provider operations return 503. A lookup for a different client's resource returns 404.
- The seed retains the original `run-1` as a contract example. Sync still replays the synthetic snapshot. Each analysis POST creates its own run and persists events, mappings, mock recommendations and an execution report. Chat reads the selected run. Charts and scheduling remain outside this workstream.
- Local trusted operator only. PostgreSQL stays inside Compose. The public ports bind to loopback. Keep secrets out of Git, client settings and public variables. Only the browser API base URL is passed to the frontend at build time. Rebuild after changing it. Before remote deployment add authentication and client membership enforcement.

Stop with `docker compose down`. The database volume persists. To repeat the idempotent seed while running, use `docker compose exec service python -m app.fixtures.seed`.

## Verify

```sh
docker compose exec service pytest -q
docker compose exec service alembic current
docker compose exec service alembic check
docker compose exec web npm run lint
docker compose build web
```

The web Dockerfile runs `npm ci` and `npm run build`. Tests use an isolated schema inside a rolled-back PostgreSQL transaction. They exercise all 18 HTTP operations, including scope, pagination, filters, validation, background analysis, model and calendar failures, citation checks, tool argument validation, mock analytics, chat and generated OpenAPI consistency. No external providers are called.

PowerShell smoke checks
```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/clients
Invoke-RestMethod http://localhost:8000/clients/demo-commerce/dashboard
Invoke-RestMethod http://localhost:8000/clients/kibo-demo/integration
Invoke-RestMethod -Method Post -Uri http://localhost:8000/clients/demo-commerce/runs -ContentType application/json -InFile contracts/fixtures/run-request.json
Invoke-RestMethod http://localhost:8000/clients/demo-commerce/runs/run-1
```

On macOS or Linux use `curl -fsS` with the same GET URLs. For POST use `curl -fsS -H 'Content-Type: application/json' --data @contracts/fixtures/run-request.json http://localhost:8000/clients/demo-commerce/runs`.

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
- Web discovery uses up to three Responses requests for candidates, a second date check by name, and past occurrences. Only inline HTTPS citation annotations on the matching line count. An upcoming web event must match region, normalized name and inclusive dates across both searches and have citations from two distinct domain groups. This is corroboration of search results. It does not independently audit the publisher's page. Tentative events are excluded from mapping. Historical dates require their own citations. The API exposes source links in the report and event list. Display those links alongside search-based results in future UI work.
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
