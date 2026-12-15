import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    model_validator,
)
from pydantic.alias_generators import to_camel


def iso_date(value):
    if (
        type(value) is date
        or isinstance(value, str)
        and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
    ):
        return value
    raise ValueError("Expected an ISO calendar date")


def iso_timestamp(value):
    if isinstance(value, datetime) or isinstance(value, str) and "T" in value:
        return value
    raise ValueError("Expected a timestamp with UTC offset")


def decimal_string(value):
    if (
        isinstance(value, Decimal)
        or isinstance(value, str)
        and re.fullmatch(r"[0-9]+(?:[.][0-9]{1,2})?", value)
    ):
        return value
    raise ValueError("Expected a decimal string")


Date = Annotated[date, BeforeValidator(iso_date)]
Timestamp = Annotated[
    AwareDatetime,
    BeforeValidator(iso_timestamp),
    AfterValidator(lambda dt: dt.astimezone(UTC)),
]
Id = Annotated[str, Field(min_length=1, pattern=r"\S")]
Qty = Annotated[StrictInt, Field(ge=0)]
Rate = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Currency = Annotated[str, Field(pattern="^[A-Z]{3}$")]
Money = Annotated[
    Decimal,
    BeforeValidator(decimal_string),
    Field(ge=0, max_digits=18, decimal_places=2),
]
Progress = Annotated[StrictInt, Field(ge=0, le=100)]
OrderStatus = Literal["pending", "confirmed", "completed", "cancelled", "unknown"]
ShipmentStatus = Literal["confirmed", "tentative", "unknown"]
LeadSource = Literal["confirmed", "assumption", "unknown"]
EventType = Literal["festival", "sports", "season", "commercial", "other"]
SourceMode = Literal["fixture", "live", "export", "cached"]
Relevance = Literal["high", "medium", "low"]
EvidenceStatus = Literal["hypothesis", "supported", "unsupported", "insufficient"]
Risk = Literal["critical", "high", "medium", "low", "unknown"]
Confidence = Literal["high", "medium", "low", "unknown"]
AdapterType = Literal["kibo", "synthetic"]
IntegrationStatus = Literal["ready", "not_configured", "error", "partial"]
JobStatus = Literal["queued", "running", "completed", "partial", "failed"]
Trigger = Literal["manual", "scheduled"]
Stage = Literal[
    "queued", "sync", "discovery", "mapping", "forecast", "inventory", "summary", "done"
]


class Model(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="forbid",
        from_attributes=True,
    )


T = TypeVar("T")


class Page(Model, Generic[T]):
    items: list[T]
    total: Qty
    limit: Annotated[int, Field(ge=1, le=200)]
    offset: Qty


class Product(Model):
    client_id: Id
    sku: Id
    external_product_id: Id
    name: Id
    description: str | None
    category: Id
    category_path: list[str]
    active: StrictBool
    unit_price: Money | None
    currency: Currency
    unit_of_measure: Id
    updated_at: Timestamp | None


class OrderLine(Model):
    external_line_id: Id
    sku: Id
    ordered_qty: Qty
    cancelled_qty: Qty | None
    returned_qty: Qty | None
    net_qty: Qty | None
    unit_price: Money | None

    @model_validator(mode="after")
    def check_adjustments(self):
        remaining = (
            self.ordered_qty - (self.cancelled_qty or 0) - (self.returned_qty or 0)
        )
        if remaining < 0 or (
            self.net_qty is not None
            and (
                self.net_qty > remaining
                or (
                    self.cancelled_qty is not None
                    and self.returned_qty is not None
                    and self.net_qty != remaining
                )
            )
        ):
            raise ValueError("Invalid order quantities")
        return self


class Order(Model):
    client_id: Id
    external_order_id: Id
    ordered_at: Timestamp
    updated_at: Timestamp | None
    status: OrderStatus
    region: str | None
    currency: Currency
    is_test: StrictBool | None
    lines: list[OrderLine]


class InboundShipment(Model):
    shipment_id: Id
    quantity: Qty
    eta: Date | None
    status: ShipmentStatus


class Inventory(Model):
    client_id: Id
    sku: Id
    location_id: Id
    available_qty: Qty | None
    on_hand_qty: Qty | None
    reserved_qty: Qty | None
    incoming_qty: Qty | None
    incoming_eta: Date | None
    inbound_shipments: list[InboundShipment] | None
    lead_days: Qty | None
    lead_time_source: LeadSource
    observed_at: Timestamp


