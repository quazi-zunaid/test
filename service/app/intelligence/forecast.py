"""Daily expected units. Decisions use floating demand through the final rounding boundary."""

from datetime import timedelta

import numpy as np

from .backtesting import metrics
from .seasonal import analyze_history, event_mask, window, windows

VERSION = "daily-v1"
FOLD = 28


def candidates(x, blocked, width):
    idx = np.flatnonzero(np.isfinite(x) & ~blocked)
    if len(idx) < 28:
        idx = np.flatnonzero(np.isfinite(x))
    y = x[idx]
    # Recent non-event weekdays, aligned to the origin (including gaps).
    recent = idx[-168:]
    mean = float(y[-56:].mean())
    weekday = [
        (x[recent[recent % 7 == i]].sum() + 7 * mean) / ((recent % 7 == i).sum() + 7)
        for i in range(7)
    ]
    return {
        "mean": np.full(width, y.mean()),
        "recent56": np.full(width, mean),
        "recent168": np.full(width, y[-168:].mean()),
        "weekday": np.take(weekday, (np.arange(width) + len(x)) % 7),
        "weighted": np.full(
            width,
            np.average(y[-112:], weights=np.exp(np.arange(-len(y[-112:]), 0) / 28)),
        ),
    }


def adjust(base, origin, events, evidence):
    factors = np.ones(len(base))
    ids = [[] for _ in base]
    for e, r in zip(events, evidence, strict=True):
        for dates in windows(e):
            a, b = window(*dates)
            lo, hi = max(0, (a - origin).days), min(len(base), (b - origin).days)
            if hi <= lo:
                continue
            factors[lo:hi] = np.maximum(factors[lo:hi], r["factor"])
            for i in range(lo, hi):
                ids[i].append(e.id)
    return base * factors, factors, ids


def backtest(x, start, events, mask):
    origins = [
        i
        for i in range(len(x) - FOLD, 55, -FOLD)
        if np.isfinite(x[i : i + FOLD]).all() and np.isfinite(x[:i]).sum() >= 56
    ][:19][::-1]
    if len(origins) < 4:
        return "mean", {}, []
    split = min(6, max(2, len(origins) // 2)) if len(origins) < 19 else 6
    scores = {}
    for i in origins[:split]:
        for name, pred in candidates(x[:i], mask[:i], FOLD).items():
            scores[name] = scores.get(name, 0.0) + float(
                ((x[i : i + FOLD] - pred) ** 2).sum()
            )
    name = min(scores, key=scores.get)
    actual, naive, baseline, adjusted = [], [], [], []
    for i in origins[split:]:
        origin = start + timedelta(days=i)
        train = x[:i]
        base = candidates(train, mask[:i], FOLD)[name]
        evidence = [analyze_history(train, start, e, mask[:i]) for e in events]
        prediction = adjust(base, origin, events, evidence)[0]
        actual.extend(x[i : i + FOLD])
        naive.extend([np.nanmean(train)] * FOLD)
        baseline.extend(base)
        adjusted.extend(prediction)
    report = {
        "selectionFolds": split,
        "holdoutFolds": len(origins) - split,
        "holdoutStart": str(start + timedelta(days=origins[split])),
        "naive": metrics(actual, naive),
        "baseline": metrics(actual, baseline),
        "adjusted": metrics(actual, adjusted),
    }
    return name, report, np.subtract(actual, adjusted)


def forecast_demand(x, start, cut, width, events, evidence, reason=None):
    known = np.isfinite(x)
    dates = np.flatnonzero(known)
    days = len(dates)
    meta = {
        "version": VERSION,
        "trainingStart": str(start + timedelta(days=int(dates[0]))) if days else None,
        "trainingEndExclusive": str(cut),
        "days": days,
        "salesDays": int((x > 0).sum()),
        "units": float(np.nansum(x)),
        "model": None,
        "confidence": "unknown",
        "evaluation": {},
    }
    if not days or days < 14 or not meta["salesDays"] or reason:
        meta["reason"] = (
            reason
            or "Insufficient history: need 14 covered days and positive eligible sales"
        )
        return meta, []
    mask = event_mask(start, len(x), events)
    name, report, residuals = backtest(x, start, events, mask)
    base = candidates(x, mask, width)[name]
    predicted, factors, ids = adjust(base, cut, events, evidence)
    ranges = len(residuals) >= 56
    lower, upper = np.quantile(residuals, [0.1, 0.9]) if ranges else (0, 0)
    error = report.get("adjusted", {}).get("wape")
    confidence = "low"
    if (
        days >= 180
        and meta["salesDays"] >= 30
        and days == len(x) - dates[0]
        and error is not None
        and error <= 2
    ):
        confidence = "high" if days >= 365 and error <= 0.5 else "medium"
        for e in evidence:
            if e["status"] == "insufficient":
                confidence = "low"
            elif (
                e["status"] == "supported"
                and (e["usable"] < 3 or e["variability"] > e["median"] * 0.5)
                and confidence == "high"
            ):
                confidence = "medium"
    meta.update(
        model=name,
        evaluation=report,
        confidence=confidence,
        baselineTotal=float(base.sum()),
        adjustedTotal=float(predicted.sum()),
        reason=None if report else "Limited history: mean fallback without holdout",
    )
    return meta, [
        {
            "date": str(cut + timedelta(days=i)),
            "baseline": float(base[i]),
            "quantity": float(q),
            "increment": float(q - base[i]),
            "eventIds": ids[i],
            "factor": float(factors[i]),
            "lower": max(0.0, float(q) + min(0.0, float(lower))) if ranges else None,
            "upper": float(q) + max(0.0, float(upper)) if ranges else None,
        }
        for i, q in enumerate(predicted)
    ]
