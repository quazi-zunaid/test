# StockSense AI — Parallel development plan
Companion to StockSense_AI_MVP.md | Three days | Four developers assumed

## 1. Shared foundation (Day 1, first 2–3 hours)
Tech lead owns scaffold and merges foundation into main. Others can inspect Kibo contracts, test AI/calendar credentials and design fixtures concurrently. Create Next.js, FastAPI, PostgreSQL, Docker Compose, env example, migrations, health endpoint, tenant-scoped models, adapter protocol and Pydantic API contracts. Agree on fixture responses for dashboard, runs, events, recommendations and chat. Verify `docker compose up --build`, health, migrations and both client IDs. Commit foundation before branching. No secrets in Git. See original MVP sections 3–5 and 12 for contracts; those remain authoritative.

## 2. Parallel ownership
| Owner | Workstream | Branch | Deliverable |
|---|---|---|---|
| Developer 1 | Data & platform integrations | feat/data-adapters | Kibo and synthetic adapters, seed generator, sync and integration status |
| Developer 2 | Event intelligence & agent orchestration | feat/agent-intelligence | Holiday API, web search, product mapping, orchestration, reports, scheduler and chat |
| Developer 3 | Forecasting & inventory analytics | feat/forecast-inventory | Pandas seasonal analysis, event uplift, forecast, stock simulation, deterministic recommendations |
| Developer 4 | Frontend & demo experience | feat/dashboard | Client switcher, dashboard, events, recommendations, evidence, run trace, chat |

Each owner writes module tests. Developer 2 has the largest integration workload; Developer 1 takes scheduler and run persistence once adapters are stable. Developer 3 takes deterministic chat tool implementations after analytics passes. Developer 4 owns demo rehearsal; all participate in integration QA. If a fifth contributor exists, assign them run API, scheduler, chat integration and end-to-end QA.

## 3. Module boundaries and handoffs
All function signatures below are conceptual; agree on concrete Pydantic types during foundation and retain original MVP contracts. Every operation receives trusted client context; do not allow the model to choose a tenant. Persist data with client_id. All timestamps carry timezone; quantities use consistent units; currencies are never aggregated across currencies.

### Developer 1 — Data & integrations
Own `adapters/`, `fixtures/`, `api/clients.py`, `api/sync.py`; later `jobs/scheduler.py` and run persistence/API with Developer 2.
- Implement base adapter, synthetic adapter, reproducible 2–3 year dataset with event-relative peaks, negative control products and stock shortages.
- Implement Kibo read-only authentication, pagination, mapping and sync from verified API contracts; no guessed endpoints. Handle token expiry, partial data and missing stock. Do not import PII.
- Expose normalized products, order lines, inventory and optional inbound/lead times to analytics. Sync idempotently; provide coverage and provenance.
- Day 1 gate: synthetic sync and sample Kibo response mapping. Day 2 gate: live Kibo sync or explicitly labeled export/degraded status, scheduler and run persistence.
- Tests: adapter contract, pagination, duplicate sync, missing inventory, cross-tenant isolation.

### Developer 2 — Event intelligence & AI
Own `integrations/`, `intelligence/mapping.py`, `orchestrator.py`, `reporting.py`, `api/events.py`, `api/chat.py`. Coordinate run API with Developer 1.
- Discover festivals via holiday API and sports/events via LLM web search. Validate dates, regions, sources, deduplicate; mark unverified events tentative. Store historical event dates where needed.
- Map candidate SKUs to events using structured output; reject unknown SKUs. Semantic relevance alone is not demand evidence.
- Build bounded tool-calling orchestrator using Developer 3 analytics and Developer 1 data. Enforce mandatory workflow stages, timeouts and partial failure status. Persist actual tool trace.
- Generate consolidated explanation from computed facts; chat uses read-only tools over persisted results. No invented numbers or event dates.
- Day 1 gate: verified event and structured mapping using fixture catalogue. Day 2 gate: full run and summary. Day 3: chat and failure paths.
- Tests: invalid dates, unknown SKUs, provider failure, tool bounds, prompt injection, tenant scope.