class Source(Model):
    url: str | None
    title: Id
    retrieved_at: Timestamp


class DateRange(Model):
    start_date: Date | None
    end_date: Date | None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("Event end precedes start")
        return self


class Occurrence(DateRange):
    start_date: Date
    end_date: Date
    source_url: str | None


class Event(DateRange):
    id: Id
    client_id: Id
    event_key: Id
    name: Id
    type: EventType
    region: Id
    verified: StrictBool
    source_mode: SourceMode
    sources: list[Source]
    historical_occurrences: list[Occurrence]


class EventProduct(Model):
    client_id: Id
    event_id: Id
    sku: Id
    relevance: Relevance
    reason: Id
    evidence_status: EvidenceStatus


class Evidence(Model):
    baseline_daily_rate: Rate | None
    window_days: Qty | None
    uplift: Rate | None
    usable_occurrences: Qty | None
    coverage_days: Qty | None
    assumptions: list[str]
    source_mode: SourceMode


class Recommendation(Model):
    id: Id
    client_id: Id
    run_id: Id
    sku: Id
    product_name: Id
    event_ids: list[Id]
    baseline_qty: Qty | None
    forecast_qty: Qty | None
    pre_window_demand: Qty | None
    available_qty: Qty | None
    eligible_incoming: Qty | None
    shortage_qty: Qty | None
    safety_stock_qty: Qty | None
    restock_qty: Qty | None
    order_by: Date | None
    risk: Risk
    confidence: Confidence
    revenue_at_risk: Money | None
    currency: Currency
    explanation: str
    evidence: Evidence


class Error(Model):
    code: Id
    message: Id
    retryable: StrictBool


class Health(Model):
    status: Literal["ok"]
    database: Literal["ok"]
    mode: SourceMode


class ClientContext(Model):
    id: Id
    name: Id
    adapter_type: AdapterType
    region: Id
    timezone: Id
    currency: Currency


class Client(ClientContext):
    integration_status: IntegrationStatus
    source_mode: SourceMode
    last_sync_at: Timestamp | None


class Counts(Model):
    products: Qty
    orders: Qty
    inventory: Qty


class Coverage(Model):
    coverage_start: Date | None
    coverage_end: Date | None


class Integration(Coverage):
    client_id: Id
    status: IntegrationStatus
    source_mode: SourceMode
    last_sync_at: Timestamp | None
    counts: Counts
    warnings: list[str]


class SyncRequest(Model):
    incremental: StrictBool = False
    start: Timestamp
    end: Timestamp


class SyncQueued(Model):
    job_id: Id
    client_id: Id
    status: JobStatus


class SyncMetrics(Model):
    trigger: Trigger = "manual"
    progress: Progress = 0
    stage: str = "queued"
    fetched: Qty = 0
    inserted: Qty = 0
    updated: Qty = 0
    skipped: Qty = 0
    incremental: bool = False
    config_revision: Qty


class SyncJob(Coverage):
    metrics: SyncMetrics | None = None
    job_id: Id
    client_id: Id
    status: JobStatus
    source_mode: SourceMode
    counts: Counts
    warnings: list[str]
    error: Error | None


class RunQueued(Model):
    run_id: Id
    client_id: Id
    status: JobStatus


class RunSummary(Model):
    commerce_mode: AdapterType | None = Field(None, exclude_if=lambda v: v is None)
    calculation_mode: str | None = Field(None, exclude_if=lambda v: v is None)
    discovery_mode: str | None = Field(None, exclude_if=lambda v: v is None)
    mapping_mode: str | None = Field(None, exclude_if=lambda v: v is None)
    summary_provider: str | None = Field(None, exclude_if=lambda v: v is None)
    run_id: Id
    status: JobStatus
    trigger: Trigger
    source_mode: SourceMode
    as_of: Date


class Trace(Model):
    tool: Id
    status: JobStatus
    duration_ms: Qty
    result_count: Qty


class Run(RunSummary):
    client_id: Id
    stage: Stage
    progress: Progress
    started_at: Timestamp | None
    ended_at: Timestamp | None
    trace: list[Trace]
    error: Error | None


class KPIs(Model):
    forecasted_skus: Qty | None = None
    critical_shortages: Qty | None = None
    unknown_exposures: Qty | None = None
    upcoming_events: Qty
    at_risk_skus: Qty
    recommended_units: Qty | None
    revenue_at_risk: Money | None
    currency: Currency


