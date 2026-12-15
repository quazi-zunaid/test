# StockSense AI — Foundation, data models and API contracts

**Codex implementation brief | Stage 0 only | Three-day Trikathon**

Read alongside StockSense_AI_MVP.md and StockSense_AI_Parallel_Work_Plan.md. This document supersedes their abbreviated schemas and API contracts, not their business scope. All examples are synthetic contract fixtures unless explicitly stated. No external API has been called or verified. Do not implement guessed Kibo endpoints. Stop after the foundation acceptance gate; feature owners implement business modules afterward.

## 1. Stack and repository

Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 16, httpx, Pandas, NumPy, OpenAI Python SDK, APScheduler 3.x, pytest; Node 22, Next.js App Router, TypeScript, Tailwind, Recharts. Use npm lockfile and resolved Python dependency lock. Single backend process; no Redis, MCP, vector DB or separate worker for this demo.

```text
stocksense/
  compose.yaml
  .env.example
  .gitignore
  README.md
  Makefile (optional; provide Windows-compatible commands too)
  contracts/
    openapi.json
    fixtures/{clients,products,orders,inventory,events,dashboard,runs,recommendations,chat}.json
    external/{kibo,holiday,openai}/README.md
  service/
    Dockerfile
    requirements.txt
    alembic.ini
    alembic/versions/
    app/
      main.py
      config.py
      db.py
      models.py
      schemas.py
      dependencies.py
      api/{health,clients,sync,events,runs,dashboard,recommendations,chat}.py
      adapters/{base,factory,kibo,synthetic}.py
      integrations/{holidays,web_search,llm}.py
      intelligence/{mapping,seasonal,forecast,inventory,tools,orchestrator,reporting}.py
      jobs/scheduler.py
      fixtures/{seed,generate}.py
    tests/{test_contracts,test_tenant_scope,test_health}.py
  web/
    Dockerfile
    app/{layout,page}.tsx
    components/ClientSwitcher.tsx
    lib/{api,types}.ts
    package.json
```

## 2. Bootstrap configuration files

Create `.env.example` (copy to `.env`, never commit secrets):

```dotenv
POSTGRES_DB=stocksense
POSTGRES_USER=stocksense
POSTGRES_PASSWORD=local_demo_only
DATABASE_URL=postgresql+psycopg://stocksense:local_demo_only@db:5432/stocksense
APP_MODE=fixture
CORS_ORIGINS=["http://localhost:3000"]
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_SEARCH_MODEL=
HOLIDAY_BASE_URL=https://date.nager.at/api/v3
KIBO_BASE_URL=
KIBO_AUTH_URL=
KIBO_CLIENT_ID=
KIBO_CLIENT_SECRET=
KIBO_TENANT_ID=
KIBO_SITE_ID=
KIBO_CATALOG_ID=
KIBO_MASTER_CATALOG_ID=
KIBO_ORDER_PATH=
KIBO_PRODUCT_PATH=
KIBO_INVENTORY_PATH=
KIBO_REGION=US
DEMO_REGION=IN
FORECAST_HORIZON_DAYS=90
SCHEDULER_ENABLED=false
ANALYSIS_TIMEZONE=Asia/Kolkata
DEMO_AS_OF=2027-01-01
```

`APP_MODE=fixture` is a clearly labeled replay, not a live integration. The demo as-of date is simulated; live runs use actual current date. Missing provider credentials must not prevent fixture startup. Never expose secrets via NEXT_PUBLIC variables or client settings. Local trusted operator only; bind published ports to loopback. Remote deployment requires authentication and authorized client membership checks before exposure.

`compose.yaml` starter:

```yaml
services:
  db:
    image: postgres:16
    env_file: .env
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: [CMD-SHELL, 'pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB']
      interval: 5s
      timeout: 3s
      retries: 20
  service:
    build: ./service
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
    ports: ['127.0.0.1:8000:8000']
    command: sh -c 'alembic upgrade head && python -m app.fixtures.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000'
  web:
    build:
      context: ./web
      args:
        NEXT_PUBLIC_API_BASE_URL: ${NEXT_PUBLIC_API_BASE_URL:-http://localhost:8000}
    ports: ['127.0.0.1:3000:3000']
    depends_on: [service]
volumes:
  pgdata:
```

