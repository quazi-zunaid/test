"""Isolated legacy demo-commerce replay. No event-specific evidence or actual forecast is inferred here."""

from datetime import date, timedelta

from app import schemas as s
from app.fixtures import fixture


def example():
    return s.Recommendation.model_validate(fixture("recommendations")["items"][0])


class MockAnalytics:
    def __init__(self, run_id: str, product: s.Product):
        self.run_id = run_id
        self.product = product

    def analyze_history(
        self,
        context: s.ClientContext,
        order_lines: list[s.DatedOrderLine],
        event: s.Event,
        coverage: s.Coverage,
    ) -> s.SeasonalEvidence:
        ctx = context
        product = self.product
        if any(line.sku != product.sku for line in order_lines):
            raise ValueError("Mixed SKU history")
        row = example().model_copy(update={"client_id": ctx.id})
        if (
            ctx.adapter_type != "synthetic"
            or product.client_id != ctx.id
            or event.client_id != ctx.id
            or product.sku != row.sku
        ):
            raise ValueError("No synthetic example for input")
        data = row.evidence
        replay = event.source_mode == "fixture"
        return s.SeasonalEvidence(
            sku=product.sku,
            event_id=event.id,
            baseline_daily_rate=data.baseline_daily_rate,
            uplift=data.uplift,
            usable_occurrences=data.usable_occurrences if replay else 0,
            coverage_days=data.coverage_days if replay else 0,
            confidence=row.confidence if replay else "unknown",
            assumptions=[
                "Mock analytics using the fixed LED scenario. No measured event uplift",
                *data.assumptions,
            ],
            history=[],
        )

    def forecast_demand(
        self,
        context: s.ClientContext,
        evidence: s.SeasonalEvidence,
        as_of: date,
        event: s.Event,
    ) -> s.Forecast:
        ctx = context
        row = example().model_copy(update={"client_id": ctx.id})
        if (
            ctx.adapter_type != "synthetic"
            or evidence.event_id != event.id
            or event.client_id != ctx.id
            or evidence.sku != row.sku
        ):
            raise ValueError("Invalid mock forecast input")
        return s.Forecast(
            sku=evidence.sku,
            event_ids=[event.id],
            window_start=event.start_date - timedelta(days=14),
            window_end=event.end_date,
            baseline_qty=row.baseline_qty,
            forecast_qty=row.forecast_qty,
            pre_window_demand=row.pre_window_demand,
            daily=[],
            evidence=evidence,
        )

    def consolidate(self, forecasts: list[s.Forecast]) -> s.Forecast:
        # Every event shares one fixed SKU scenario. Developer 3 will own overlap handling.
        if not forecasts or any(f.sku != self.product.sku for f in forecasts):
            raise ValueError("Invalid SKU scenarios")
        ids = list(dict.fromkeys(i for f in forecasts for i in f.event_ids))
        return forecasts[0].model_copy(update={"event_ids": ids})

    def calculate_restock(
        self,
        context: s.ClientContext,
        forecast: s.Forecast,
        inventory: list[s.Inventory],
        policy: s.Policy,
    ) -> s.Recommendation:
        ctx, product, stock = context, self.product, inventory
        if policy != s.Policy() or forecast.sku != product.sku:
            raise ValueError("No mock scenario for this input")
        row = example().model_copy(update={"client_id": ctx.id})
        if (
            ctx.adapter_type != "synthetic"
            or product.client_id != ctx.id
            or product.sku != row.sku
            or any(x.client_id != ctx.id or x.sku != product.sku for x in stock)
        ):
            raise ValueError("Invalid inventory scope")
        evidence = forecast.evidence
        replay = evidence.event_id == "evt-demo-1"
        row.id = f"{self.run_id}-{product.sku}"
        row.run_id = self.run_id
        row.product_name = product.name
        row.event_ids = forecast.event_ids
        row.baseline_qty = forecast.baseline_qty
        row.forecast_qty = forecast.forecast_qty
        row.confidence = evidence.confidence
        row.evidence.assumptions = evidence.assumptions
        row.evidence.coverage_days = evidence.coverage_days
        row.evidence.usable_occurrences = evidence.usable_occurrences
        row.explanation = "Mock scenario. " + row.explanation
        if not replay:
            row.order_by = None
        expected_stock = row.available_qty
        row.available_qty = stock[0].available_qty if len(stock) == 1 else None
        if (
            not stock
            or row.available_qty != expected_stock
            or product.unit_of_measure != "EA"
            or stock[0].incoming_qty != 0
            or stock[0].inbound_shipments != []
        ):
            row.eligible_incoming = None
            row.shortage_qty = None
            row.restock_qty = None
            row.order_by = None
            row.revenue_at_risk = None
            row.risk = "unknown"
            row.explanation = (
                "Stock does not match the mock scenario. No purchase guidance."
            )
        if product.currency != row.currency or product.unit_price != 500:
            row.revenue_at_risk = None
            row.currency = product.currency
        return row
