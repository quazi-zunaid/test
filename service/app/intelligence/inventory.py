"""One pooled lost-sales simulation per SKU. Receipts precede same-day demand."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from math import ceil, fsum


def units(value):
    return ceil(round(value, 10))


def calculate_restock(daily, stock, cutoff, price, policy, delay=0):
    day = cutoff.date()
    dates = [date.fromisoformat(d["date"]) for d in daily]
    horizon = len(daily)
    warnings = set()
    valid = bool(stock)
    receipts = [0] * horizon
    supply = 0
    lead = []
    assumed = False
    known_lead = bool(stock)
    seen = set()
    sources = []
    for loc in stock:
        if loc.observed_at > cutoff:
            valid = known_lead = False
            warnings.add("Snapshot after cutoff")
            continue
        if cutoff - loc.observed_at > timedelta(days=policy["freshnessDays"]):
            warnings.add("Stale inventory")
            valid = False
        if loc.available_qty is None:
            valid = False
            warnings.add("Unknown availability")
        else:
            supply += loc.available_qty
        if loc.lead_time_source == "unknown" or loc.lead_days is None:
            if policy.get("defaultLead") is None:
                known_lead = False
            else:
                lead.append(policy["defaultLead"])
                assumed = True
        else:
            lead.append(loc.lead_days)
            assumed |= loc.lead_time_source == "assumption"
        if loc.inbound_shipments is None:
            warnings.add("Unknown incoming inventory")
        for shipment in loc.inbound_shipments or []:
            key = (loc.location_id, shipment.shipment_id)
            if key in seen:
                continue
            seen.add(key)
            if shipment.status != "confirmed":
                warnings.add(shipment.status.title() + " receipt excluded")
            elif shipment.eta is None:
                warnings.add("Missing ETA")
            elif shipment.eta < day:
                warnings.add("Overdue receipt")
            else:
                index = (shipment.eta - day).days + delay
                if index < horizon:
                    receipts[index] += shipment.quantity
                else:
                    warnings.add("Receipt outside horizon")
        sources.append(loc.model_dump(mode="json"))
    if not stock:
        warnings.add("Missing inventory")
    days = max(lead) if known_lead and lead else None
    if days is None:
        warnings.add("Unknown supplier lead time")
    state = {
        "available_qty": supply if valid else None,
        "eligible_incoming": sum(receipts)
        if horizon
        and valid
        and ("Unknown incoming inventory" not in warnings or sum(receipts))
        else None,
        "baseline_qty": None,
        "forecast_qty": None,
        "pre_window_demand": None,
        "shortage_qty": None,
        "safety_stock_qty": None,
        "restock_qty": None,
        "order_by": None,
        "risk": "unknown",
        "revenue_at_risk": None,
    }
    evidence = {
        "locations": sources,
        "leadDays": days,
        "leadSource": "unknown"
        if days is None
        else "assumption"
        if assumed
        else "confirmed",
        "warnings": sorted(warnings),
        "firstStockout": None,
        "firstBreach": None,
        "unmet": None,
        "closing": None,
        "urgent": False,
        "earliestArrival": str(day + timedelta(days=days))
        if days is not None
        else None,
        "unavoidable": None,
    }
    if not daily:
        return state, evidence, []
    event_days = [i for i, d in enumerate(daily) if d["eventIds"]]
    first, last = (min(event_days), max(event_days) + 1) if event_days else (0, horizon)
    window = [daily[i] for i in event_days] if event_days else daily
    forecast = fsum(d["quantity"] for d in window)
    safety = units(forecast * policy["safetyPct"] / 100)
    state.update(
        baseline_qty=units(fsum(d["baseline"] for d in window)),
        forecast_qty=units(forecast),
        pre_window_demand=units(fsum(d["quantity"] for d in daily[:first])),
        safety_stock_qty=safety,
    )
    evidence.update(
        windowStart=str(dates[first]),
        windowEnd=str(dates[last - 1]),
        windowDays=len(window),
    )
    if not valid:
        return state, evidence, []
    balance = supply
    unmet = unavoidable = 0.0
    breach = stockout = None
    timeline = []
    for i, d in enumerate(daily):
        net = round(balance + receipts[i] - d["quantity"], 12)
        lost = max(0.0, -net)
        balance = max(net, 0.0)
        unmet += lost
        if days is not None and i < days:
            unavoidable += lost
        if lost and stockout is None:
            stockout = dates[i]
        if (lost or balance < safety) and breach is None:
            breach = dates[i]
        timeline.append(
            {
                "date": d["date"],
                "projectedAvailableQty": balance,
                "receipts": receipts[i],
                "unmet": lost,
                "demand": d["quantity"],
            }
        )
    # Horizon is the coverage target. Cumulative lost sales are the peak
    # deficit. A later receipt can cover closing reserve but cannot undo a loss.
    needed = units(unmet + max(0, safety - balance))
    multiple = policy["multiple"]
    restock = ((needed + multiple - 1) // multiple) * multiple
    deadline = (
        breach - timedelta(days=days + policy["buffer"])
        if restock and days is not None and breach
        else None
    )
    urgent = bool(deadline and deadline < day)
    risk = (
        "critical"
        if unmet and (unavoidable or urgent)
        else "high"
        if unmet
        else "medium"
        if restock
        else "low"
    )
    exposure = (
        (Decimal(str(round(unmet, 10))) * price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if price is not None
        else None
    )
    state.update(
        shortage_qty=units(unmet),
        restock_qty=restock,
        order_by=deadline,
        risk=risk,
        revenue_at_risk=exposure,
    )
    evidence.update(
        firstStockout=str(stockout) if stockout else None,
        firstBreach=str(breach) if breach else None,
        unmet=unmet,
        closing=balance,
        urgent=urgent,
        unavoidable=unavoidable if days is not None else None,
    )
    return state, evidence, timeline