Backend Dockerfile: `FROM python:3.12-slim`, WORKDIR /app, copy requirements, pip install, copy service files. Frontend Dockerfile: Node 22 image, npm ci, copy files, declare ARG and ENV NEXT_PUBLIC_API_BASE_URL before npm run build, CMD npm start -- --hostname 0.0.0.0. Add .dockerignore for .env, node_modules, .next, venv and caches. Seed is idempotent and fixture-only; in live mode seed only client metadata. Browser calls API via configured public URL; do not use Docker service hostname in browser.

## 3. Canonical conventions

All JSON keys are camelCase; Python uses snake_case with Pydantic aliases and serialization by alias. DB columns snake_case. IDs are nonempty strings (UUID or stable external IDs); SKU is sellable variant code, case preserved. Dates ISO YYYY-MM-DD; timestamps ISO 8601 UTC. Date ranges use start inclusive/end exclusive for order queries; event endDate inclusive. Quantities integer units >=0 except signed net demand is not allowed (returns bounded by original fulfilled quantity). Money is decimal string, ISO 4217 currency. Null means unknown, never zero. All fields listed below required unless marked optional; nullable fields explicitly accept null. Unknown external fields may be ignored only at adapter boundary; canonical schemas reject unexpected fields. No customer PII. Tenant/client scope is injected by server, not accepted from model or external payload. All examples use demo-commerce, INR and a simulated 2027-01-01 date.

## 4. Normalized adapter contracts

### 4.1 Product

```json
{"clientId":"demo-commerce","sku":"LED-001","externalProductId":"p-001","name":"LED Decorative Lights","description":"Festive string lights","category":"Decorations","categoryPath":["Home","Decorations"],"active":true,"unitPrice":"500.00","currency":"INR","unitOfMeasure":"EA","updatedAt":"2027-01-01T00:00:00Z"}
```

clientId, sku, externalProductId, name, category, unitOfMeasure, currency: string; description: string|null; categoryPath: string[]; active: boolean; unitPrice: decimal|null; updatedAt: timestamp|null. Primary key (clientId,sku). Category may be `Uncategorized` if absent. Never infer currency from region.

### 4.2 Order and order line

```json
{"clientId":"demo-commerce","externalOrderId":"ord-1001","orderedAt":"2026-10-20T10:00:00Z","updatedAt":"2026-10-21T10:00:00Z","status":"completed","region":"IN","currency":"INR","isTest":false,"lines":[{"externalLineId":"line-1","sku":"LED-001","orderedQty":5,"cancelledQty":1,"returnedQty":1,"netQty":3,"unitPrice":"500.00"}]}
```

Order fields: clientId/externalOrderId/region/currency strings (region nullable), orderedAt timestamp, updatedAt nullable timestamp, status enum pending|confirmed|completed|cancelled|unknown, isTest boolean|null, lines OrderLine[]. Line fields: externalLineId/sku strings; orderedQty integer; cancelledQty/returnedQty nullable integer; netQty nullable integer; unitPrice nullable decimal. `netQty=orderedQty-cancelledQty-returnedQty` only if both adjustments known and non-overlapping. Otherwise null or use a verified provider net quantity; document mapping. Exclude cancelled/test orders, pending and unknown statuses from forecast; report unknown test status and adjustment coverage. Returns attributed to original order for MVP. Upsert order and replace its line set transactionally. PK order (clientId,externalOrderId); line (clientId,externalOrderId,externalLineId).

### 4.3 Inventory and inbound

```json
{"clientId":"demo-commerce","sku":"LED-001","locationId":"WH-01","availableQty":450,"onHandQty":480,"reservedQty":30,"incomingQty":0,"incomingEta":null,"inboundShipments":[],"leadDays":14,"leadTimeSource":"assumption","observedAt":"2027-01-01T00:00:00Z"}
```

clientId/sku/locationId strings; availableQty/onHandQty/reservedQty/incomingQty nullable nonnegative integers; incomingEta nullable date; inboundShipments nullable array of `{shipmentId:string,quantity:int,eta:date|null,status:confirmed|tentative|unknown}`; leadDays nullable integer; leadTimeSource enum confirmed|assumption|unknown; observedAt timestamp. PK (clientId,sku,locationId). availableQty means sellable stock after reservations; do not subtract reservedQty again. If only onHand/reserved are known, derive available only if provider semantics verified. Inbound array authoritative when present; aggregate fields informational and must not be added twice. Unknown inbound null differs from known empty array. Count only confirmed inbound arriving before the relevant demand/stockout date; simulate daily. Deduplicate shared pools and locations. If inventory missing, do not produce definitive shortage. Use consistent EA units; unsupported units flagged.

