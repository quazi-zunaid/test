# StockSense AI · Stage 0

This local foundation serves the [Foundation Contracts](StockSense_AI_Foundation_Contracts.md) through FastAPI and a minimal Next.js client switcher. The [MVP](StockSense_AI_MVP.md) and [parallel plan](StockSense_AI_Parallel_Work_Plan.md) describe future work. The foundation contract takes precedence.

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
- Sync and run requests validate input and return 202 with stable IDs `sync-1` and `run-1`. Polling returns the completed replay immediately. The run already exists at seed time. Valid request dates, horizons and questions do not change this fixed example. Sync coverage is illustrative. Chat always returns the supplied fixture answer and no tool calls. Charts are empty.
- `APP_MODE=live` seeds client metadata only and hides any previously seeded replay. No live processing, scheduler, data generator, AI, or analytics is active. The demo date, horizon and scheduler configuration are reserved for future work. The canonical JSON files define the replay.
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

The web Dockerfile runs `npm ci` and `npm run build`. Tests use an isolated schema inside a rolled-back PostgreSQL transaction. They exercise all 17 HTTP operations, including scope, pagination, filters, validation, replay transitions and generated OpenAPI consistency. No external providers are called.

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

## Ownership after approval

| Owner | Planned branch | First handoff |
| --- | --- | --- |
| Developer 1 | `feat/data-adapters` | Verify authorized Kibo reads and SKU joins, build the larger synthetic dataset and sync, then coordinate run persistence and scheduling. |
| Developer 2 | `feat/agent-intelligence` | Verify holiday and OpenAI support, then implement discovery, mapping, orchestration, reporting and chat. |
| Developer 3 | `feat/forecast-inventory` | Use dated order lines and inventory contracts for seasonal evidence, forecasting, restock calculations and tests. |
| Developer 4 | `feat/dashboard` | Use the generated types and fixtures for the dashboard, polling, evidence views and client-switch regression checks. |

Feature modules expose typed placeholders that raise `NotImplementedError`. Keep the foundation on main until approved. Coordinate shared migrations and contract changes through one owner and integrate the workstreams on Day 2.
