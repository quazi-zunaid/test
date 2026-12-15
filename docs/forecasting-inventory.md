# Forecasting and inventory

The run pipeline owns tenant selection and persistence. The normalized order reader and inventory reader use fixed batches of queries. Numerical functions consume local dates, units and verified occurrences, without adapter access or LLM instructions. A run report holds shared coverage, policy and evaluation metadata. One deferred JSONB snapshot per run and SKU keeps chart data out of list, trace and polling responses. The original seeded replay stays separate.

## Running the demonstration

Start with [Compose and bootstrap](../README.md). Provision a new synthetic IN tenant with Asia/Kolkata and INR. Select three years, 100 products, seed 42 and reference date 2027-01-01. Validate, set 90 forecast days, activate, sync, then run analysis. APP_MODE=fixture selects offline intelligence. The seeded demo-commerce replay deliberately retains the old example. The verified [India Holi calendar](https://www.timeanddate.com/holidays/india/holi) supplies March 25 2024, March 14 2025, March 4 2026 and March 22 2027. The curated offline provider is limited to this forthcoming occurrence. Other horizons still produce baselines. Offline mapping tests colour products and clothing as hypotheses. No simulation coefficients enter training.

The existing eight stages still run in order. A synchronous FastAPI background worker owns the orchestration session. Numerical work executes away from the HTTP loop. Each stage checks cancellation under the run lock. No analytical result cache is shared across tenants. Live provider mode retains the existing 50-product limit. Offline runs support 1,000 products, up to 1,096 history days, five events, 19 validation folds and 180 future days. No distributed scheduler or purchase execution is involved.

## Inputs and evidence

The analysis cutoff is local midnight at Run.as_of. The last successfully synchronized interval for the active revision is clipped to full local days preceding that cutoff. Any gap at the right edge blocks forecasting. The report records sync ID within tenant, revision, timestamp, coverage, missing days, orders and exclusions. The query joins on both tenant and external order ID. Only confirmed or completed explicitly non-test lines with consistent known net units can contribute. A day with ambiguous units or flags stays missing. A missing day becomes zero only after first known eligible activity during continuous sync coverage. Current active EA catalog membership is required. First sale approximates introduction. There is no historical availability ledger. Stockouts may suppress observed sales and later returns may retrospectively change net units. Orders with null Kibo test flags remain excluded pending authorized live verification.

[Seasonal analysis](../service/app/intelligence/seasonal.py) uses sourced historical occurrences of a verified event. Each window starts 14 days before the event and includes the event (up to 28 days) plus six following days. For each complete window take the mean of two non-overlapping prior windows with the same weekdays and duration, searching up to four whole-week blocks and skipping mapped event dates. Nearby comparisons reduce slow drift. Zero denominators have no ratio. Support requires at least 180 observed days, two windows with baseline at least three units, median ratio at least 1.35, two thirds at least 1.2, standard deviation no larger than median and at least eight aggregate incremental units across usable windows. Insufficient and unsupported associations give a factor of one. Otherwise apply min(4, 1 + (median - 1) * n / (n + 1)). Use only the strongest factor daily. Overlapping events can confound the association. This does not establish causality.

## Forecast and evaluation

[Daily v1](../service/app/intelligence/forecast.py) requires 14 known days and positive sales. Use the mean with limited history. Other candidates include the most recent 56 or 168 eligible days, a 112-observation exponentially weighted mean with 28-observation decay, and weekday means shrunk toward the 56-day mean with seven pseudo-observations. Exclude mapped windows when at least 28 non-event observations remain.

Walk back from cutoff in disjoint 28-day blocks. Each needs complete actuals and 56 known training days. With four or more blocks, select minimum squared error over the earliest two to six blocks, then freeze the model family and refit from past data at each remaining origin. Only prior fully observed occurrences qualify for uplift. The calendar and current catalog are retrospective. The evaluation cannot reconstruct publication dates, point-in-time returns or historical inventory. Compare expanding historical mean, selected baseline and adjusted forecasts. Report MAE, RMSE, signed prediction-minus-actual bias and WAPE (absolute errors divided by total actuals, undefined at zero). Category and portfolio summaries pool SKU-days. Daily bounds use holdout residual p10 and p90, expanded to include the estimate and clipped at zero. They require 56 out-of-sample observations and are uncalibrated.

Unknown means no estimate. Low confidence covers limited, ambiguous or sparse data. Medium requires 180 consecutive days since first observation or more, 30 selling days and WAPE at most 200%. High requires 365 days and WAPE at most 50%. Insufficient mapped history lowers confidence to low. Two occurrences or high dispersion limit supported associations to medium. Inventory warnings and assumed lead time lower decision confidence.


## Procurement policy

The settings PATCH accepts integer safetyStockPct (0–100, default 10), procurementBufferDays (0–90, default 0), orderMultiple (1–10,000, default 1), inventoryFreshnessDays (1–365, default 7), and optional defaultSupplierLeadTimeDays (0–365). The fixed percentage policy is the MVP default. Manual and days policies lack sufficient policy quantities and suppress the numerical purchase recommendation pending review.

Use the sum of sellable available quantities across distinct locations. Do not deduct reservations again or infer availability from unverified on-hand semantics. Missing, future or stale snapshots make the projection unknown. Each distinct location/shipment ID contributes once on its confirmed ETA, before daily demand. Undated, overdue, tentative, unknown and out-of-horizon supply is excluded and flagged. Aggregate incoming fields never add to individual receipts. There is no location allocation or historical inventory evaluation.

Forecast and baseline quantities are ceiling units over the union of mapped event windows, or the full horizon without any window. Pre-window demand covers days before that union. The chart and stock simulation span the entire selected horizon, including between and after events. Totals use fractional expected demand. Rounded window quantities should never be added back into a daily projection.

- For each day, net = prior closing + confirmed receipts − expected demand. Physical closing = max(0, net). Unmet = max(0, −net) represents lost sales. No backlog is carried.
- Safety = ceil(unrounded window forecast × safetyStockPct / 100). Shortage = ceil(sum of daily unmet units). Use the entire horizon as the protection period, with no extra review period. The single procurement target = sum of daily unmet + max(0, safety − final physical closing), rounded up to the next order multiple. The target includes expedited needs. Late receipts cannot undo earlier lost sales.
- Use the maximum lead time across locations. Only a configured supplier default may fill unknown lead times and is marked assumed. Subtract lead days and procurement buffer from first safety breach or unmet day. Retain past dates and flag urgency. Earliest regular arrival = cutoff + lead days. Sum unmet units before it separately. Without a lead time, arrival and order-by stay unknown.
- Risk is critical for unmet demand with an overdue deadline or losses before regular arrival, high for other shortages and medium for a buffer-only order or low-confidence closing within twice reserve. Otherwise risk is low for a known position. Unknown inputs can block the classification. A lead time alone is unnecessary to identify a shortage.
- Exposure = fractional unmet units × compatible unit price, using Decimal with half-up rounding to cents. This estimates gross sales exposure. It is neither profit nor guaranteed loss. The dashboard counts each SKU once and flags omitted unknown exposures.

## Persistence and verification

Migration ab38ec0d75fe adds one nullable deferred JSONB column to recommendations. Each client/run/SKU holds compact historical units with an implicit daily axis, model evaluation, forecast, stock path and input locations. Run.analysis retains the event and mapping snapshot, associations, quality, policy, pooled metrics and provider modes. No migration backfills simulated results as computed. No new endpoint is required. The report returns the run-level fields. The existing recommendation detail endpoint adds method, projection, associations and fractional chart fields. Chat references can have null eventId for non-event SKUs.

From the [adapter guide](data-adapters.md) use the authenticated browser procedure with REPORT_DEMO=1 to print the actual run timing, counts, metrics and representative calculations. The automated test uses a disposable tenant and exercises reconfiguration at the end. For a tenant that should remain active follow the manual workflow above. Run the backend suite with docker compose exec -T service pytest -q. Check alembic heads, current and check inside the same container. Regenerate API contracts using the README commands. Run npm run typecheck, npm run lint and npm run build from web.

Use a saved run in the assistant for event evidence, forecast error, shortage, lead time and restock. A late-receipt question replays the persisted inventory with all eligible ETAs shifted by the requested days (default seven, capped at 365). Name the SKU or the first SKU with eligible incoming stock is shown. This hypothetical calculation writes no data. Human approval is required outside the application for procurement.


## Recorded demonstration

The authenticated Playwright test created and activated a fresh IN tenant via the admin and client portals. The final run simulation-d99ddeec65ce4cbca2d3556dd8affc19 completed in 1.532 seconds by server timestamps (excluding synchronization, with backend tests running). An earlier run after moving blocking aggregation off the request loop took 0.809 seconds. Before that change an initial run took 21.205 seconds and the browser timed out. These measurements describe this local Docker environment, not a latency guarantee.

PostgreSQL held 100 products, 14,134 orders, 22,959 lines, 200 location records and 50 receipts. From 1,096 days, 13,568 orders were eligible and 566 excluded, with 22,053 valid line observations. The run found one verified offline event, 20 mappings, 11 supported associations and nine unsupported. It calculated 100 forecasts, 34 at-risk SKUs including 22 critical shortages, 2,311 recommended units and INR 2,379,551.04 of estimated gross exposure.

| Rolling comparison | Daily MAE | RMSE | WAPE | Daily bias |
| --- | ---: | ---: | ---: | ---: |
| Expanding mean | 0.6233 | 0.9379 | 143.57% | -0.0487 |
| Selected baseline | 0.6111 | 0.9314 | 140.76% | -0.0267 |
| Adjusted | 0.6106 | 0.9277 | 140.65% | -0.0226 |

95 SKUs contributed 34,580 out-of-sample SKU-days. Five recent launches lacked validation history. Daily WAPE is high. The improvement from event adjustments is small, and forecast reliability for operational purchasing is unproven. Do not infer profit, causal demand or realized savings.

| SKU | Window baseline | Forecast | Available | Confirmed | Shortage | Reserve | Order units | Interpretation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| HOL-010 | 12 | 48 | 511 | 20 | 0 | 5 | 0 | Holi supported, 38 pre-window units, 86.31 expected over 90 days |
| TEE-004 | 11 | 11 | 99 | 0 | 0 | 2 | 0 | Clothing association unsupported |
| BAS-009 | 38 | 38 | 0 | 0 | 38 | 4 | 42 | Everyday negative control, no adjustment |
| LED-011 | 84 | 84 | 68 | 13 | 3 | 9 | 12 | 26 days of observations, fallback without a holdout |
| LED-001 | 55 | 55 | 2 | 0 | 53 | 6 | 59 | Critical, January 4 stockout, December 9 2026 deadline |
| TEC-002 | 89 | 89 | 553 | 14 | 0 | 9 | 0 | Sufficient stock |

HOL-010 observed 19, 31 and 43 units against matched controls of 6, 4.5 and 8 units. The median ratio of 5.375 produced a capped factor of 4. LED-001 has 52.642857 unmet units, of which about 11.96 precede normal arrival. Its exposure at INR 500 is INR 26,321.43.

The unmodified generator always supplies stock and lead times. In a separate 10-product authenticated regression, BAT-006 was assigned zero available stock and unknown inbound and lead time. Its computed forecast and shortage were 15 units each, reserve 2 and replenishment 17. The deadline was null. With all net quantities unknown for TEC-002 the same test yielded no forecast, unknown risk and no purchase quantity. These controlled cases are independent of the 100-product totals.
