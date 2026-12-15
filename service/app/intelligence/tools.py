"""Read-only analytical views. Context and run are bound before any tool selection."""

from sqlalchemy import select

from app import models as m
from app import schemas as s
from app.db import Session
from app.integrations import llm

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

    @classmethod
    def load(cls, context, run, db):
        rows = db.scalars(
            select(m.Recommendation)
            .filter_by(client_id=context.id, run_id=run.id)
            .order_by(m.Recommendation.sku)
            .limit(50)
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
        return cls(
            context,
            run,
            [s.Recommendation.model_validate(r) for r in rows],
            [s.Event.model_validate(e) for e in snapshot],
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
            for e in r.event_ids
        ]
        return lines, refs, len(rows)


async def get_sku_forecast(
    context: s.ClientContext, run_id: str, sku: str
) -> s.RecommendationDetail:
    with Session() as db:
        rec = db.get(m.Recommendation, (context.id, run_id, sku))
        if rec is None:
            raise LookupError("Unknown recommendation")
        return s.RecommendationDetail(
            recommendation=rec, history=[], forecast=[], stock_timeline=[]
        )
