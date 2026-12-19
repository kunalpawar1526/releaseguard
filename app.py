"""Evaluate a candidate against an existing release and a latency objective."""
import math
import json


def metrics(samples):
    if not isinstance(samples, list) or not 20 <= len(samples) <= 5000:
        raise ValueError("Each release needs 20 to 5000 requests")
    times = []
    errors = 0
    for row in samples:
        if not isinstance(row, dict):
            raise ValueError("Invalid request")
        ms, status = row.get("ms"), row.get("status")
        if type(ms) not in (float, int) or not 0 <= ms <= 120000:
            raise ValueError("Invalid latency")
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError("Invalid status")
        times.append(ms)
        errors += status >= 500
    n = len(times)
    return dict(requests=n, errors=errors, error_pct=100 * errors / n,
                p95_ms=sorted(times)[math.ceil(.95 * n) - 1])


def evaluate(event):
    if not isinstance(event, dict):
        raise ValueError("Expected JSON object")
    base, new = (metrics(event.get(key)) for key in ("baseline", "candidate"))
    reasons = []
    if new["error_pct"] > 1:
        reasons.append("5xx rate exceeds 1%")
    if new["p95_ms"] > 500:
        reasons.append("p95 exceeds 500 ms")
    if new["p95_ms"] > base["p95_ms"] * 1.25:
        reasons.append("p95 regression exceeds 25%")
    return dict(decision="BLOCK" if reasons else "PASS", reasons=reasons,
                baseline=base, candidate=new)


def handler(event, context):
    try:
        result = evaluate(event)
    except ValueError as exc:
        result = dict(decision="INVALID", error=str(exc))
    print(json.dumps(dict(decision=result["decision"],
                          version=getattr(context, "function_version", "local"))))
    return result