class Dashboard(Model):
    client_id: Id
    run_id: Id | None
    source_mode: SourceMode
    as_of: Date | None
    stale: StrictBool
    kpis: KPIs | None
    coverage: Counts
    summary: str
    next_scheduled_run_at: Timestamp | None


class Reference(Model):
    recommendation_id: Id
    sku: Id
    event_id: Id | None


class ChatResponse(Model):
    answer: Id
    source_mode: SourceMode
    run_id: Id
    evidence: list[Reference]
    tool_calls: list[Trace]


class Scheduler(Model):
    service_enabled: bool = False
    demo_allowed: bool = False
    frequency: Literal["manual", "daily"] = "manual"
    execution_time: str | None = None
    sync_before_analysis: bool = True
    last_success_at: Timestamp | None = None
    last_failure: str | None = None
    last_sync_at: Timestamp | None = None
    run_id: Id | None = None
    status: JobStatus | None = None
    enabled: StrictBool
    last_run_at: Timestamp | None
    next_run_at: Timestamp | None
    timezone: Id


class HistoryPoint(Model):
    date: Date
    net_qty: Qty | None


class ForecastPoint(Model):
    date: Date
    quantity: Rate
    baseline: Rate | None = None
    increment: Rate | None = None
    factor: Rate | None = None
    event_ids: list[Id] = Field(default_factory=list)
    lower: Rate | None = None
    upper: Rate | None = None


class Metrics(Model):
    days: Qty
    observed: Rate
    mae: Rate
    rmse: Rate
    wape: Rate | None
    bias: float
    squared: Rate
    signed: float
    absolute: Rate


class Evaluation(Model):
    selection_folds: Qty | None = None
    holdout_folds: Qty | None = None
    holdout_start: Date | None = None
    naive: Metrics | None = None
    baseline: Metrics | None = None
    adjusted: Metrics | None = None


class ModelResult(Model):
    model: str | None
    version: str
    training_start: Date | None
    training_end_exclusive: Date
    days: Qty
    sales_days: Qty
    units: Rate
    confidence: Confidence
    reason: str | None
    evaluation: Evaluation
    baseline_total: Rate | None = None
    adjusted_total: Rate | None = None


class Sample(Model):
    date: Date
    baseline: Rate
    observed: Rate
    increment: float
    ratio: Rate | None
    days: Qty
    percent: float | None


class Association(Model):
    event_id: Id
    name: str
    status: EvidenceStatus
    samples: list[Sample]
    usable: Qty
    median: Rate | None
    variability: Rate | None
    factor: Rate


class Projection(Model):
    locations: list[Inventory]
    lead_days: Qty | None
    lead_source: LeadSource
    warnings: list[str]
    first_stockout: Date | None
    first_breach: Date | None
    unmet: Rate | None
    closing: Rate | None
    urgent: bool
    earliest_arrival: Date | None
    unavoidable: Rate | None
    window_start: Date | None = None
    window_end: Date | None = None
    window_days: Qty | None = None


class StockPoint(Model):
    date: Date
    projected_available_qty: float
    demand: Rate | None = None
    receipts: Qty | None = None
    unmet: Rate | None = None


class RecommendationDetail(Model):
    method: ModelResult | None = None
    projection: Projection | None = None
    associations: list[Association] = Field(default_factory=list)
    recommendation: Recommendation
    history: list[HistoryPoint]
    forecast: list[ForecastPoint]
    stock_timeline: list[StockPoint]


class SeasonalEvidence(Model):
    sku: Id
    event_id: Id
    baseline_daily_rate: Rate | None
    uplift: Rate | None
    usable_occurrences: Qty
    coverage_days: Qty
    confidence: Confidence
    assumptions: list[str]
    history: list[HistoryPoint]


class Forecast(Model):
    sku: Id
    event_ids: list[Id]
    window_start: Date
    window_end: Date
    baseline_qty: Qty | None
    forecast_qty: Qty | None
    pre_window_demand: Qty | None
    daily: list[ForecastPoint]
    evidence: SeasonalEvidence


class Action(Model):
    recommendation_id: Id
    reason: Id


class Summary(Model):
    summary: str
    actions: list[Action]


class RunRequest(Model):
    horizon_days: Annotated[StrictInt, Field(ge=1, le=180)] = 90
    as_of: Date | None = None


class ChatRequest(Model):
    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    run_id: Id | None = None


class Policy(Model):
    safety_stock_pct: Decimal = Field(Decimal(10), ge=0)
    assumed_lead_days: Qty = 14


class DatedOrderLine(OrderLine):
    ordered_at: Timestamp
    external_order_id: Id
