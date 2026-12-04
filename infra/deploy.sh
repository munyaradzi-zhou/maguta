#!/usr/bin/env bash
# Deploy the Maguta demo to Azure Container Apps.
#
#   infra/export_data.sh                  # once per data refresh: graph dump + index snapshot
#   infra/deploy.sh                       # base resources, three images, the app
#
# Settings come from the environment (defaults in brackets):
#   MAGUTA_RG [rg-maguta-dev]  MAGUTA_OPENAI_ACCOUNT [aoai-maguta-dev]
#   MAGUTA_AZURE_OPENAI_ENDPOINT, MAGUTA_AZURE_OPENAI_CHAT_DEPLOYMENT [chat-mini],
#   MAGUTA_AZURE_OPENAI_EMBEDDING_DEPLOYMENT [embed-large]  (read from .env when present)
#   LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL or LANGFUSE_HOST (optional)
#   MAGUTA_IMAGE_TAG [git short sha]
#   MAGUTA_ENVIRONMENT_ID: an existing Container Apps environment to share (its resource id),
#     with MAGUTA_LOCATION set to its region; empty creates a new one
#   MAGUTA_MIN_REPLICAS [0]: 1 keeps one replica warm (review sessions; see review_window.sh)
#   MAGUTA_BUILD [local]: "local" builds with Docker here and pushes (az acr login, Entra
#     token); "acr" builds in Azure with ACR Tasks, which some subscriptions do not allow
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep resource ids like /subscriptions/... as they are
if [ -f .env ]; then set -a; . ./.env; set +a; fi

rg="${MAGUTA_RG:-rg-maguta-dev}"
account="${MAGUTA_OPENAI_ACCOUNT:-aoai-maguta-dev}"
tag="${MAGUTA_IMAGE_TAG:-$(git rev-parse --short HEAD)}"
build="${MAGUTA_BUILD:-local}"
for f in infra/neo4j/neo4j.dump infra/qdrant/fewsnet_reports.snapshot; do
  [ -s "$f" ] || { echo "missing $f: run infra/export_data.sh" >&2; exit 1; }
done
params=(
  location="${MAGUTA_LOCATION:-$(az group show -n "$rg" --query location -o tsv)}"
  openAiAccountName="$account"
  openAiEndpoint="${MAGUTA_AZURE_OPENAI_ENDPOINT:?set MAGUTA_AZURE_OPENAI_ENDPOINT}"
  chatDeployment="${MAGUTA_AZURE_OPENAI_CHAT_DEPLOYMENT:-chat-mini}"
  embeddingDeployment="${MAGUTA_AZURE_OPENAI_EMBEDDING_DEPLOYMENT:-embed-large}"
  imageTag="$tag"
  existingEnvironmentId="${MAGUTA_ENVIRONMENT_ID:-}"
  langfusePublicKey="${LANGFUSE_PUBLIC_KEY:-}"
  langfuseSecretKey="${LANGFUSE_SECRET_KEY:-}"
  langfuseHost="${LANGFUSE_BASE_URL:-${LANGFUSE_HOST:-https://cloud.langfuse.com}}"
  minReplicas="${MAGUTA_MIN_REPLICAS:-0}"
)

echo "1/3 base resources in $rg"
registry="$(az deployment group create -g "$rg" -n maguta-base -f infra/main.bicep \
  -p "${params[@]}" deployApp=false --query properties.outputs.registryName.value -o tsv)"

echo "2/3 images $tag in $registry ($build build)"
server="$registry.azurecr.io"
build_image() {  # name, context
  if [ "$build" = acr ]; then
    az acr build -r "$registry" -t "$1:$tag" "$2" --no-logs -o none
  else
    docker build -q -t "$server/$1:$tag" "$2" > /dev/null
    docker push -q "$server/$1:$tag" > /dev/null
  fi
}
[ "$build" = acr ] || az acr login -n "$registry" > /dev/null
build_image maguta-api .
build_image maguta-neo4j infra/neo4j
build_image maguta-qdrant infra/qdrant

echo "3/3 container app"
url="$(az deployment group create -g "$rg" -n maguta-app -f infra/main.bicep \
  -p "${params[@]}" deployApp=true --query properties.outputs.url.value -o tsv)"
echo "deployed: $url"
