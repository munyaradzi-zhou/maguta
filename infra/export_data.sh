#!/usr/bin/env bash
# Export the local knowledge graph and report index into the data image build contexts:
#   infra/neo4j/neo4j.dump and infra/qdrant/fewsnet_reports.snapshot (both gitignored).
# Neo4j Community dumps only a stopped database, so the local neo4j service stops briefly.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are

volume="$(docker compose config --format json | python -c 'import json,sys; print(json.load(sys.stdin)["name"])')_neo4j-data"
docker compose stop neo4j
docker run --rm -v "$volume":/data -v "$PWD/infra/neo4j":/dumps neo4j:5.26.34-community \
  neo4j-admin database dump neo4j --to-path=/dumps --overwrite-destination=true
docker compose start neo4j

qdrant="${MAGUTA_QDRANT_URL:-http://localhost:6333}"
name="$(curl -fsS -X POST "$qdrant/collections/fewsnet_reports/snapshots" \
  | python -c 'import json,sys; print(json.load(sys.stdin)["result"]["name"])')"
curl -fsS -o infra/qdrant/fewsnet_reports.snapshot \
  "$qdrant/collections/fewsnet_reports/snapshots/$name"
curl -fsS -X DELETE "$qdrant/collections/fewsnet_reports/snapshots/$name" > /dev/null

ls -l infra/neo4j/neo4j.dump infra/qdrant/fewsnet_reports.snapshot
