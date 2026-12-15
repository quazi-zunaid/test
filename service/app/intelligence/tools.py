"""Read-only analytical views. Context and run are bound before any tool selection."""

from datetime import datetime
from decimal import Decimal

from app import models as m
from app import schemas as s
from app.db import Session
from app.integrations import llm
from sqlalchemy import select

from .inventory import calculate_restock
from .reporting import facts, value


class SKU(llm.Strict):
    sku: str


TOOLS = {
    "list_events": (llm.Empty, "Upcoming event dates and source links"),
    "list_risks": (llm.Empty, "All risk and restock facts for this run"),
    "get_sku_forecast": (
        SKU,
        "Demand, assumptions, exposure and procurement for one exact SKU",
    ),
    "get_inventory": (SKU, "Stock and eligible receipts for one exact SKU"),
    "get_run_summary": (llm.Empty, "Consolidated recommendations and action plan"),
}


class ReadTools:
    def __init__(self, context, run, rows, events):
        if (
            run.client_id != context.id
            or any(r.client_id != context.id or r.run_id != run.id for r in rows)
            or any(e.client_id != context.id for e in events)
        ):
            raise ValueError("Invalid tool scope")
        self.rows = {r.sku: r for r in rows}
        self.events = events
        self.report = run.analysis or {}
        self.source_mode = getattr(run, "source_mode", "fixture")
        self.run_id = run.id
        self.computed = self.report.get("calculationMode") == "computed"
        self.snapshot = lambda sku: None

    @classmethod
    def load(cls, context, run, db):
        rows = db.scalars(
            select(m.Recommendation)
            .filter_by(client_id=context.id, run_id=run.id)
            .order_by(m.Recommendation.sku)
            .limit(1000)
        )
        ids = select(m.RunEvent.event_id).filter_by(client_id=context.id, run_id=run.id)
        events = db.scalars(
            select(m.Event)
            .filter_by(client_id=context.id)
            .where(m.Event.id.in_(ids))
            .order_by(m.Event.start_date)
            .limit(5)
        )
        snapshot = run.analysis["events"] if run.analysis else events
        tool = cls(
            context,
            run,
            [s.Recommendation.model_validate(r) for r in rows],
            [s.Event.model_validate(e) for e in snapshot],
        )

        tool.snapshot = lambda sku: db.scalar(
            select(m.Recommendation.snapshot).filter_by(
                client_id=context.id, run_id=run.id, sku=sku
            )
        )
        return tool

    def computed_answer(self, question):
        import re

        lower = question.casefold()
        sku = next(
            (
                k
                for k in self.rows
                if re.search(
                    r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", question, re.IGNORECASE
                )
            ),
            None,
        )
        rows = list(self.rows.values())
        if sku:
            rows = [self.rows[sku]]
        elif re.search(r"\b[A-Za-z]+-\d+\b", question):
            return "get_sku_forecast", ["No matching SKU in this run."], []
        if not sku and any(
            k in lower for k in ("exposure", "sales at risk", "revenue at risk")
        ):
            amounts = [r.revenue_at_risk for r in rows if r.revenue_at_risk is not None]
            currencies = {r.currency for r in rows}
            if len(currencies) != 1 or not amounts:
                return "list_risks", ["Gross sales exposure unavailable."], []
            return (
                "list_risks",
                [
                    f"Estimated gross sales exposure {rows[0].currency} {sum(amounts):.2f} across {len(amounts)} priced SKUs. {len(rows) - len(amounts)} unavailable."
                ],
                [],
            )
        scenario = any(
            w in lower
            for w in [
                "what if",
                "suppose",
                "simulate",
                "arrives late",
                "delay",
                "what happens if",
            ]
        )
        if scenario or re.search(r"\blate\b", lower):
            if not ("incoming" in lower or "shipment" in lower or "receipt" in lower):
                return (
                    "get_inventory",
                    ["Unsupported scenario. The saved projection is unchanged."],
                    [],
                )
            if not sku:
                rows = [r for r in rows if r.eligible_incoming][:1]
            if not rows:
                return "get_inventory", ["No confirmed inbound within the horizon."], []
            row = rows[0]
            snap = self.snapshot(row.sku)
            match = re.search(r"(\d+) days?", lower)
            delay = min(365, int(match[1][:4])) if match else 7
            stock = [
                s.Inventory.model_validate(x) for x in snap["projection"]["locations"]
            ]
            state, _, _ = calculate_restock(
                snap["forecast"],
                stock,
                datetime.fromisoformat(self.report["policy"]["cutoff"]),
                Decimal(snap["unitPrice"]) if snap["unitPrice"] else None,
                self.report["policy"],
                delay,
            )
            return (
                "get_inventory",
                [
                    f"Hypothetical for {row.sku} with all confirmed receipts delayed {delay} days. Shortage {value(state['shortage_qty'])} units versus {value(row.shortage_qty)} saved. No changes made."
                ],
                rows,
            )
        if (
            not sku
            and any(
                term in lower
                for term in ("additional units", "how many units", "total restock")
            )
            and any(
                term in lower
                for term in ("procure", "restock", "reorder", "purchase", "replenish")
            )
        ):
            quantities = [r.restock_qty for r in rows]
            if not quantities or None in quantities:
                return (
                    "list_risks",
                    [
                        "Total replenishment unavailable because one or more recommendations are missing."
                    ],
                    [],
                )
            return (
                "list_risks",
                [
                    f"Recommended replenishment totals {sum(quantities)} units across {sum(q > 0 for q in quantities)} products."
                ],
                [],
            )
        if any(k in lower for k in ("accur", "wape", "backtest", "error", "reliab")):
            stats = (
                self.snapshot(sku)["method"]["evaluation"]
                if sku
                else self.report["evaluation"]["portfolio"]
            ).get("adjusted")
            if not stats:
                return (
                    "get_sku_forecast",
                    ["Insufficient history for a holdout."],
                    rows[:1] if sku else [],
                )
            wape = (
                f"{stats['wape']:.1%}" if stats["wape"] is not None else "unavailable"
            )
            return (
                "get_sku_forecast",
                [
                    f"{sku or 'Portfolio'} retrospective daily holdout. MAE {stats['mae']:.3f}, RMSE {stats['rmse']:.3f}, WAPE {wape}, bias {stats['bias']:.3f}."
                ],
                rows if sku else [],
            )
        if not sku and ("insufficient" in lower or "limited history" in lower):
            rows = [
                r
                for r in rows
                if r.forecast_qty is None or r.evidence.coverage_days < 56
            ]
            return (
                "list_risks",
                [
                    "Limited history or no forecast: "
                    + (", ".join(r.sku for r in rows) or "none")
                ],
                rows,
            )
        if not sku and ("event" in lower or "holiday" in lower) and "risk" not in lower:
            return (
                "list_events",
                self.execute("list_events", llm.Empty())[0]
                or ["No events in this run."],
                [],
            )
        if not sku:
            event = next((e for e in self.events if e.name.casefold() in lower), None)
            if event:
                rows = [r for r in rows if event.id in r.event_ids]
            elif "sufficient" in lower:
                rows = [r for r in rows if r.risk == "low" and r.restock_qty == 0]
            elif "immediate" in lower:
                rows = [r for r in rows if r.risk == "critical"]
            elif any(w in lower for w in ("run out", "stockout", "shortage")):
                rows = [r for r in rows if r.shortage_qty]
            rows.sort(
                key=lambda r: (
                    ["critical", "high", "medium", "unknown", "low"].index(r.risk),
                    -(r.shortage_qty or 0),
                )
            )
        lines = []
        if len(rows) > 10:
            lines.append(f"Showing the first 10 of {len(rows)} by risk.")
        for r in rows[:10]:
            lines.append(facts(r) + " " + r.explanation)
            if sku:
                snapshot = self.snapshot(sku)
                method = snapshot["method"]
                projection = snapshot["projection"]
                lines.append(
                    f"Supplier lead time {value(projection['leadDays'])} days ({projection['leadSource']}). Safety stock {value(r.safety_stock_qty)}. "
                    + " ".join(projection["warnings"])
                )
                lines.append(
                    f"{method['units']:g} eligible net units in {method['days']} observed days. Model {value(method['model'])}."
                )
                lines.extend(
                    x["reason"] for x in self.report["mappings"] if x["sku"] == sku
                )
                for a in self.report["associations"].get(sku, []):
                    lines.append(f"{a['name']} historical evidence: {a['status']}.")
                    lines.extend(
                        f"{a['name']} {x['date']} observed {x['observed']:g} vs baseline {x['baseline']:g}."
                        for x in a["samples"]
                    )
        return (
            "get_sku_forecast" if sku else "list_risks",
            lines or ["No matching products."],
            rows[:10],
        )

    def execute(self, name, args):
        if name not in TOOLS or not isinstance(args, TOOLS[name][0]):
            raise ValueError("Invalid tool")
        if name == "list_events":
            lines = []
            for event in self.events:
                label = (
                    "simulation"
                    if event.source_mode == "fixture"
                    else "verified"
                    if event.verified
                    else "tentative"
                )
                refs = ", ".join(src.url or src.title for src in event.sources)
                history = ", ".join(
                    f"{h.start_date} ({h.source_url or 'simulation'})"
                    for h in event.historical_occurrences
                )
                lines.append(
                    f"{event.name} ({label}, {event.region}), {event.start_date} to {event.end_date}. Sources: {refs}. Prior occurrences: {history or 'unknown'}."
                )
                if self.computed:
                    mappings = [
                        m for m in self.report["mappings"] if m["eventId"] == event.id
                    ]
                    supported = [
                        m["sku"] for m in mappings if m["evidenceStatus"] == "supported"
                    ]
                    lines[-1] += (
                        f" Historical evidence supported {len(supported)} of {len(mappings)} product mappings."
                    )
                    if supported:
                        lines[-1] += (
                            " Supported products include "
                            + ", ".join(supported[:5])
                            + "."
                        )
            return lines, [], len(lines)
        rows = list(self.rows.values())
        if isinstance(args, SKU):
            row = self.rows.get(args.sku)
            if not row:
                return ["No recommendation for that SKU in this run."], [], 0
            rows = [row]
        lines = []
        if name == "get_inventory":
            lines = [
                f"{row.sku}: available {value(row.available_qty)}, eligible inbound {value(row.eligible_incoming)}."
            ]
        elif name == "get_sku_forecast":
            lines = [
                facts(row)
                + " "
                + row.explanation
                + " Assumptions: "
                + ", ".join(row.evidence.assumptions)
            ]
        elif name == "get_run_summary" and self.report.get("summary"):
            summary = s.Summary.model_validate(self.report["summary"])
            lines = [summary.summary, *[a.reason for a in summary.actions]]
        else:
            lines = [facts(r) for r in rows]
        refs = [
            s.Reference(recommendation_id=r.id, sku=r.sku, event_id=e)
            for r in rows
            for e in (r.event_ids or [None])
        ]
        return lines, refs, len(rows)


async def get_sku_forecast(
    context: s.ClientContext, run_id: str, sku: str
) -> s.RecommendationDetail:
    with Session() as db:
        rec = db.get(m.Recommendation, (context.id, run_id, sku))
        if rec is None:
            raise LookupError("Unknown recommendation")
        from .computed import detail

        return detail(rec, db.get(m.Run, (context.id, run_id)).analysis or {})
