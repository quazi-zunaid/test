# Stage 1A API and integration guide

See [setup and environment variables](../README.md), [OpenAPI](../contracts/openapi.json) and [generated types](../web/lib/types.ts). The following 41 operations are relative to the FastAPI origin. The dashboard uses the same paths with a same-origin `/api` prefix.

## Operation inventory

| Access | Methods and paths |
| --- | --- |
| Public | GET `/health`, GET `/auth/csrf`, POST `/auth/login` |
| Session including temporary credentials | GET `/auth/me`, POST `/auth/logout`, POST `/auth/change-password` |
| Platform administrator | GET `/admin/dashboard`, GET `/admin/settings` |
| Platform administrator | GET and POST `/admin/clients`, GET and PATCH `/admin/clients/{id}` |
| Platform administrator | GET and POST `/admin/clients/{id}/users`, GET `/admin/clients/{id}/sync`, GET `/admin/clients/{id}/runs` |
| Signed in with permanent password | GET `/adapters`, GET `/adapters/{type}/schema`, GET `/clients` (memberships only) |

Each of the remaining operations starts with `/clients/{id}`. A platform administrator needs an explicit client membership to use them.

| Access | Methods and suffixes |
| --- | --- |
| Member including draft | GET and PATCH `/settings`, GET and PUT `/integration`, POST `/integration/validate`, POST `/integration/activate` |
| Active member | GET `/products`, GET `/orders`, GET `/inventory`, GET `/events`, GET `/dashboard` |
| Active member | GET and POST `/sync`, GET `/sync/{jobId}` |
| Active member | GET and POST `/runs`, GET `/runs/{runId}`, GET `/runs/{runId}/report`, GET `/scheduler` |
| Active member | GET `/recommendations`, GET `/recommendations/{sku}`, POST `/chat` |

Operational history returns paginated IDs, times, state and source mode. Reports, chat, stock and recommendation details stay tenant-scoped. Forecast evidence is embedded in the recommendation and analysis contracts. No standalone forecasting route exists. Paged endpoints use `limit` and `offset`. The platform client list returns all summaries with `nextCursor: null`.

## Request walkthrough

All payloads below are illustrative. Retain server cookies in one cookie jar per account. For every POST, PUT or PATCH, first call GET `/auth/csrf`. Send the returned `csrfToken` as `X-CSRF-Token`, include the exact `Origin` configured in APP_ORIGIN and use JSON. Refresh after sign-in or password rotation. The dashboard already does this. Keep secrets out of URLs, browser storage and logs.

1. POST `/auth/login` using the bootstrapped administrator.

```json
{"email":"operator@example.test","password":"<bootstrap password>"}
```

A successful response sets the session cookie. GET `/auth/me` returns the same identity shape.

```json
{"userId":"37053ae7-7f9e-4707-ab69-fb62fd6dfb54","email":"operator@example.test","platformRole":"platform_admin","memberships":[],"mustChangePassword":false}
```

2. POST `/admin/clients` and retain the returned client ID. This creates a draft with an unconfigured integration. PATCH the detail path to edit business fields or disable access with `{"status":"disabled"}`. Re-enabling with `{"status":"active"}` restores draft state when validation is still pending.

```json
{"clientId":"new-demo","name":"New Demo","region":"IN","timezone":"Asia/Kolkata","currency":"INR","adapterType":"synthetic"}
```

3. POST `/admin/clients/new-demo/users`. Retry this step independently of client creation.

```json
{"email":"owner@example.test","temporaryPassword":"<unique temporary password>"}
```

The 201 response identifies the new membership.

```json
{"userId":"31f9a3bf-bf6b-4744-9cb7-296e0b711c41","clientId":"new-demo","role":"client_admin","mustChangePassword":true}
```

4. POST `/auth/logout` with `{}`. Log in with the new email and temporary password. POST `/auth/change-password`. A successful change revokes prior sessions and issues a new cookie.

```json
{"currentPassword":"<temporary password>","newPassword":"<different private password>"}
```

5. Read GET `/adapters/synthetic/schema` and GET `/clients/new-demo/integration`. PUT the following to the integration URL for a fresh draft.

```json
{"adapterType":"synthetic","config":{"historyYears":2,"productCount":1,"seed":42},"secrets":{},"expectedRevision":0}
```

The response includes `status: configured`, `configRevision: 1`, `validatedRevision: null`, public configuration and `secretConfigured: {}`. Stale writes return 409. Changing configuration pauses access and requires a new validation, activation and sync.

6. POST `/clients/new-demo/integration/validate` with `{"configRevision":1}`. Synthetic authentication is inapplicable. Accessible empty reads include a warning. A successful example follows.

```json
{"clientId":"new-demo","configRevision":1,"status":"validated","checks":[{"name":"authentication","status":"not_applicable","message":null,"sampleCount":null},{"name":"products","status":"passed","message":null,"sampleCount":1},{"name":"orders","status":"passed","message":null,"sampleCount":1},{"name":"inventory","status":"passed","message":null,"sampleCount":1}],"canActivate":true}
```

7. PATCH `/clients/new-demo/settings` with `{"forecastHorizonDays":90,"analysisFrequency":"manual"}`. POST `/clients/new-demo/integration/activate` with the same validated revision. The successful response is `{"clientId":"new-demo","status":"active","configRevision":1}`.

8. POST `/clients/new-demo/sync` with `{"start":"2025-01-01T00:00:00Z","end":"2027-01-01T00:00:00Z"}`. Read the returned job ID via GET `/clients/new-demo/sync/{jobId}`. The small local sync finishes inline and retains the existing 202 queue envelope.
9. POST `/clients/new-demo/runs` with `{}` to use the saved horizon. Poll GET `/clients/new-demo/runs/{runId}` while queued or running. Read the report, then GET `/clients/new-demo/recommendations?runId={runId}`. POST `/clients/new-demo/chat` with `{"question":"Why is LED-001 critical?","runId":"<returned run ID>"}`.

## Errors and dashboard handoff

New auth, admin, registry, integration and settings operations return an error object such as `{"error":{"code":"STALE","message":"Access denied","retryable":false}}`. Existing analytical routes retain their flat error format. Expect 401 for expired or missing sessions, 403 for wrong scope or CSRF, 404 for missing authorized resources, 409 for revision or job conflicts, 422 for invalid input, 429 for throttling and 503 for unavailable dependencies.

Replace both dashboard development fixture modules with the configured proxy upstream. Do not run the fixture server alongside production authentication. Existing fixture accounts, wizard state and runs are never imported. Dashboard code at cbbd328 does not yet surface every new admin edit, user list, history, platform setting or extended preference. These APIs can be adopted independently. Kibo has an unavailable descriptor without provisional fields. Only synchronous synthetic reads are enabled. A verified Kibo transport and schema, dataset generator, real analytics and scheduling remain separate workstreams.
