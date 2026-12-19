import json
from pathlib import Path


def cases():
    base = [{"ms": 200, "status": 200}] * 100
    for name, ms, failures, decision in [
        ("healthy", 210, 0, "PASS"), ("boundary", 250, 1, "PASS"),
        ("slow", 270, 0, "BLOCK"), ("errors", 210, 2, "BLOCK"),
        ("outage", 820, 10, "BLOCK")]:
        new = [dict(ms=ms, status=503 if i < failures else 200) for i in range(100)]
        yield name, dict(baseline=base, candidate=new), decision
    yield "empty", {}, "INVALID"


def check(invoke):
    for name, event, expected in cases():
        result = invoke(event)
        if result.get("decision") != expected:
            raise RuntimeError(f"{name}: expected {expected}, received {result}")
        if expected != "INVALID":
            if result["candidate"]["p95_ms"] != event["candidate"][0]["ms"]:
                raise RuntimeError(f"{name}: incorrect p95")


if __name__ == "__main__":
    import sys
    import urllib.request

    def invoke(event):
        req = urllib.request.Request(sys.argv[1], data=json.dumps(event).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.load(response)

    if len(sys.argv) > 1:
        check(invoke)
    else:
        for name, event, _ in cases():
            Path(f"examples/{name}.json").write_text(json.dumps(event) + "\n")
