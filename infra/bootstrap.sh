#!/usr/bin/env bash
set -euo pipefail
export AWS_DEFAULT_REGION=ap-south-1 AWS_PAGER=""
repo=${1:?Pass GitHub owner/repository}
aws sts get-caller-identity
aws cloudformation deploy --stack-name releaseguard --template-file infra/base.yml \
  --capabilities CAPABILITY_IAM --parameter-overrides "Repo=$repo"
output() {
  aws cloudformation describe-stacks --stack-name releaseguard \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}
uri=$(output RegistryUri)
aws ecr get-login-password | docker login --username AWS --password-stdin "${uri%%/*}"
tag="initial-$(date +%s)"
docker build --platform linux/amd64 --provenance=false -t "$uri:$tag" .
docker push "$uri:$tag"
aws lambda create-function --function-name releaseguard --package-type Image \
  --code "ImageUri=$uri:$tag" --role "$(output RuntimeArn)" --timeout 10 \
  --memory-size 256 --publish --query Version --output text
aws lambda wait published-version-active --function-name releaseguard --qualifier 1
python3 -c 'from release import check,invoke; check(lambda event: invoke("1",event))'
aws lambda create-alias --function-name releaseguard --name live --function-version 1
echo "AWS_ROLE_ARN=$(output RoleArn)"
echo "ECR_URI=$uri"