### 4.4 Adapter protocol and pagination

```python
from typing import Protocol, AsyncIterator
from datetime import datetime
from app.schemas import Product, Order, Inventory
class CommerceAdapter(Protocol):
    async def check_connection(self) -> dict: ...
    def get_products(self) -> AsyncIterator[Product]: ...
    def get_orders(self, start: datetime, end: datetime) -> AsyncIterator[Order]: ...
    def get_inventory(self) -> AsyncIterator[Inventory]: ...
```

Concrete async generators yield one normalized object at a time. Factory receives trusted ClientContext; credentials resolved server-side. Provider pagination internal to adapter; use cursor or offset as verified. Fail explicitly on repeated cursor, invalid SKU or partial coverage. Sync records resource counts, coverageStart/End, warnings and sourceMode; stage inventory snapshot before replacing old data; never delete old snapshot on failed fetch. Foundation synthetic adapter reads fixture files; Kibo adapter raises typed NotConfigured until verified. No fake Kibo success.

## 5. Database and additional domain models

Use migrations, foreign keys including client_id on business relations, unique indexes and UTC timestamps. Store decimal Numeric(18,2). JSONB only for flexible evidence/settings/trace. Models below use canonical API names; add createdAt/updatedAt internally as appropriate.

| Table | Fields and types beyond adapter models | Key |
|---|---|---|
| clients | id:string,name:string,adapterType:kibo/synthetic,region:string,timezone:string,currency:string,settings:object (no secrets) | id |
| products | Product | clientId,sku |
| orders | Order excluding lines | clientId,externalOrderId |
| order_lines | OrderLine plus clientId,externalOrderId | clientId,externalOrderId,externalLineId |
| inventory | Inventory | clientId,sku,locationId |
| sync_jobs | id,clientId,status,sourceMode,startedAt,endedAt,coverageStart,coverageEnd,counts JSON,warnings JSON,error JSON nullable | clientId,id |
| events | Event below | clientId,id; unique clientId,eventKey |
| event_products | clientId,eventId,sku,relevance enum high/medium/low,reason:string,evidenceStatus enum hypothesis/supported/unsupported/insufficient | clientId,eventId,sku |
| runs | id,clientId,status,stage,progress:int,asOf:date,trigger:manual/scheduled,sourceMode,startedAt,endedAt,error nullable,trace JSON | clientId,id |
| recommendations | Recommendation below | clientId,runId,sku (one consolidated row per SKU) |

Event fixture (historical dates and future event are simulated, not official):

```json
{"id":"evt-demo-1","clientId":"demo-commerce","eventKey":"demo-festival-IN-2027","name":"Demo Festival","type":"festival","region":"IN","startDate":"2027-02-01","endDate":"2027-02-06","verified":false,"sourceMode":"fixture","sources":[{"url":null,"title":"Synthetic event fixture","retrievedAt":"2027-01-01T00:00:00Z"}],"historicalOccurrences":[{"startDate":"2025-02-01","endDate":"2025-02-06","sourceUrl":null},{"startDate":"2026-02-01","endDate":"2026-02-06","sourceUrl":null}]}
```

Event fields: id/clientId/eventKey/name/region strings; type festival|sports|season|commercial|other; startDate/endDate nullable dates for tentative events; verified boolean; sourceMode fixture|live|export|cached; sources array of url nullable, title string, retrievedAt timestamp; historicalOccurrences array of startDate/endDate dates and sourceUrl nullable. Live unverified events excluded from dated procurement; fixture events eligible only in labeled simulation.

Recommendation fixture (all values synthetic):

```json
{"id":"rec-1","clientId":"demo-commerce","runId":"run-1","sku":"LED-001","productName":"LED Decorative Lights","eventIds":["evt-demo-1"],"baselineQty":720,"forecastQty":1800,"preWindowDemand":0,"availableQty":450,"eligibleIncoming":0,"shortageQty":1350,"safetyStockQty":180,"restockQty":1530,"orderBy":"2027-01-18","risk":"critical","confidence":"medium","revenueAtRisk":"675000.00","currency":"INR","explanation":"Fixture: projected demand exceeds available stock.","evidence":{"baselineDailyRate":36,"windowDays":20,"uplift":2.5,"usableOccurrences":2,"coverageDays":730,"assumptions":["10% safety stock","14-day assumed lead time","zero pre-window demand for this arithmetic fixture"],"sourceMode":"fixture"}}
```

