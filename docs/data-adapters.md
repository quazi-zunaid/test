# Commerce data integration

Use the [standard Compose setup](../README.md) with the Next.js proxy pointing to FastAPI. The development fixture overlay is independent of this workflow. Platform administrators provision the account. Only a client administrator can configure, validate, activate or synchronize a member workspace.

## Reproduce the synthetic demonstration

Choose a new IN client with Asia/Kolkata and INR. Use the default synthetic descriptor or PUT the following to `/clients/{id}/integration` for a fresh draft.

```json
{"adapterType":"synthetic","config":{"historyYears":3,"productCount":100,"seed":42,"referenceDate":"2027-01-01"},"expectedRevision":0,"secrets":{}}
```

The descriptor accepts 1–3 years, 1–1000 SKUs, an optional signed 32-bit seed and an optional ISO analysis date. The generation window ends at local midnight on that date. The configured synthetic window takes precedence over the generic sync date range. Omitting the date uses DEMO_AS_OF. Keep 2027-01-01 and a 90-day horizon for the compact offline event demonstration. The existing Demo Commerce seed retains the legacy one-product snapshot for backward compatibility. New synthetic clients use the generator.

[Dataset](../service/app/fixtures/generate.py) creates a catalog with ten product groups, randomized baskets, cancellations and returns. It includes weekend effects, growth and declining lines, launches with only 35 days of history and sparse SKUs. Two locations provide stock, allocated quantities and lead times. Some products have inbound shipments. Prices and conversion factors are synthetic assumptions. There are no forecasts, purchase quantities or restocking decisions generated in this step.

The curated calendar includes Diwali and Holi from 2022–2027, IPL season starts through 2026, Christmas, New Year and winter and summer windows. The India-specific fixtures are applied to IN regions. Movable dates outside the calendar are omitted. Sporting and weather season lengths are simulated. Category-specific multipliers vary over the preceding two weeks, the event window and six subsequent days. Everyday essentials receive no event multipliers.

The [PostgreSQL regression](../service/tests/test_adapters.py) produced these persisted counts for 2024-01-01 through 2026-12-31.

| Records | Count |
| --- | ---: |
| Products | 100 |
| Orders | 14,134 |
| Order lines | 22,959 |
| Location inventory | 200 |
| Incoming shipments | 50 |
| Total database rows | 37,443 |

The second full sync skipped all 37,443 unchanged rows. An incremental refresh read 21 orders and refreshed catalog and stock. Net units in two equal 15-day windows illustrate the input patterns. They are observations from this seed, independent of the forecasting engine.

| Group | Sep 1–15, 2026 | Oct 25–Nov 8, 2026 |
| --- | ---: | ---: |
| Decorative lighting | 17 | 87 |
| Gifts | 24 | 261 |
| Clothing | 57 | 287 |
| Everyday essentials | 68 | 48 |
| Festival colours | 54 | 50 |

## Kibo connection

**Live verification pending.** [HTTP tests](../service/tests/test_kibo.py) use constructed payloads from Kibo's published schemas and a mocked transport. They make no tenant requests. A live check requires permission to read an installed application, tenant/site, storefront catalog, orders, inventory and optionally returns. The authentication host and discovery path are server-controlled.

| Onboarding key | Meaning |
| --- | --- |
| tenantId, siteId | Required positive integer Kibo identifiers. Site membership is checked against tenant metadata. |
| clientId | Kibo application client ID. This field belongs inside config and is separate from the StockSense client slug. |
| sharedSecret | Required on first save in secrets. Leave blank to retain on later edits. A cleared value prevents validation. Configure CONFIG_ENCRYPTION_KEY on the server. |
| catalogId, masterCatalogId | Optional positive integers sent as catalog routing headers when supplied. |
| readReturns | Optional. Enable only with return read access. Includes a paginated return scan in sync. |

Set the business currency to match the storefront. Supply credentials only through the masked onboarding form. No tenant connection settings belong in environment variables. Successful synchronization locks the Kibo tenant, site and catalog routing keys for that workspace. Credential rotation requires revalidation and activation.

