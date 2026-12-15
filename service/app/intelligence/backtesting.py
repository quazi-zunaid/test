"""Fixed-width rolling origins with an untouched final year where possible."""

import numpy as np


def metrics(actual, predicted):
    y = np.asarray(actual)
    if not len(y):
        return None
    delta = np.asarray(predicted) - y
    absolute = float(np.abs(delta).sum())
    observed = float(y.sum())
    return {
        "days": len(y),
        "observed": observed,
        "absolute": absolute,
        "squared": float((delta**2).sum()),
        "signed": float(delta.sum()),
        "mae": absolute / len(y),
        "rmse": float(np.sqrt(np.mean(delta**2))),
        "wape": absolute / observed if observed else None,
        "bias": float(delta.mean()),
    }


def pooled(reports):
    result = {}
    for key in ("naive", "baseline", "adjusted"):
        valid = [r[key] for r in reports if r.get(key)]
        if not valid:
            continue
        n = sum(r["days"] for r in valid)
        volume = sum(r["observed"] for r in valid)
        error = sum(r["absolute"] for r in valid)
        result[key] = {
            "skus": len(valid),
            "days": n,
            "mae": error / n,
            "rmse": (sum(r["squared"] for r in valid) / n) ** 0.5,
            "wape": error / volume if volume else None,
            "bias": sum(r["signed"] for r in valid) / n,
        }
    return result