IDs and names strings; eventIds string[]; baselineQty,forecastQty,preWindowDemand,availableQty,eligibleIncoming,shortageQty,safetyStockQty,restockQty nullable nonnegative integers; orderBy nullable date; risk critical|high|medium|low|unknown; confidence high|medium|low|unknown (evidence label); revenueAtRisk nullable decimal; currency string; explanation string; evidence object typed with fields above (numeric fields nullable when unknown). The fixture is for contract/arithmetic testing, not a realistic timeline forecast. Analytics owner must calculate pre-window demand and daily stock trajectory, not copy fixture numbers. Forecast qty covers event window only; shortage includes pre-window demand; safety stock is 10% of forecast for demo; no double counting overlapping events. Revenue at risk is gross potential sales, not profit or guaranteed loss.

## 6. Internal HTTP API — freeze before branching

No /api prefix (consistent with original MVP). JSON response examples below are the source of truth for fixture handlers. GET list responses use `{items,total,limit,offset}`; default limit 50 max 200. Errors use `{code,message,retryable}` with 400 invalid input, 404 unknown client/resource, 409 active run/sync conflict, 422 validation, 503 provider unavailable. Override FastAPI validation handler for consistent shape. All client routes resolve trusted client context; cross-client resource IDs return 404. Fixture mode can mutate local job status only, never external data. Implement all routes and response models now; feature owners replace fixture services later.

### GET /health
Response:
```json
{
  "status": "ok",
  "database": "ok",
  "mode": "fixture"
}
```

### GET /clients
Response:
```json
{
  "items": [
    {
      "id": "demo-commerce",
      "name": "Demo Commerce",
      "adapterType": "synthetic",
      "region": "IN",
      "timezone": "Asia/Kolkata",
      "currency": "INR",
      "integrationStatus": "ready",
      "sourceMode": "fixture",
      "lastSyncAt": null
    },
    {
      "id": "kibo-demo",
      "name": "Kibo Demo",
      "adapterType": "kibo",
      "region": "US",
      "timezone": "America/New_York",
      "currency": "USD",
      "integrationStatus": "not_configured",
      "sourceMode": "live",
      "lastSyncAt": null
    }
  ],
  "total": 2,
  "limit": 50,
  "offset": 0
}
```

### GET /clients/{id}/integration
Response:
```json
{
  "clientId": "demo-commerce",
  "status": "ready",
  "sourceMode": "fixture",
  "lastSyncAt": null,
  "counts": {
    "products": 1,
    "orders": 1,
    "inventory": 1
  },
  "coverageStart": null,
  "coverageEnd": null,
  "warnings": []
}
```

### POST /clients/{id}/sync (202)
Request:
```json
{
  "start": "2025-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z"
}
```
Response:
```json
{
  "jobId": "sync-1",
  "status": "queued",
  "clientId": "demo-commerce"
}
```

### GET /clients/{id}/sync/{jobId}
Response:
```json
{
  "jobId": "sync-1",
  "clientId": "demo-commerce",
  "status": "completed",
  "sourceMode": "fixture",
  "counts": {
    "products": 1,
    "orders": 1,
    "inventory": 1
  },
  "coverageStart": "2025-01-01",
  "coverageEnd": "2026-12-31",
  "warnings": [
    "Fixture coverage metadata only; not actual full history"
  ],
  "error": null
}
```

### POST /clients/{id}/runs (202)
Request:
```json
{
  "horizonDays": 90,
  "asOf": "2027-01-01"
}
```
Response:
```json
{
  "runId": "run-1",
  "clientId": "demo-commerce",
  "status": "queued"
}
```

### GET /clients/{id}/runs/{runId}
Response:
```json
{
  "runId": "run-1",
  "clientId": "demo-commerce",
  "status": "completed",
  "stage": "summary",
  "progress": 100,
  "trigger": "manual",
  "sourceMode": "fixture",
  "asOf": "2027-01-01",
  "startedAt": "2027-01-01T00:00:00Z",
  "endedAt": "2027-01-01T00:00:01Z",
  "trace": [
    {
      "tool": "fixture_replay",
      "status": "completed",
      "durationMs": 1,
      "resultCount": 1
    }
  ],
  "error": null
}
```