### Developer 3 — Analytics
Own `intelligence/seasonal.py`, `forecast.py`, `inventory.py`, deterministic analytical tools in `tools.py` (coordinate shared registry with Developer 2).
- Work against fixture data from the shared contract immediately; do not wait for Kibo.
- Aggregate historical order quantities, compare event-relative windows with matched baselines, estimate seasonal uplift and trend; avoid double counting. Report insufficient history rather than fabricating a forecast.
- Forecast demand using the original MVP statistical approach; backtest with historical holdout and report error/coverage.
- Calculate shortage, restock, stockout timing, procurement deadline and gross sales at risk using available stock, eligible inbound, buffer and lead time. Missing values must be explicit assumptions or unknowns.
- Day 1 gate: seasonal baseline and fixture tests. Day 2 morning: tested forecast and inventory outputs; afternoon: integrate tools. Day 3: chat what-if calculations and verification.
- Tests: zero demand, insufficient history, late inbound, no stock, safety buffer, no uplift, currency and exact arithmetic.

### Developer 4 — Frontend
Own `web/` after shared scaffold.
- Build client switcher and integration status, KPI cards, upcoming events with source links, risk table, forecast evidence drawer, run progress and chat panel.
- Use agreed mock API responses on Day 1; replace with real endpoints on Day 2. Never show mocks as live data.
- Poll run status, handle empty/partial/stale/error states, cancel stale requests on client switch. Keep all query keys client-scoped.
- Day 1 gate: navigable dashboard with fixtures. Day 2 gate: live synthetic workflow. Day 3: Kibo switch, chat, responsive polish and demo rehearsal.
- Tests: switching clients, run polling, failure states, matching dashboard/chat values.

## 4. Integration contracts and dependency order
| Producer | Consumer | Handoff |
|---|---|---|
| Data adapters | Analytics, AI | Normalized client-scoped product/order/inventory fixture and query interface |
| Event discovery | Analytics | Verified event ID, region, upcoming and historical date windows, source |
| Mapping | Analytics | Valid SKU/event candidates with relevance rationale |
| Analytics | AI, UI | Forecast and recommendation records with assumptions, evidence and confidence/coverage |
| Orchestrator | UI | Persisted run ID, status, stage, progress, summary and evidence references |
| Run service | Scheduler | Same start-run operation for manual and scheduled execution |

Day 1: use shared fixtures to unblock all consumers. Day 2 morning: replace fixture interfaces with real modules. Day 2 afternoon: integrate full synthetic workflow. Day 3: Kibo, scheduler, chat, regression and presentation. API contract changes require owner agreement and simultaneous fixture/type updates.

## 5. Three-day checkpoints
| Time | Gate |
|---|---|
| Day 1 +3h | Foundation merged; branches and contracts ready |
| Day 1 end | Synthetic sync, event discovery, analytics baseline, mock dashboard |
| Day 2 midday | Forecast and inventory tests pass; mapping and data modules integrated |
| Day 2 end | Complete synthetic run visible in UI, Kibo status truthful, scheduler wired |
| Day 3 morning | Chat, scheduled run, tenant isolation and Kibo smoke test |
| Day 3 midday | Feature freeze; only critical fixes thereafter |
| Day 3 afternoon | Rehearse five-minute demo, record backup, verify clean startup |

Merge small PRs continuously; rebase on main before integration. Foundation owner reviews shared schemas/migrations. Avoid simultaneous edits to main.py, schemas.py and models.py; nominate one owner for shared changes. Hold 10-minute integration checkpoints morning and afternoon. Do not leave first end-to-end integration until Day 3.

## 6. Coding-agent prompt (give each developer their own workstream)
Read StockSense_AI_MVP.md and StockSense_AI_Parallel_Work_Plan.md. Implement only the workstream assigned to me: [OWNER / WORKSTREAM]. Inspect the merged foundation and shared contracts first. Work on my feature branch. Use agreed fixtures to avoid waiting for other modules. Do not change shared schemas or other owners' files without coordination. Implement incrementally, run module tests, document commands and blockers, and report the handoff interface. Never invent Kibo API contracts or silently substitute synthetic data. Stop after the workstream acceptance criteria pass.

## 7. Scope protection
If time is short, reduce event count, chart complexity and chat history before cutting core capabilities. Keep one verified event, one evidence-backed restock recommendation, two client configurations, one scheduled execution and one grounded chat question. Kibo access/history and event provider availability are unverified dependencies. The plan assumes four contributors and roughly eight hours per day; adjust ownership if team size differs. No claim of live integration until tested.
