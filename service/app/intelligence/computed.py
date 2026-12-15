"""Run-local analytical state. Only the owning thread accesses the SQLAlchemy session."""

import asyncio
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from app import models as m
from app import schemas as s
from sqlalchemy import select

from .backtesting import pooled
from .forecast import VERSION, forecast_demand
from .inventory import calculate_restock
from .pipeline import Pipeline
from .sales_evidence import load_sales, midnight
from .seasonal import analyze_history, event_mask


def inventory_rows(db, tenant, skus):
    shipments = defaultdict(list)
    stock = defaultdict(list)
    for sh in db.scalars(
        select(m.InboundShipment)
        .filter_by(client_id=tenant)
        .where(m.InboundShipment.sku.in_(skus))
    ):
        shipments[sh.sku, sh.location_id].append(s.InboundShipment.model_validate(sh))
    for loc in db.scalars(
        select(m.Inventory)
        .filter_by(client_id=tenant)
        .where(m.Inventory.sku.in_(skus))
        .order_by(m.Inventory.location_id)
    ):
        values = {
            k: getattr(loc, k)
            for k in s.Inventory.model_fields
            if k != "inbound_shipments"
        }
        stock[loc.sku].append(
            s.Inventory(
                **values,
                inbound_shipments=shipments[loc.sku, loc.location_id]
                if loc.inbound_known
                else None,
            )
        )
    return stock


def policy(config):
    return {
        "safetyPct": config.get("safety_stock_pct", 10),
        "defaultLead": config.get("default_supplier_lead_time_days"),
        "freshnessDays": config.get("inventory_freshness_days", 7),
        "buffer": config.get("procurement_buffer_days", 0),
        "multiple": config.get("order_multiple", 1),
        "safetyMode": config.get("safety_stock_policy", "fixed"),
        "protection": "Full horizon, pooled stock, lost sales, receipts before demand",
        "evaluation": "28-day rolling origins, retrospective calendar and adjusted net sales",
        "uncertainty": "Empirical daily residual p10 to p90, uncalibrated",
        "overlap": "Maximum supported factor, capped at four",
    }


