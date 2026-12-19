"""Deploy an immutable image using AWS CLI v2. Keep alias changes conditional."""
import json
import subprocess
import sys
import tempfile
import time
from probes import check

FUNCTION = "releaseguard"
ALIAS = "live"


def aws(action, *args):
    command = ["aws", "lambda", action, "--function-name", FUNCTION, *args]
    return subprocess.check_output(command, timeout=360)


def invoke(version, event):
    with tempfile.NamedTemporaryFile() as out:
        meta = json.loads(aws("invoke", "--qualifier", version, "--payload",
                              json.dumps(event), "--cli-binary-format",
                              "raw-in-base64-out", "--output", "json", out.name))
        if "FunctionError" in meta or meta["StatusCode"] != 200:
            raise RuntimeError(str(meta))
        return json.load(out)


def route(primary, revision, weights):
    config = json.dumps({"AdditionalVersionWeights": weights})
    print("Setting live", primary, config, flush=True)
    return json.loads(aws("update-alias", "--name", ALIAS, "--function-version",
                          primary, "--revision-id", revision, "--routing-config",
                          config, "--output", "json"))["RevisionId"]


def rollout(alias, candidate, probe=invoke, update=route, pause=time.sleep):
    old, rev = alias["FunctionVersion"], alias["RevisionId"]
    if alias.get("RoutingConfig", {}).get("AdditionalVersionWeights"):
        raise RuntimeError("Existing split detected. Inspect live before retrying.")
    if candidate == old:
        raise RuntimeError("Candidate already live")
    check(lambda event: probe(candidate, event))
    rev = update(old, rev, {candidate: .10})
    try:
        for _ in range(5):
            pause(12)
            for v in (candidate, ALIAS):
                check(lambda event: probe(v, event))
        rev = update(candidate, rev, {})
        pause(5)
        check(lambda event: probe(ALIAS, event))
    except BaseException:
        update(old, rev, {})
        raise


def deploy(uri):
    alias = json.loads(aws("get-alias", "--name", ALIAS, "--output", "json"))
    print("Previous version", alias["FunctionVersion"], flush=True)
    if alias.get("RoutingConfig", {}).get("AdditionalVersionWeights"):
        raise RuntimeError("Unfinished rollout")
    config = json.loads(aws("get-function-configuration", "--output", "json"))
    change = json.loads(aws("update-function-code", "--image-uri", uri,
                            "--revision-id", config["RevisionId"], "--publish",
                            "--output", "json"))
    version = change["Version"]
    subprocess.run(["aws", "lambda", "wait", "published-version-active",
                    "--function-name", FUNCTION, "--qualifier", version], check=True)
    print("Candidate version", version, flush=True)
    rollout(alias, version)
    print("Promoted", version)


if __name__ == "__main__":
    deploy(sys.argv[1])
