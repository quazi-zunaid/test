# Daily analysis and provider verification

## Start a local demonstration

Use the [bootstrap instructions](../README.md#start-locally) for the database, admin account, session secret, encryption key and origin. Keep existing .env values. On first setup only, copy .env.example to .env. For the offline demonstration set these entries in .env.

```dotenv
APP_MODE=fixture
SYNTHETIC_INTELLIGENCE_ENABLED=false
SCHEDULER_ENABLED=true
SCHEDULER_DEMO_ENABLED=true
```

```sh
docker compose up --build -d --wait
docker compose ps
docker compose logs --tail 30 scheduler
```

1. Sign in at http://localhost:3000/login as the bootstrap administrator. Provision a new client with an administrator. Sign in as that user and change the temporary password. The legacy Demo Commerce replay stays manual.
2. Configure synthetic commerce with India (IN), Asia/Kolkata, INR, seed 42, three years, 100 products and reference date 2027-01-01. Validate, set the forecast horizon to 90 days, activate, synchronize and run a manual analysis.
3. Verify eight stages, the Holi evidence and the procurement totals. Ask the assistant for estimated gross sales exposure. Verify it against the dashboard for the same run.
4. In Settings or Integrations enable daily analysis at 07:30 with sync enabled and save. Select **Run scheduled check now**. This makes the client due for the dedicated worker. It uses the same claim and sync path as daily execution. The action is limited to active synthetic daily schedules, client administrators and one request per minute. Disable SCHEDULER_DEMO_ENABLED outside local testing.
5. Check the latest scheduled success, sync time, next due time and both triggers in history. Open the scheduled report. Confirm a new sync ID, the same reference date and a comparison against the manual run. Uncheck daily analysis and save to stop future work.

For automated browser verification use a disposable stack with the above configuration. Install web dependencies with `npm ci` under web using Node 22. Supply ADMIN_EMAIL and ADMIN_PASSWORD to the test process for the disposable bootstrap account. From web in PowerShell run the following with Edge installed.

```powershell
$env:TEST_ORIGIN="http://localhost:3000"
$env:TEST_BACKEND="1"
$env:TEST_SCHEDULER="1"
$env:REPORT_DEMO="1"
npm run test:browser -- --grep provision
```

## Live AI on synthetic commerce

Keep credentials exclusively on the server. Set APP_MODE=live, SYNTHETIC_INTELLIGENCE_ENABLED=true, OPENAI_API_KEY, OPENAI_MODEL and OPENAI_SEARCH_MODEL in .env. Supply a Responses model with strict function calling and structured output for OPENAI_MODEL and a web search capable Responses model for OPENAI_SEARCH_MODEL. Recreate the two processes with `docker compose up -d --force-recreate --wait service scheduler`. Requests may incur costs. Start with manual execution. The offline browser assertions assume fixed evidence and do not apply to live search.

Use a fresh client and inspect the run report and its sources. A live acceptance check requires successful provider calls, verified search citations, structured mapping batches, OpenAI step drivers and a successful summary. Check the assistant against the same saved figures. Inspect warnings and failed or cached calls before claiming live execution. A provider configuration label alone proves no request succeeded.

- The server offers only the next permitted tool in each of eight model turns. Each response is schema validated. An unavailable selector degrades to local orchestration. The server discards arbitrary model prose and renders amounts from tool outputs.
- Search corroborates upcoming dates with a second query and checks historical dates separately. Mapping uses up to two batches of 50 products per eligible event. The trace lists batch SKUs, outcomes and excluded catalog entries. Mapping never substitutes for historical sales evidence.
- The model can prioritize and phrase actions for up to 15 recommendations. Remaining actions are rendered deterministically. Check summaryProvider, providerCalls, driver, discoveryMode, mappingMode, commerceMode, calculationMode and trigger. Synthetic commerce retains the configured cutoff even with live AI. A live commerce run uses the tenant's current date.

## Operations and persistence

Compose shares the API image with `python -m app.jobs.scheduler` and waits for API health after Alembic upgrades. Both scheduler flags default to false. One APScheduler process holds a PostgreSQL advisory lock and checks due tenants every five seconds, serially. The service switch reports configuration. Use Compose status to check process liveness.

PATCH /clients/{id}/settings accepts analysisFrequency (manual or daily), executionTime (HH:MM), timezone (IANA), forecastHorizonDays, syncBeforeAnalysis and the optional requestScheduledRun flag. GET /clients/{id}/scheduler returns schedule, latest scheduled outcome, last success, failure, sync and next execution. Existing run history and reports include trigger and provenance. Client settings JSON, sync metrics, run fields and analysis JSON store this state. No migration is required.

The worker locks the client row, checks for active work and commits its sync and run with the next UTC instant. A busy tenant waits for the next poll. A missed schedule runs once on resume. A repeated local time runs once and a nonexistent time is skipped. A failed sync blocks analytics. Disabling pre-sync requires a synchronized configuration and marks reused data as partial. Restart recovery fails interrupted scheduled jobs. API recovery handles manual jobs. A failed run leaves the prior usable dashboard intact.

Risk changes require a prior successful computed snapshot with matching cutoff, catalog coverage, currency, model, policy, configuration and provider modes. A rolling live cutoff can prevent comparison. No alerts are sent. Long-running jobs may delay later tenants. Keep one scheduler and one API worker for this MVP.

## Local verification on 15 December 2026

The authenticated Edge workflow used isolated Compose ports 3300 and 8300. Manual run `simulation-4cfea1f6ccf441599bea777ea7233b1d` and scheduled run `simulation-b634fba66db64d77a09d4a282fdb0745` used synthetic commerce, offline discovery and mapping, deterministic summaries and computed analytics. Of 14,134 orders, 13,568 were eligible. The offline calendar provided Holi on 22 March 2027. Historical evidence supported 11 of 20 mapped products.

Both runs forecast 100 products, identified 34 at risk including 22 critical, recommended 2,311 units and estimated INR 2,379,551.04 in gross sales exposure. The scheduled run completed after a fresh sync at 11:34 IST. The next execution was 16 December at 07:30 IST before the test disabled scheduling. The unchanged snapshot showed no risk, quantity, deadline or exposure changes.

The public Nager.Date India requests for 2025, 2026 and 2027 returned HTTP 204. The adapter signaled partial coverage. OpenAI credentials were unavailable. SDK tests used mocked HTTP for eight tool selections, search, structured mapping and summaries. Live OpenAI behavior remains unverified.