### GET /clients/{id}/runs
Response:
```json
{
  "items": [
    {
      "runId": "run-1",
      "status": "completed",
      "trigger": "manual",
      "sourceMode": "fixture",
      "asOf": "2027-01-01"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

### GET /clients/{id}/dashboard
Response:
```json
{
  "clientId": "demo-commerce",
  "runId": "run-1",
  "sourceMode": "fixture",
  "asOf": "2027-01-01",
  "stale": false,
  "kpis": {
    "upcomingEvents": 1,
    "atRiskSkus": 1,
    "recommendedUnits": 1530,
    "revenueAtRisk": "675000.00",
    "currency": "INR"
  },
  "coverage": {
    "products": 1,
    "orders": 1,
    "inventory": 1
  },
  "summary": "Synthetic fixture recommendation.",
  "nextScheduledRunAt": null
}
```

### POST /clients/{id}/chat
Request:
```json
{
  "question": "Why is LED-001 critical?",
  "runId": "run-1"
}
```
Response:
```json
{
  "answer": "Fixture: projected demand is 1800 units and available stock is 450 units.",
  "sourceMode": "fixture",
  "runId": "run-1",
  "evidence": [
    {
      "recommendationId": "rec-1",
      "sku": "LED-001",
      "eventId": "evt-demo-1"
    }
  ],
  "toolCalls": []
}
```

### GET /clients/{id}/scheduler
Response:
```json
{
  "enabled": false,
  "lastRunAt": null,
  "nextRunAt": null,
  "timezone": "Asia/Kolkata"
}
```

### GET /clients/{id}/events
Return list envelope containing full Event objects from section 5. Filter by runId optional (otherwise latest successful run), type and verified optional. Example: `{"items": [<Event fixture from section 5>], "total":1,"limit":50,"offset":0}`. Codex must expand the referenced object into valid JSON fixture, not leave angle-bracket placeholders.

### GET /clients/{id}/recommendations
Same envelope with full Recommendation objects from section 5. Query: runId optional, eventId optional, risk optional, sku optional, limit, offset. One consolidated recommendation per SKU.

### GET /clients/{id}/recommendations/{sku}
Response contains `recommendation` (full section 5 object), `history` array of `{date,netQty}`, `forecast` array of `{date,quantity}`, `stockTimeline` array of `{date,projectedAvailableQty}` (signed integer allowed for unmet demand), all empty in foundation if not computed. Query runId optional. Never fabricate chart data for live clients.

### GET /clients/{id}/products; GET /clients/{id}/orders; GET /clients/{id}/inventory
Each returns list envelope with respective complete normalized objects in section 4. Orders accept start/end timestamp filters. Products and inventory accept sku filter. These read-only diagnostic APIs are useful for adapter QA. No PII. Expand all referenced objects in actual JSON fixtures.

### Shared state enums and input validation
Job/run status queued|running|completed|partial|failed. Stage queued|sync|discovery|mapping|forecast|inventory|summary|done. Progress 0–100. Integration status ready|not_configured|error|partial. Error example `{"code":"KIBO_NOT_CONFIGURED","message":"Kibo credentials or verified API paths missing","retryable":false}`. Error field null or error object. Timestamps nullable until known. Run request horizonDays integer 1–180 default 90; asOf optional only permitted in fixture/replay mode. Chat question 1–2000 characters; runId optional. Source mode fixture|live|export|cached. For live clients without results return empty lists, null KPIs/runId and explanatory status, not demo fixtures. Fixture trace explicitly says replay; do not simulate genuine tool calls. A 202 fixture job may transition immediately to completed after persisted fixture load; live unfinished endpoints return 501 with NOT_IMPLEMENTED or 503 for missing config.

## 7. External APIs and sample payloads

External examples below are illustrative protocol shapes, not captured responses. Confirm exact provider SDK version, tool availability and schemas before implementation. Keep raw fixtures separate from canonical fixtures. No network calls during foundation tests.

### 7.1 Kibo authentication and reads (Developer 1)

Configure KIBO_AUTH_URL and three resource paths only after inspecting authorized tenant documentation/Postman. Do not assume a particular grant type or token header. Record the actual HTTP method, URL, required headers, query params, pagination, response and error sample for each resource in contracts/external/kibo. Common context headers to verify: x-vol-tenant, x-vol-site, x-vol-catalog, x-vol-master-catalog. Cache token according to verified expiry. No writes.

Illustrative raw mapping fixtures — these are **not Kibo API schemas** and must not be used as production parsers:
```json
{"token":"REDACTED","expiresInSeconds":3600}
```
```json
{"items":[{"id":"p-001","code":"LED-001","title":"LED Decorative Lights","category":"Decorations","price":500,"active":true}],"nextCursor":null}
```
```json
{"items":[{"id":"ord-1001","submittedAt":"2026-10-20T10:00:00Z","status":"completed","currency":"INR","lines":[{"id":"line-1","productCode":"LED-001","quantity":5,"cancelled":1,"returned":1,"price":500}]}],"nextCursor":null}
```
```json
{"items":[{"productCode":"LED-001","location":"WH-01","available":450,"onHand":480,"reserved":30}],"nextCursor":null}
```
Map raw product code -> sku; order submitted date -> orderedAt; line variant code -> sku; sellable quantity -> availableQty. Verify status and return semantics, currency, location, pagination and timestamps. If inbound/lead time absent set null. Do not store access tokens in fixtures. Obtain actual redacted samples for token, product list, order list, inventory list, next page and error (401/429). No live Kibo acceptance until one SKU joins across all three resources.

### 7.2 Holiday provider (Developer 2)
Candidate Nager.Date: GET https://date.nager.at/api/v3/PublicHolidays/{year}/{countryCode}. Example response shape (illustrative US holiday):
```json
[{"date":"2027-01-01","localName":"New Year's Day","name":"New Year's Day","countryCode":"US","fixed":true,"global":true,"counties":null,"launchYear":null,"types":["Public"]}]
```
Check supported countries; India and Diwali coverage not assumed. Query current and next year as needed; filter horizon and regional subdivisions. Normalize into Event with source URL and retrieval time. For unsupported country or missing festivals, web search fallback; cache and label stale results. 404/429/5xx handled as partial failure, not empty verified calendar.

### 7.3 OpenAI Responses API (Developer 2)
Use Python SDK `client.responses.create` / supported structured parsing helper. Model IDs supplied in env. Examples conceptual SDK/REST payloads; verify actual model/tool support. API key server-side. For search, use supported web search tool and retain actual URL citations, not model-invented links.
```json
{"model":"<OPENAI_SEARCH_MODEL>","tools":[{"type":"web_search"}],"input":"Discover upcoming public events for region IN within supplied dates. Return dates and source evidence; do not guess."}
```
Illustrative response subset:
```json
{"id":"resp_fixture","status":"completed","output":[{"type":"web_search_call","id":"ws_fixture","status":"completed"},{"type":"message","role":"assistant","content":[{"type":"output_text","text":"Event evidence requires validation.","annotations":[]}]}]}
```
Empty annotations do not verify any event. Parse actual annotations/source records, validate dates and region. Search results untrusted. Structured product mapping uses strict JSON schema/Pydantic, output example:
```json
{"eventId":"evt-demo-1","matches":[{"sku":"LED-001","relevance":"high","reason":"Decorative lighting may be relevant to a festival."}]}
```
Reject unknown SKUs; relevance is hypothesis. For function calling, example tool definition and response item:
```json
{"type":"function","name":"get_sku_forecast","description":"Read a persisted SKU forecast","parameters":{"type":"object","properties":{"sku":{"type":"string"}},"required":["sku"],"additionalProperties":false},"strict":true}
```
```json
{"type":"function_call","call_id":"call_fixture","name":"get_sku_forecast","arguments":"{\"sku\":\"LED-001\"}"}
```
Return tool output via `function_call_output` with matching call_id and JSON serialized result. Preserve provider-required previous response context. No clientId argument exposed to model; server binds tenant. Bound tool rounds and timeout. Summary structured output `{summary:string,actions:[{recommendationId:string,reason:string}]}`; numbers rendered from computed facts. Handle refusal, invalid JSON, incomplete response, 429, timeout. Fixture mode never calls provider.

## 8. Internal Python module handoffs

Define Pydantic input/output schemas and stub signatures now; owners implement later. All methods receive trusted client context and typed input. Use async for I/O, sync for Pandas computations (offload heavy work).

| Module | Signature / output | Owner |
|---|---|---|
| adapters | protocol in section 4 | Dev 1 |
| sync | sync_client(context,start,end) -> SyncJob | Dev 1 |
| holidays | discover_holidays(context,as_of,horizon) -> list[Event] | Dev 2 |
| web_search | discover_events(context,as_of,horizon,categories) -> list[Event] | Dev 2 |
| mapping | map_products(event,products) -> list[EventProduct] | Dev 2 |
| seasonal | analyze_history(order_lines,event,coverage) -> SeasonalEvidence | Dev 3 |
| forecast | forecast_demand(evidence,as_of,event) -> Forecast | Dev 3 |
| inventory | calculate_restock(forecast,inventory,policy) -> Recommendation | Dev 3 |
| orchestrator | run_analysis(context,run_id) -> Run | Dev 2 |
| reporting | summarize(recommendations) -> Summary | Dev 2 |
| scheduler | trigger_due_runs() -> list[str] | Dev 1 |
| chat | answer(context,question,run_id) -> ChatResponse | Dev 2 |

SeasonalEvidence: sku, eventId, baselineDailyRate nullable float, uplift nullable float, usableOccurrences int, coverageDays int, confidence enum, assumptions string[], history array of date/netQty. Forecast: sku,eventIds,windowStart,windowEnd,baselineQty,forecastQty,preWindowDemand, daily array date/quantity, evidence. Policy: safetyStockPct decimal default 10, assumedLeadDays int default 14. Use canonical Recommendation from section 5. No LLM arithmetic. Foundation stubs must raise NotImplementedError when invoked outside fixture mode; never return invented live results.

## 9. Codex execution order (foundation only)

1. Inspect repository and existing documents. If empty initialize Git; scaffold directories, Next.js and FastAPI. Do not overwrite existing work. Create .env.example, Dockerfiles, Compose, README and gitignore.
2. Implement settings, DB connection, Pydantic canonical schemas and SQLAlchemy models. Generate and inspect initial Alembic migration with composite tenant keys and indexes.
3. Implement adapter protocol, factory, synthetic fixture reader and explicit Kibo not-configured stub. Seed two client records, synthetic product/order/inventory/event/run/recommendation fixtures. Keep Kibo empty. Seed idempotently.
4. Implement all internal API routes with typed response models, error handler and tenant context. Fixture handlers read persisted fixture data or explicit fixture files. Generate OpenAPI JSON and TypeScript types from it; commit both. Add fixture response validation tests for every endpoint.
5. Implement minimal Next.js shell with client switcher, health and integration status, source-mode banner and one fixture KPI. No polished dashboard yet. Use API wrapper and typed responses. Cancel stale requests on switch.
6. Create module stubs and README ownership map. Run tests and smoke commands. Report actual results, unresolved dependencies and exact next tasks. STOP; do not implement forecasting, AI or live adapters yet.

## 10. Run and acceptance gate

```bash
# Copy .env.example to .env (PowerShell: Copy-Item .env.example .env)
docker compose up --build -d
docker compose ps
docker compose logs service
docker compose exec service pytest -q
docker compose exec service alembic current
curl http://localhost:8000/health
curl http://localhost:8000/clients
curl http://localhost:8000/clients/demo-commerce/dashboard
```
Open http://localhost:3000 and http://localhost:8000/docs. On PowerShell use curl.exe or Invoke-RestMethod. Test web npm run build and lint via npx eslint . if no lint script. Export OpenAPI from app.openapi() or running endpoint. Tests: schema aliases/decimal serialization, invalid quantity, missing inventory, duplicate seed, all route examples validate, unknown client, cross-client run/sku access, Kibo no fixture leakage, consistent errors, fixture job transitions, no secrets in client payload. Verify DB migrations on fresh volume; do not delete existing volumes without approval. No tests have been executed by the author of this brief.

Foundation done only when all checks pass, both clients visible, synthetic fixture API works, Kibo truthfully unconfigured, OpenAPI and fixtures committed, README reproducible. Merge foundation into main; then branch feat/data-adapters, feat/agent-intelligence, feat/forecast-inventory, feat/dashboard. Changes to shared schemas require coordination and regenerated types/fixtures. Start integration on Day 2. If setup exceeds 3 hours, cut UI polish and optional diagnostics before cutting tenant isolation or contract tests.