### Verified API sources

Paths are relative to HTTPS and include the API prefix. References below point to the exact official SDK or specification revision inspected.

| Purpose | Request and documentation |
| --- | --- |
| Application OAuth | POST `home.mozu.com/api/platform/applications/authtickets/oauth` with JSON client_id, client_secret and grant_type client_credentials. The [Kibo authentication SDK](https://github.com/KiboSoftware/sdk-authentication/blob/c85d42e94c15894ed01ade7c6f33013ef6cdbdfb/src/index.ts) and [configuration guide](https://github.com/KiboSoftware/sdk-authentication/blob/c85d42e94c15894ed01ade7c6f33013ef6cdbdfb/README.md) establish the request and Bearer token. |
| Routing | GET `home.mozu.com/api/platform/tenants/{tenantId}` with Bearer authorization. See [tenant discovery](https://github.com/KiboSoftware/typescript-rest-sdk/blob/67ffdf53ee37ec771fe3ae97cce7cc7986b673e4/src/client-runtime/tenant-data-manager.ts), [tenant domains](https://github.com/KiboSoftware/typescript-rest-sdk/blob/67ffdf53ee37ec771fe3ae97cce7cc7986b673e4/src/utilities/get-api-url.ts) and [routing headers](https://github.com/KiboSoftware/typescript-rest-sdk/blob/67ffdf53ee37ec771fe3ae97cce7cc7986b673e4/src/utilities/get-api-headers.ts). |
| Products | GET `/api/commerce/catalog/storefront/products` using [Catalog Storefront](https://github.com/KiboSoftware/kibo-open-api-specs/blob/0cabb8add4dcdf2a352e918fe7ffcd17a0f3dec2/docs/openapi_catalog_storefront.json). |
| Orders and returns | GET `/api/commerce/orders` and optional GET `/api/commerce/returns` using [Commerce](https://github.com/KiboSoftware/kibo-open-api-specs/blob/0cabb8add4dcdf2a352e918fe7ffcd17a0f3dec2/docs/openapi_commerce.json). |
| Stock and receipts | POST `/api/commerce/inventory/v5/inventory` is a read query. See [InventoryRequest, InventoryResponse and InventoryFutureInventory](https://github.com/KiboSoftware/kibo-open-api-specs/blob/0cabb8add4dcdf2a352e918fe7ffcd17a0f3dec2/docs/openapi_inventory.json). |

Each operation owns its own adapter and token. Tokens are reused within that operation, renewed before expiry and refreshed once on authorization rejection. Transient transport errors, 429 and selected 5xx responses receive up to three attempts with bounded backoff. The transport rejects redirects, ignores environment proxies, checks tenant-prefixed Kibo domains and public DNS answers, and pins the address while preserving TLS hostname verification. Unsupported tenant domain formats fail closed. Keep independent production egress controls. Validation performs authenticated site discovery and bounded product, order and inventory probes. Optional returns access is exercised during sync.

### Normalization and limits

- Storefront productCode and variation codes map to SKUs. The parent code identifies the source product. The first named category, product content and visible property strings populate the existing model. Parent list price is kept when supplied. Variation prices remain unknown without a verified variation price. EA is the adapter's unit convention.
- Collections use startIndex, pageSize and totalCount. Orders use submittedDate in the requested half-open interval. Filtering is local, so a full sync can scan older pages. Kibo has no enabled delta cursor. Inventory reads use groups of up to 50 part numbers with future inventory enabled. Reported truncation fails the job. Check tenant-specific SKU, variation and part-number alignment before rollout. Missing catalog foreign keys abort the transaction.
- Submitted line quantity and identifiers are preserved. Cancelled orders are excluded. Empty canceledItems establishes zero reported line cancellations. Ambiguous adjustments remain unknown. When enabled, return quantityReceived is attributed to the original order and line and deduplicated by return item. Monetary refunds alone do not determine unit returns. Net units require known, non-overlapping adjustments. Only completed or confirmed, explicitly non-test orders with known net quantities can enter the existing sales evidence query. Kibo's reviewed Order schema lacks an explicit test flag. It stays null, so Kibo history remains available for inspection but excluded from that calculation pending a verified test-order policy.
- available, onHand and allocated populate availability, physical stock and reserved units respectively. Nonnegative future onhand deltas with IDs are tentative incoming shipments. Missing data, ambiguous negative adjustments and absent lead times stay unknown. An empty array means no reported receipts.
- APP_MODE controls intelligence providers. Choosing Kibo explicitly makes live commerce requests even in offline AI mode. The eight-stage analysis pipeline reads stored records. Live commerce never receives the synthetic LED forecast. [Stage 3](forecasting-inventory.md) computes demand and replenishment. Unknown Kibo test flags still prevent sales eligibility.

## Sync lifecycle and contracts

[CommerceAdapter](../service/app/adapters/base.py) supplies the time window, incremental capability, validation and asynchronous streams. Incoming shipments travel with Inventory. The [registry](../service/app/adapters/registry.py) exposes fields, capabilities and incremental and incoming support. The [factory](../service/app/adapters/factory.py) checks tenant and adapter identity and decrypts secrets for execution.

1. Authenticate, save configuration with expectedRevision, then validate and activate the current configRevision. Changes invalidate previous validation, synchronization eligibility and checkpoints.
2. POST `/clients/{id}/sync` with `{"start":"2024-01-01T00:00:00Z","end":"2027-01-01T00:00:00Z","incremental":false}`. The existing 202 envelope supplies jobId. GET `/clients/{id}/sync/{jobId}` until completed or failed. GET `/clients/{id}/sync` lists history. An overlapping run or sync returns 409.
3. Job counts describe fetched top-level records. Optional metrics include stage, stage-based progress, configuration revision, incremental flag, fetched, inserted, updated and skipped rows including children. GET integration reports persistent counts and lastSyncAt. Only completed jobs commit data and a checkpoint. Failed or interrupted jobs require retry.
4. Synthetic incremental sync overlaps one prior day and refreshes product and inventory snapshots. A new synthetic configuration replaces prior generated order and location data transactionally, retaining inactive catalog identifiers for historical links. Historical runs remain available. Live responses never cause a wholesale catalog purge.
5. [Migration 2fae18cb501a](../service/alembic/versions/2fae18cb501a_sync.py) adds nullable JSONB metrics on sync_jobs and checkpoint on client_integrations. Existing composite keys and indexes are reused. [The worker](../service/app/sync.py) writes in 400-record batches inside a single data transaction with separate progress commits. Large provider reads may hold a transaction for an extended period. The 30-minute job timeout and single-process worker are MVP limits. The async sync_client entry point uses the same queue and concurrency guard. The [dedicated scheduler](proactive-intelligence.md) uses the same worker.

## Verify

Run the Compose and backend checks from [README](../README.md). Inside web run npm ci, npm run typecheck, npm run lint and npm run build. For an isolated integrated browser test set TEST_BACKEND=1, TEST_ORIGIN=http://localhost:3000 and ADMIN_EMAIL and ADMIN_PASSWORD in the test process for a disposable admin. Run `npm run test:browser -- --grep provision`. Edge is the default. This creates a temporary tenant, inspects the Kibo form without making a live connection, completes synthetic onboarding, validates actual counts, and exercises the trace, assistant and revision controls. Other portal tests target the legacy fixture server.

The legacy portal server sends unauthenticated analytics requests. To reproduce all eight legacy browser tests, use the dashboard-era service and contracts at cbbd328 with a separate disposable database, set ANALYSIS_API_URL on the fixture server to that private service and leave TEST_BACKEND unset. Pointing the legacy fixture server at the authenticated service produces 401 responses and login redirects. Keep the authenticated Stage 2 stack on the standard Compose configuration.