class ComputedPipeline(Pipeline):
    async def get_sales_evidence(self, args):
        self.cut = self.run.as_of
        self.mode = self.run.source_mode
        self.identifier = self.run.id
        self.report.mock_analytics = False
        self.report.calculation_mode = "computed"
        self.report.model_version = VERSION
        self.report.policy = policy(self.db.get(m.Client, self.ctx.id).settings)
        self.report.policy["cutoff"] = midnight(self.cut, self.ctx.timezone).isoformat()
        self.series, self.report.quality = load_sales(
            self.db, self.ctx, self.cut, self.products
        )
        if self.run.trigger == "scheduled" and not self.report.sync_id:
            self.report.warnings.append(
                "Pre-analysis sync disabled. Using the saved synchronization snapshot."
            )
        self.start = date.fromisoformat(self.report.quality["start"])
        self.related = defaultdict(list)
        self.measured = defaultdict(list)
        events = {e.id: e for e in self.report.events}
        for match in self.report.mappings:
            self.related[match.sku].append(events[match.event_id])

        def measure():
            for sku, events in self.related.items():
                x = self.series[sku]
                blocked = event_mask(self.start, len(x), events)
                for e in events:
                    self.measured[sku].append(
                        analyze_history(x, self.start, e, blocked)
                    )

        await asyncio.to_thread(measure)
        self.report.associations = {
            sku: [s.Association.model_validate(r) for r in values]
            for sku, values in self.measured.items()
        }
        statuses = {
            (sku, r["eventId"]): r["status"]
            for sku, values in self.measured.items()
            for r in values
        }
        self.report.mappings = [
            match.model_copy(
                update={"evidence_status": statuses[match.sku, match.event_id]}
            )
            for match in self.report.mappings
        ]
        return len(self.series), {
            "mock": False,
            "quality": self.report.quality,
            "supported": sum(v == "supported" for v in statuses.values()),
        }

    def predict(self):
        groups = defaultdict(list)
        for sku, p in self.products.items():
            q = self.report.quality
            reason = None
            if p.unit_of_measure != "EA":
                reason = "Unsupported unit of measure"
            elif q["unknownTestFlags"] and not q["eligibleOrders"]:
                reason = "Unknown test-order flags prevent eligible history"
            elif q["gapDays"] > 0 or not q["coverageDays"]:
                reason = "Missing continuous synchronization coverage at cutoff"
            elif not np.isfinite(self.series[sku]).any():
                reason = (
                    "Unknown test-order flags prevent eligible history"
                    if q["unknownTestFlags"]
                    else "No eligible net sales"
                )
            method, daily = forecast_demand(
                self.series[sku],
                self.start,
                self.cut,
                self.report.horizon_days,
                self.related[sku],
                self.measured[sku],
                reason,
            )
            self.forecasts[sku] = (method, daily)
            groups[p.category].append(method["evaluation"])
        self.report.evaluation = {
            "portfolio": pooled([m["evaluation"] for m, _ in self.forecasts.values()]),
            "categories": {key: pooled(items) for key, items in groups.items()},
        }
        self.report.quality["insufficientSkus"] = sum(
            not daily for _, daily in self.forecasts.values()
        )

    async def forecast_demand(self, args):
        await asyncio.to_thread(self.predict)
        count = sum(bool(d) for _, d in self.forecasts.values())
        return count, {
            "mock": False,
            "version": VERSION,
            "forecasted": count,
            "holdout": self.report.evaluation["portfolio"],
        }

    def project(self, stock):
        cfg = self.report.policy
        for sku, (method, daily) in self.forecasts.items():
            p = self.products[sku]
            price = p.unit_price if p.currency == self.ctx.currency else None
            state, projection, timeline = calculate_restock(
                daily, stock[sku], midnight(self.cut, self.ctx.timezone), price, cfg
            )
            notes = [
                "Pooled locations, lost sales, confirmed receipts only.",
                f"{cfg['safetyPct']}% reserve on window demand."
                if cfg["safetyMode"] == "fixed"
                else "Reserve unavailable for this policy.",
                *projection["warnings"],
            ]
            if cfg["safetyMode"] != "fixed":
                notes.append("Manual or days reserve requires planner review.")
                state.update(safety_stock_qty=None, restock_qty=None, order_by=None)
                projection.update(urgent=False, firstBreach=projection["firstStockout"])
                if not state["shortage_qty"]:
                    state["risk"] = "unknown"
            if method["reason"]:
                notes.append(method["reason"])
            if price is None:
                notes.append("No compatible unit price")
            if projection["urgent"]:
                notes.append(
                    "Urgent. Normal lead time may be too late. Review expedited supply."
                )
            best = max(self.measured[sku], key=lambda r: r["factor"], default=None)
            explanation = method["reason"] or f"{method['model']} daily demand. "
            if best:
                explanation += f" {best['name']} association {best['status']} across {best['usable']} usable occurrences."
            if projection["firstStockout"]:
                explanation += (
                    " First expected unmet demand on "
                    + projection["firstStockout"]
                    + "."
                )
            if projection["urgent"]:
                explanation += " Expedite review required."
            confidence = method["confidence"]
            if confidence != "unknown" and (
                projection["warnings"] or projection["leadSource"] == "assumption"
            ):
                confidence = "low"
            if (
                confidence == "low"
                and state["risk"] == "low"
                and projection["closing"] is not None
                and projection["closing"] <= 2 * (state["safety_stock_qty"] or 0)
            ):
                state["risk"] = "medium"
                notes.append(
                    "Limited confidence and closing stock within twice the reserve."
                )
            row = s.Recommendation(
                id=f"{self.identifier}:{sku}",
                run_id=self.identifier,
                client_id=self.ctx.id,
                sku=sku,
                product_name=p.name,
                currency=self.ctx.currency,
                confidence=confidence,
                explanation=explanation,
                event_ids=[e.id for e in self.related[sku]],
                evidence=s.Evidence(
                    baseline_daily_rate=method.get("baselineTotal", 0) / len(daily)
                    if daily
                    else None,
                    window_days=projection.get("windowDays"),
                    uplift=best["factor"] if best and daily else None,
                    usable_occurrences=best["usable"] if best else 0,
                    coverage_days=method["days"],
                    assumptions=notes,
                    source_mode=self.mode,
                ),
                **state,
            )
            self.rows.append(row)
            # Compact order series, dates reconstructed from this run's start.
            self.snapshots[sku] = {
                "start": str(self.start),
                "units": [int(v) if np.isfinite(v) else None for v in self.series[sku]],
                "forecast": daily,
                "stockTimeline": timeline,
                "method": method,
                "projection": projection,
                "unitPrice": str(price) if price is not None else None,
            }
        self.report.quality["unknownInventorySkus"] = sum(
            r.available_qty is None for r in self.rows
        )

    async def analyze_inventory(self, args):
        stock = inventory_rows(self.db, self.ctx.id, self.products)
        await asyncio.to_thread(self.project, stock)
        self.persist()
        return len(self.rows), {
            "mock": False,
            "critical": sum(r.risk == "critical" for r in self.rows),
            "unknown": sum(r.risk == "unknown" for r in self.rows),
            "policy": self.report.policy,
        }


def detail(row, report):
    data = row.snapshot
    if not data:
        return s.RecommendationDetail(
            recommendation=row, history=[], forecast=[], stock_timeline=[]
        )
    start = date.fromisoformat(data["start"])
    return s.RecommendationDetail(
        recommendation=row,
        method=data["method"],
        projection=data["projection"],
        history=[
            s.HistoryPoint(date=start + timedelta(days=i), net_qty=q)
            for i, q in enumerate(data["units"])
        ],
        associations=report.get("associations", {}).get(row.sku, []),
        forecast=data["forecast"],
        stock_timeline=data["stockTimeline"],
    )
