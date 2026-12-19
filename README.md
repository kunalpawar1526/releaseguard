# ReleaseGuard
**A Docker-based release policy service and a canary deployment pipeline for AWS Lambda**

A release can return successful HTTP responses and still make customers wait longer. ReleaseGuard compares two batches of request data, checks the slowest part of the latency distribution and flags server failures. The repository also implements a gradual release process for the policy service itself.

## Run in two minutes

Open **ReleaseGuard_Demo.html** in a browser for an offline snapshot. Choose **Slow**. The candidate responds in 270 ms, below the 500 ms ceiling, but its p95 increased 35% from 200 ms. That fails the 25% regression limit. Choose **Boundary** to see exactly 1% failures and a 25% increase still pass.

To run the actual Python code, use Ubuntu or WSL, Python 3.10+ and the extracted repository directory. No pip packages required.

```bash
python3 -m unittest -v
python3 demo.py
python3 dashboard.py
```

Open http://127.0.0.1:8080 and stop with Ctrl+C. Regenerate the portable demo with `python3 export_demo.py`. Regenerate JSON fixtures with `python3 probes.py`.

## How the parts connect

```mermaid
flowchart TD
  A[Pull request or main push] --> B[Unit tests and Docker build]
  B --> C[Six container contract probes]
  C --> D{Main and AWS configured?}
  D -->|No| E[Finish verification]
  D -->|Yes| F[Check image ID and assume AWS role]
  F --> G[Push to ECR and publish Lambda version]
  G --> H[Check candidate directly]
  H -->|Pass| I[Route 10% through live alias]
  H -->|Fail| J[Leave live unchanged]
  I --> K{Candidate and alias probes pass?}
  K -->|Yes| L[Promote and retest]
  K -->|No| M[Restore previous version]
  L -->|Failed retest| M
```

**Policy service.** Send an object with baseline and candidate arrays of 20–5,000 observations each. Each row contains numeric ms from 0 to 120000 and an integer HTTP status from 100 to 599. The nearest-rank p95 and 5xx rate determine PASS or BLOCK. Malformed batches return INVALID. See examples/ for complete inputs. These are illustrative engineering thresholds, with no statistical confidence guarantee. The function requires IAM-authorized invocation. No public endpoint is created.

**Deployment controller.** A valid BLOCK response for a known bad sample is a successful contract test. A wrong decision, incorrect p95, invocation error or failed probe is a deployment failure. After preflight, release.py runs five rounds at 12-second intervals against both the candidate and the weighted alias. Direct checks exercise the candidate even when random traffic misses it. The demo maps a blocked sample to an injected failure in the same controller, using in-memory routing and no delays. Live releases use synthetic contract checks, not customer metrics. The CloudWatch alarm tracks Lambda invocation errors separately and does not trigger rollback.

## Test the container locally

Install Docker with BuildKit. From the repository root run these commands. Wait for the container to start before probing.

```bash
docker build --platform linux/amd64 --provenance=false -t releaseguard:local .
docker run --rm -d --name rg-demo -p 127.0.0.1:9000:8080 releaseguard:local
url=http://127.0.0.1:9000/2015-03-31/functions/function/invocations
python3 probes.py "$url"
curl -sS -H 'Content-Type: application/json' --data-binary @examples/slow.json "$url"
docker stop rg-demo
```

## Publish and deploy

1. Create an empty GitHub repository named **releaseguard**. Keep the hidden .github directory when extracting. From the project root run the following, replacing the owner if necessary.

```bash
git init -b main
git add .
git commit -m "Build ReleaseGuard policy service and canary pipeline"
git remote add origin https://github.com/kunalpawar1526/releaseguard.git
git push -u origin main
```

2. Check the Actions tab. Verification can run without AWS. Protect main and review changes to workflows and deployment scripts. Only enable deployment after the first green run.
3. Use a sandbox AWS account. ECR storage, logging, alarms, Lambda and Actions usage can incur charges. Set a budget alert first. Install AWS CLI v2, Docker, Python and GitHub CLI in WSL. Authenticate with temporary AWS credentials and `gh auth login`. Verify the target with `aws sts get-caller-identity`. Use a bootstrap identity allowed to manage the resources in infra/base.yml, create Lambda functions and aliases, push images and pass the runtime role.
4. In IAM → Identity providers, check for the OpenID Connect provider https://token.actions.githubusercontent.com with audience sts.amazonaws.com. Add it only if missing. Follow [GitHub's AWS OIDC guide](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws). For a new repository using immutable subject claims, obtain its ID-qualified name below. If your repository uses the legacy subject format, set subject to simply owner/repository. The template adds the repo prefix and main branch restriction. Custom subject templates need a matching trust policy.

