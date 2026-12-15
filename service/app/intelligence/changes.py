"""Compare only compatible completed snapshots, never current stock against old forecasts."""

from app import models as m
from sqlalchemy import select


def compare(db, run, report, rows):
    prior = db.scalar(
        select(m.Run)
        .filter_by(client_id=run.client_id, status="completed")
        .where(
            m.Run.id != run.id, m.Run.analysis["calculationMode"].astext == "computed"
        )
        .order_by(m.Run.ended_at.desc())
        .limit(1)
    )
    if not prior:
        return {"reason": "No previous successful computed analysis."}
    old = prior.analysis
    data = report.model_dump(mode="json")
    fields = (
        "commerceMode",
        "discoveryMode",
        "mappingMode",
        "modelVersion",
        "horizonDays",
        "region",
        "timezone",
        "currency",
        "configRevision",
        "policy",
    )
    if prior.as_of != run.as_of or any(old.get(k) != data.get(k) for k in fields):
        return {
            "reason": "Previous cutoff, configuration, providers or policy differs."
        }
    before = {
        r.sku: r
        for r in db.scalars(
            select(m.Recommendation).filter_by(client_id=run.client_id, run_id=prior.id)
        )
    }
    if set(before) != {r.sku for r in rows} or not rows:
        return {"reason": "Catalog coverage differs or is empty."}
    at_risk = {"critical", "high", "medium"}
    changes = {
        "previousRunId": prior.id,
        "newRisks": [],
        "newCritical": [],
        "resolved": [],
        "restock": [],
        "deadlines": [],
        "exposureDelta": None,
    }
    delta = 0
    known = True
    for row in rows:
        prev = before[row.sku]
        if prev.risk == "low" and row.risk in at_risk:
            changes["newRisks"].append(row.sku)
        if prev.risk != "critical" and row.risk == "critical":
            changes["newCritical"].append(row.sku)
        if prev.risk in at_risk and row.risk == "low":
            changes["resolved"].append(row.sku)
        for name, key in (("restock", "restock_qty"), ("deadlines", "order_by")):
            a, b = getattr(prev, key), getattr(row, key)
            if a != b:
                changes[name].append(
                    {
                        "sku": row.sku,
                        "from": str(a) if a is not None else None,
                        "to": str(b) if b is not None else None,
                    }
                )
        if prev.currency != row.currency or None in (
            row.revenue_at_risk,
            prev.revenue_at_risk,
        ):
            known = False
        else:
            delta += row.revenue_at_risk - prev.revenue_at_risk
    if known:
        changes["exposureDelta"] = str(delta)
    return changes
