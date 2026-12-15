"""Server-owned stages. Each stage exposes only a compact result to the agent."""

from collections import defaultdict
from datetime import datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from app import models as m
from app import schemas as s
from app.config import settings
from app.integrations import llm
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import discovery, mapping, reporting
from .mock_analytics import MockAnalytics


class Step(s.Trace):
    stage: s.Stage
    progress: s.Progress
    driver: Literal["server", "openai", "fallback"]
    result: dict
    provider_calls: list[dict[str, str]] = Field(default_factory=list)


class RecommendationChange(s.Model):
    sku: str
    previous: str | None = Field(alias="from")
    to: str | None


class Comparison(s.Model):
    previous_run_id: str | None = None
    reason: str | None = None
    new_risks: list[str] = Field(default_factory=list)
    new_critical: list[str] = Field(default_factory=list)
    resolved: list[str] = Field(default_factory=list)
    restock: list[RecommendationChange] = Field(default_factory=list)
    deadlines: list[RecommendationChange] = Field(default_factory=list)
    exposure_delta: str | None = None


class Analysis(s.Model):
    run_id: s.Id
    horizon_days: int
    discovery_mode: Literal["fixture", "live"]
    sync_id: s.Id | None = None
    config_revision: int | None = None
    region: str | None = None
    timezone: str | None = None
    currency: str | None = None
    changes: Comparison | None = None
    summary_provider: str | None = None
    mock_analytics: bool = True
    commerce_mode: s.AdapterType | None = None
    mapping_mode: Literal["fixture", "live"] | None = None
    calculation_mode: Literal["fixture", "computed"] = "fixture"
    model_version: str | None = None
    quality: dict = Field(default_factory=dict)
    policy: dict = Field(default_factory=dict)
    evaluation: dict = Field(default_factory=dict)
    associations: dict[str, list[s.Association]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    events: list[s.Event] = Field(default_factory=list)
    mappings: list[s.EventProduct] = Field(default_factory=list)
    summary: s.Summary | None = None


class Focus(llm.Strict):
    eventId: str | None


class Pipeline:
    def __init__(self, ctx, run, db, analytics=None):
        self.ctx = ctx
        self.run = run
        self.db = db
        self.report = Analysis.model_validate(run.analysis)
        self.analytics_factory = analytics or MockAnalytics
        self.engines = {}
        self.products = {}
        self.evidence = []
        self.forecasts = defaultdict(list)
        self.rows = []
        self.snapshots = {}

    async def get_catalog_summary(self, args):
        stmt = (
            select(m.Product)
            .filter_by(client_id=self.ctx.id, active=True)
            .order_by(m.Product.sku)
            .limit(1001 if settings.app_mode == "fixture" else 101)
        )
        products = list(self.db.scalars(stmt))
        cap = 1000 if settings.app_mode == "fixture" else 100
        if len(products) > cap:
            self.report.warnings.append(f"Catalog limited to {cap} products")
        excluded = []
        if len(products) > cap:
            excluded = list(
                self.db.scalars(
                    select(m.Product.sku)
                    .filter_by(client_id=self.ctx.id, active=True)
                    .order_by(m.Product.sku)
                    .offset(cap)
                    .limit(1000)
                )
            )
        self.products = {p.sku: s.Product.model_validate(p) for p in products[:cap]}
        self.categories = sorted({p.category for p in self.products.values()})
        return len(self.products), {
            "categories": self.categories[:10],
            "skus": list(self.products),
            "excludedSkus": excluded,
        }

    async def discover_events(self, args):
        found = await discovery.discover(
            self.ctx, self.run.as_of, self.report.horizon_days, self.categories
        )
        self.report.events = [
            e
            for e in found.events
            if (e.id == "evt-demo-1") == self.report.mock_analytics
            or e.source_mode != "fixture"
        ]
        self.report.warnings.extend(found.warnings)
        return len(self.report.events), {
            "providers": found.providers,
            "events": [
                {
                    "eventId": e.id,
                    "name": e.name,
                    "verified": e.verified,
                    "sourceMode": e.source_mode,
                }
                for e in self.report.events
            ],
        }

    async def map_event_products(self, args):
        eligible = [
            e
            for e in self.report.events
            if e.verified
            or (
                self.report.mock_analytics
                and settings.app_mode == "fixture"
                and e.source_mode == "fixture"
            )
        ]
        if args.eventId:
            if args.eventId not in {e.id for e in eligible}:
                self.report.warnings.append("Ignored invalid event priority")
            eligible.sort(key=lambda e: e.id != args.eventId)
        batches = []
        products = list(self.products.values())
        size = 50 if settings.app_mode == "live" else 1000
        # Two bounded calls per event for the demonstration catalog.
        for event in eligible:
            for i in range(0, len(products), size):
                batch = products[i : i + size]
                entry = {
                    "eventId": event.id,
                    "skus": [p.sku for p in batch],
                    "status": "completed",
                }
                batches.append(entry)
                try:
                    matches = await mapping.map_products(self.ctx, event, batch)
                    self.report.mappings.extend(matches)
                    entry["matches"] = len(matches)
                    if (
                        settings.app_mode == "live"
                        and llm.calls.get()
                        and llm.calls.get()[-1]["status"] == "cached"
                    ):
                        entry["status"] = "cached"
                except llm.ProviderError:
                    entry["status"] = "failed"
                    self.report.warnings.append(
                        f"Mapping unavailable for {event.id}, batch {i // size + 1}"
                    )
        return len(self.report.mappings), {
            "batches": batches,
            "matches": [
                {"eventId": x.event_id, "sku": x.sku} for x in self.report.mappings
            ],
        }

    def history(self, sku):
        # Keep identifying order fields and raw sales out of the model's inputs.
        cutoff = datetime.combine(
            self.run.as_of, time.min, tzinfo=ZoneInfo(self.ctx.timezone)
        )
        stmt = (
            select(m.OrderLine, m.Order.ordered_at)
            .join(m.Order)
            .where(
                m.OrderLine.client_id == self.ctx.id,
                m.OrderLine.sku == sku,
                m.Order.status.in_(["confirmed", "completed"]),
                m.Order.is_test.is_(False),
                m.Order.ordered_at < cutoff,
                m.OrderLine.net_qty.is_not(None),
            )
            .order_by(m.Order.ordered_at)
        )
        return [
            s.DatedOrderLine(
                ordered_at=ordered_at,
                external_order_id=line.external_order_id,
                **{field: getattr(line, field) for field in s.OrderLine.model_fields},
            )
            for line, ordered_at in self.db.execute(stmt)
        ]

    async def get_sales_evidence(self, args):
        events = {event.id: event for event in self.report.events}
        history = {}
        # The single example order does not establish continuous coverage.
        coverage = s.Coverage(coverage_start=None, coverage_end=None)
        for match in self.report.mappings:
            event = events[match.event_id]
            if match.sku not in self.engines:
                self.engines[match.sku] = self.analytics_factory(
                    self.run.id, self.products[match.sku]
                )
                history[match.sku] = self.history(match.sku)
            try:
                data = self.engines[match.sku].analyze_history(
                    self.ctx, history[match.sku], event, coverage
                )
            except ValueError:
                self.report.warnings.append("No mock evidence for " + match.sku)
                continue
            if data.sku != match.sku or data.event_id != event.id:
                raise ValueError("Invalid evidence reference")
            self.evidence.append((event, data))
        return len(self.evidence), {
            "mock": True,
            "rows": [
                {
                    "sku": d.sku,
                    "eventId": e.id,
                    "usableOccurrences": d.usable_occurrences,
                }
                for e, d in self.evidence
            ],
        }

    async def forecast_demand(self, args):
        for event, data in self.evidence:
            self.forecasts[data.sku].append(
                self.engines[data.sku].forecast_demand(
                    self.ctx, data, self.run.as_of, event
                )
            )
        return len(self.evidence), {
            "mock": True,
            "rows": [
                {"sku": f.sku, "eventIds": f.event_ids, "forecastQty": f.forecast_qty}
                for group in self.forecasts.values()
                for f in group
            ],
        }

    async def analyze_inventory(self, args):
        for sku, forecasts in self.forecasts.items():
            stock = []
            for item in self.db.scalars(
                select(m.Inventory).filter_by(client_id=self.ctx.id, sku=sku)
            ):
                shipments = select(m.InboundShipment).filter_by(
                    client_id=self.ctx.id, sku=sku, location_id=item.location_id
                )
                data = {
                    k: getattr(item, k)
                    for k in s.Inventory.model_fields
                    if k != "inbound_shipments"
                }
                stock.append(
                    s.Inventory(
                        **data,
                        inbound_shipments=list(self.db.scalars(shipments))
                        if item.inbound_known
                        else None,
                    )
                )
            engine = self.engines[sku]
            scenario = engine.consolidate(forecasts)
            row = engine.calculate_restock(self.ctx, scenario, stock, s.Policy())
            if (row.client_id, row.run_id, row.sku) != (
                self.ctx.id,
                self.run.id,
                sku,
            ) or not set(row.event_ids) <= {e.id for e in self.report.events}:
                raise ValueError("Invalid analytical tool result")
            self.rows.append(row)
        self.persist()
        return len(self.rows), {
            "mock": True,
            "rows": [
                {
                    "sku": r.sku,
                    "availableQty": r.available_qty,
                    "shortageQty": r.shortage_qty,
                }
                for r in self.rows
            ],
        }

    def persist(self):
        for event in self.report.events:
            data = event.model_dump(
                by_alias=False, exclude={"sources", "historical_occurrences"}
            )
            self.db.merge(
                m.Event(
                    **data,
                    sources=[x.model_dump(mode="json") for x in event.sources],
                    historical_occurrences=[
                        x.model_dump(mode="json") for x in event.historical_occurrences
                    ],
                )
            )
            self.db.flush()
            self.db.add(
                m.RunEvent(client_id=self.ctx.id, run_id=self.run.id, event_id=event.id)
            )
        if self.report.mappings:
            stmt = insert(m.EventProduct).values(
                [r.model_dump(by_alias=False) for r in self.report.mappings]
            )
            self.db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["client_id", "event_id", "sku"],
                    set_={
                        k: getattr(stmt.excluded, k)
                        for k in ("reason", "relevance", "evidence_status")
                    },
                )
            )

        for row in self.rows:
            self.db.add(
                m.Recommendation(
                    **row.model_dump(by_alias=False),
                    snapshot=self.snapshots.get(row.sku),
                )
            )
        self.db.flush()

    async def get_run_recommendations(self, args):
        stmt = (
            select(m.Recommendation)
            .filter_by(client_id=self.ctx.id, run_id=self.run.id)
            .order_by(m.Recommendation.sku)
        )
        self.rows = [s.Recommendation.model_validate(r) for r in self.db.scalars(stmt)]
        return len(self.rows), {
            "recommendations": [
                r.model_dump(
                    include={
                        "id",
                        "sku",
                        "risk",
                        "restock_qty",
                        "revenue_at_risk",
                        "currency",
                    },
                    mode="json",
                )
                for r in self.rows
            ]
        }

    async def generate_summary(self, args):
        try:
            actionable = [r for r in self.rows if r.forecast_qty is not None]
            if settings.app_mode == "live" and len(actionable) > 15:
                # Keep structured output bounded, append deterministic lower priorities.
                ordered = reporting.fallback(actionable).actions
                lookup = {r.id: r for r in actionable}
                self.report.summary = await reporting.summarize(
                    self.ctx, [lookup[a.recommendation_id] for a in ordered[:15]]
                )
                self.report.summary.actions.extend(ordered[15:])
                self.report.summary_provider = "openai_top15"
            else:
                self.report.summary = await reporting.summarize(self.ctx, actionable)
                self.report.summary_provider = (
                    "openai"
                    if actionable and settings.app_mode == "live"
                    else "deterministic"
                )
            if not actionable and self.rows and not self.report.mock_analytics:
                self.report.summary = s.Summary(
                    summary="Insufficient eligible sales. " + self.rows[0].explanation,
                    actions=[],
                )
        except llm.ProviderError:
            self.report.summary_provider = "deterministic_fallback"
            self.report.warnings.append("Using deterministic summary")
            self.report.summary = reporting.fallback(actionable)
        return len(self.report.summary.actions), self.report.summary.model_dump(
            mode="json"
        )
