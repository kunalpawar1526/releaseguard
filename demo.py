"""Offline simulation using the same rollout logic as CI."""
from app import evaluate
from release import rollout


def simulate(failure):
    state = {"FunctionVersion": "1", "RevisionId": "0", "weights": {}}
    history = []

    def update(version, rev, weights):
        if rev != state["RevisionId"]:
            raise RuntimeError("Concurrent update")
        state.update(FunctionVersion=version, RevisionId=str(int(rev)+1), weights=weights)
        history.append(dict(primary=version, candidate_pct=round(weights.get("2", 0)*100),
                            stage="Canary" if weights else "Promoted" if version=="2" else "Rolled back"))
        return state["RevisionId"]

    def probe(v, event):
        if failure and state["weights"] and v == "2":
            return {"decision": "BLOCK"}
        try:
            return evaluate(event)
        except ValueError:
            return {"decision": "INVALID"}

    try:
        rollout(state.copy(), "2", probe, update, lambda _: None)
    except RuntimeError as exc:
        if not failure or "healthy: expected PASS" not in str(exc):
            raise
    return history


if __name__ == "__main__":
    for fault in [False, True]:
        print("Injected fault" if fault else "Healthy release", simulate(fault))