```bash
subject=$(gh api repos/kunalpawar1526/releaseguard --jq '"\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"')
echo "$subject"
bash infra/bootstrap.sh "$subject"
```

5. Run bootstrap once in a clean account/region with no conflicting releaseguard resources. It provisions the registry, roles, alarm and logs via CloudFormation in Mumbai, then creates the function and validates version 1 before creating live. If interrupted after function creation, inspect existing state before retrying. Set the printed **ECR_URI** and **AWS_ROLE_ARN** as GitHub repository **Actions variables** under Settings → Secrets and variables → Actions → Variables. Set the role last. No AWS access keys belong in GitHub.
6. Change the structured log message in app.py, commit and merge to main so the image differs from version 1. Watch the deployment logs. Check the alias and test the service after promotion.

```bash
export AWS_DEFAULT_REGION=ap-south-1
aws lambda get-alias --function-name releaseguard --name live
aws lambda invoke --function-name releaseguard --qualifier live \
  --payload fileb://examples/slow.json /tmp/rg-result.json
cat /tmp/rg-result.json
aws logs tail /aws/lambda/releaseguard --since 10m
```

A successful rollout should show a new primary version and no weighted secondary. Only clients targeting live participate in routing. Invoking the unqualified function bypasses the deployment controls. AWS may reject publishing identical code. Check the previous deployment before retrying.

## Recovery and cleanup

A killed runner, AWS outage or lost API response can leave a split or completed promotion behind. Conditional revision IDs help prevent overwriting another operator's change. Stop new deployments, inspect the live alias, find the previous healthy version in Actions logs and verify it with the probes before manually restoring it.

```bash
export AWS_DEFAULT_REGION=ap-south-1
aws lambda get-alias --function-name releaseguard --name live
read -rp "Verified previous version: " OLD
export OLD
python3 -c 'import os; from release import check,invoke; check(lambda event: invoke(os.environ["OLD"],event))'
# Continue only if the checks passed and the alias still needs recovery.
REV=$(aws lambda get-alias --function-name releaseguard --name live --query RevisionId --output text)
aws lambda update-alias --function-name releaseguard --name live --function-version "$OLD" \
  --routing-config '{"AdditionalVersionWeights":{}}' --revision-id "$REV"
```

To retire the sandbox, remove the GitHub role variable and wait for any run to finish. Confirm the account and region. Delete only the project Lambda function, then empty the releaseguard ECR repository in the AWS console. Delete the releaseguard CloudFormation stack and verify deletion. Leave shared OIDC providers intact. While running the project, retain images for all versions you need to invoke or restore.

## Interview notes

- Show the dashboard and explain why a fast average can hide tail latency. Run the tests, then show both branches of demo.py.
- Explain the difference between Docker image IDs and ECR manifest digests. The workflow compares image IDs across jobs and deploys the registry digest after pushing.
- Discuss why a small sample can miss a canary. For production, add independent rollback monitoring, real traffic analysis, scan enforcement, pinned action SHAs and image retention management. Scan-on-push alone does not block vulnerable images.
- Collect a successful Actions log, alias state, selected CloudWatch events and a redacted diagram after a real sandbox deployment. Avoid claiming savings, uptime or live results without measurements.

**Resume wording for the locally tested project**

- Built a Python release validator with p95 latency and HTTP 5xx checks, backed by 13 automated tests covering policy boundaries and deployment failures.
- Designed a Docker and GitHub Actions pipeline for Amazon ECR and AWS Lambda with OIDC authentication, 10% canary routing and rollback logic verified in local simulations.

**References** · [AWS Lambda container images](https://docs.aws.amazon.com/lambda/latest/dg/images-create.html) · [Weighted alias routing](https://docs.aws.amazon.com/lambda/latest/dg/configuring-alias-routing.html)
