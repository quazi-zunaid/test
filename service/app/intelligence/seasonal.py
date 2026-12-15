"""Event-relative, matched-week evidence independent of the generator."""

from datetime import timedelta

import numpy as np


def window(first, last):
    return first - timedelta(days=14), min(
        last, first + timedelta(days=27)
    ) + timedelta(days=7)


def windows(event):
    if not event.verified or not event.start_date or not event.end_date:
        return []
    past = {
        (h.start_date, h.end_date)
        for h in event.historical_occurrences
        if h.source_url and h.end_date < event.start_date
    }
    return [*sorted(past)[-5:], (event.start_date, event.end_date)]


def event_mask(start, n, events):
    blocked = np.zeros(n, dtype=bool)
    for event in events:
        for dates in windows(event):
            a, b = window(*dates)
            blocked[max(0, (a - start).days) : max(0, (b - start).days)] = True
    return blocked


def analyze_history(x, start, event, blocked):
    samples = []
    for dates in windows(event)[:-1]:
        a, b = window(*dates)
        lo, hi = (a - start).days, (b - start).days
        if lo < 0 or hi > len(x) or not np.isfinite(x[lo:hi]).all():
            continue
        # Non-overlapping windows in whole weeks, strictly earlier than the event.
        span = hi - lo
        step = 7 * ((span + 6) // 7)
        controls = []
        for offset in range(step, step * 5, step):
            left, right = lo - offset, hi - offset
            if (
                left >= 0
                and not blocked[left:right].any()
                and np.isfinite(x[left:right]).all()
            ):
                controls.append(x[left:right].sum())
            if len(controls) == 2:
                break
        if len(controls) < 2:
            continue
        base = float(np.mean(controls))
        actual = float(x[lo:hi].sum())
        ratio = actual / base if base else None
        samples.append(
            {
                "date": str(dates[0]),
                "baseline": base,
                "observed": actual,
                "increment": actual - base,
                "ratio": ratio,
                "days": span,
                "percent": round(100 * (ratio - 1), 2) if ratio is not None else None,
            }
        )
    ratios = [r["ratio"] for r in samples if r["baseline"] >= 3]
    n = len(ratios)
    median = float(np.median(ratios)) if n else None
    variability = float(np.std(ratios)) if n else None
    status = "insufficient"
    if n >= 2 and np.isfinite(x).sum() >= 180:
        status = (
            "supported"
            if median >= 1.35
            and sum(v >= 1.2 for v in ratios) * 3 >= 2 * n
            and variability <= median
            and sum(r["increment"] for r in samples if r["baseline"] >= 3) >= 8
            else "unsupported"
        )
    factor = min(4.0, 1 + (median - 1) * n / (n + 1)) if status == "supported" else 1.0
    return {
        "eventId": event.id,
        "name": event.name,
        "status": status,
        "samples": samples,
        "usable": n,
        "median": median,
        "variability": variability,
        "factor": factor,
    }
