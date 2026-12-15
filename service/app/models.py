from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Client(Base):
    __tablename__ = "clients"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    adapter_type = Column(
        Enum(
            "kibo",
            "synthetic",
            name="clients_adapter_type",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    region = Column(String, nullable=False)
    timezone = Column(String, nullable=False)
    currency = Column(String(3), nullable=False)
    settings = Column(JSONB(none_as_null=True), nullable=False)


class Product(Base):
    __tablename__ = "products"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    sku = Column(String, primary_key=True)
    external_product_id = Column(String, nullable=False)
    name = Column(String, nullable=False)
    description = Column(String)
    category = Column(String, nullable=False)
    category_path = Column(ARRAY(String), nullable=False)
    active = Column(Boolean, nullable=False)
    unit_price = Column(Numeric(18, 2))
    currency = Column(String(3), nullable=False)
    unit_of_measure = Column(String, nullable=False)
    updated_at = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("unit_price >= 0"),)


class Order(Base):
    __tablename__ = "orders"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    external_order_id = Column(String, primary_key=True)
    ordered_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True))
    status = Column(
        Enum(
            "pending",
            "confirmed",
            "completed",
            "cancelled",
            "unknown",
            name="orders_status",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    region = Column(String)
    currency = Column(String(3), nullable=False)
    is_test = Column(Boolean)
    __table_args__ = (Index("ix_orders_client_ordered_at", "client_id", "ordered_at"),)


class OrderLine(Base):
    __tablename__ = "order_lines"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    external_order_id = Column(String, primary_key=True)
    external_line_id = Column(String, primary_key=True)
    sku = Column(String, nullable=False)
    ordered_qty = Column(Integer, nullable=False)
    cancelled_qty = Column(Integer)
    returned_qty = Column(Integer)
    net_qty = Column(Integer)
    unit_price = Column(Numeric(18, 2))
    __table_args__ = (
        CheckConstraint("ordered_qty >= 0"),
        CheckConstraint("cancelled_qty >= 0"),
        CheckConstraint("returned_qty >= 0"),
        CheckConstraint("net_qty >= 0"),
        CheckConstraint("unit_price >= 0"),
        ForeignKeyConstraint(
            ["client_id", "sku"], ["products.client_id", "products.sku"]
        ),
        ForeignKeyConstraint(
            ["client_id", "external_order_id"],
            ["orders.client_id", "orders.external_order_id"],
        ),
        Index("ix_order_lines_client_sku", "client_id", "sku"),
    )


class Inventory(Base):
    __tablename__ = "inventory"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    sku = Column(String, primary_key=True)
    location_id = Column(String, primary_key=True)
    available_qty = Column(Integer)
    on_hand_qty = Column(Integer)
    reserved_qty = Column(Integer)
    incoming_qty = Column(Integer)
    incoming_eta = Column(Date)
    lead_days = Column(Integer)
    lead_time_source = Column(
        Enum(
            "confirmed",
            "assumption",
            "unknown",
            name="inventory_lead_time_source",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    observed_at = Column(DateTime(timezone=True), nullable=False)
    inbound_known = Column(Boolean, nullable=False)
    __table_args__ = (
        CheckConstraint("available_qty >= 0"),
        CheckConstraint("on_hand_qty >= 0"),
        CheckConstraint("reserved_qty >= 0"),
        CheckConstraint("incoming_qty >= 0"),
        CheckConstraint("lead_days >= 0"),
        ForeignKeyConstraint(
            ["client_id", "sku"], ["products.client_id", "products.sku"]
        ),
    )


class InboundShipment(Base):
    __tablename__ = "inbound_shipments"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    sku = Column(String, primary_key=True)
    location_id = Column(String, primary_key=True)
    shipment_id = Column(String, primary_key=True)
    quantity = Column(Integer, nullable=False)
    eta = Column(Date)
    status = Column(
        Enum(
            "confirmed",
            "tentative",
            "unknown",
            name="inbound_shipments_status",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    __table_args__ = (
        CheckConstraint("quantity >= 0"),
        ForeignKeyConstraint(
            ["client_id", "sku", "location_id"],
            ["inventory.client_id", "inventory.sku", "inventory.location_id"],
        ),
    )


class SyncJob(Base):
    __tablename__ = "sync_jobs"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    id = Column(String, primary_key=True)
    started_at = Column(DateTime(timezone=True))
    ended_at = Column(DateTime(timezone=True))
    coverage_start = Column(Date)
    coverage_end = Column(Date)
    status = Column(
        Enum(
            "queued",
            "running",
            "completed",
            "partial",
            "failed",
            name="sync_jobs_status",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    source_mode = Column(
        Enum(
            "fixture",
            "live",
            "export",
            "cached",
            name="sync_jobs_source_mode",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    counts = Column(JSONB(none_as_null=True), nullable=False)
    warnings = Column(ARRAY(String), nullable=False)
    error = Column(JSONB(none_as_null=True))
    __table_args__ = (
        Index("ix_sync_jobs_client_started_at", "client_id", "started_at"),
    )


class Event(Base):
    __tablename__ = "events"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    id = Column(String, primary_key=True)
    event_key = Column(String, nullable=False)
    name = Column(String, nullable=False)
    type = Column(
        Enum(
            "festival",
            "sports",
            "season",
            "commercial",
            "other",
            name="events_type",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    region = Column(String, nullable=False)
    start_date = Column(Date)
    end_date = Column(Date)
    verified = Column(Boolean, nullable=False)
    source_mode = Column(
        Enum(
            "fixture",
            "live",
            "export",
            "cached",
            name="events_source_mode",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    sources = Column(JSONB(none_as_null=True), nullable=False)
    historical_occurrences = Column(JSONB(none_as_null=True), nullable=False)
    __table_args__ = (
        Index("ix_events_client_start_date", "client_id", "start_date"),
        UniqueConstraint("client_id", "event_key"),
    )


class EventProduct(Base):
    __tablename__ = "event_products"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    event_id = Column(String, primary_key=True)
    sku = Column(String, primary_key=True)
    relevance = Column(
        Enum(
            "high",
            "medium",
            "low",
            name="event_products_relevance",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    reason = Column(String, nullable=False)
    evidence_status = Column(
        Enum(
            "hypothesis",
            "supported",
            "unsupported",
            "insufficient",
            name="event_products_evidence_status",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "sku"], ["products.client_id", "products.sku"]
        ),
        ForeignKeyConstraint(
            ["client_id", "event_id"], ["events.client_id", "events.id"]
        ),
    )


class Run(Base):
    __tablename__ = "runs"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    id = Column(String, primary_key=True)
    status = Column(
        Enum(
            "queued",
            "running",
            "completed",
            "partial",
            "failed",
            name="runs_status",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    trigger = Column(
        Enum(
            "manual",
            "scheduled",
            name="runs_trigger",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    source_mode = Column(
        Enum(
            "fixture",
            "live",
            "export",
            "cached",
            name="runs_source_mode",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    as_of = Column(Date, nullable=False)
    stage = Column(
        Enum(
            "queued",
            "sync",
            "discovery",
            "mapping",
            "forecast",
            "inventory",
            "summary",
            "done",
            name="runs_stage",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    progress = Column(Integer, nullable=False)
    started_at = Column(DateTime(timezone=True))
    ended_at = Column(DateTime(timezone=True))
    analysis = Column(JSONB(none_as_null=True))
    trace = Column(JSONB(none_as_null=True), nullable=False)
    error = Column(JSONB(none_as_null=True))
    __table_args__ = (
        CheckConstraint("progress >= 0 AND progress <= 100"),
        Index("ix_runs_client_as_of", "client_id", "as_of"),
    )


class RunEvent(Base):
    __tablename__ = "run_events"
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    run_id = Column(String, primary_key=True)
    event_id = Column(String, primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "event_id"], ["events.client_id", "events.id"]
        ),
        ForeignKeyConstraint(["client_id", "run_id"], ["runs.client_id", "runs.id"]),
    )


class Recommendation(Base):
    __tablename__ = "recommendations"
    id = Column(String, nullable=False)
    client_id = Column(String, ForeignKey("clients.id"), primary_key=True)
    run_id = Column(String, primary_key=True)
    sku = Column(String, primary_key=True)
    product_name = Column(String, nullable=False)
    event_ids = Column(ARRAY(String), nullable=False)
    baseline_qty = Column(Integer)
    forecast_qty = Column(Integer)
    pre_window_demand = Column(Integer)
    available_qty = Column(Integer)
    eligible_incoming = Column(Integer)
    shortage_qty = Column(Integer)
    safety_stock_qty = Column(Integer)
    restock_qty = Column(Integer)
    order_by = Column(Date)
    risk = Column(
        Enum(
            "critical",
            "high",
            "medium",
            "low",
            "unknown",
            name="recommendations_risk",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    confidence = Column(
        Enum(
            "high",
            "medium",
            "low",
            "unknown",
            name="recommendations_confidence",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    revenue_at_risk = Column(Numeric(18, 2))
    currency = Column(String(3), nullable=False)
    explanation = Column(String, nullable=False)
    evidence = Column(JSONB(none_as_null=True), nullable=False)
    __table_args__ = (
        CheckConstraint("baseline_qty >= 0"),
        CheckConstraint("forecast_qty >= 0"),
        CheckConstraint("pre_window_demand >= 0"),
        CheckConstraint("available_qty >= 0"),
        CheckConstraint("eligible_incoming >= 0"),
        CheckConstraint("shortage_qty >= 0"),
        CheckConstraint("safety_stock_qty >= 0"),
        CheckConstraint("restock_qty >= 0"),
        CheckConstraint("revenue_at_risk >= 0"),
        ForeignKeyConstraint(
            ["client_id", "sku"], ["products.client_id", "products.sku"]
        ),
        ForeignKeyConstraint(["client_id", "run_id"], ["runs.client_id", "runs.id"]),
        Index("ix_recommendations_client_sku", "client_id", "sku"),
        UniqueConstraint("client_id", "run_id", "id"),
    )
