#!/usr/bin/env bash
# Keep the demo warm for a review session, then let it scale to zero again.
#
#   infra/review_window.sh open     # one replica stays up: no cold start for reviewers
#   infra/review_window.sh close    # back to zero replicas when idle
#   infra/review_window.sh status   # the current minimum
#
# Only the app's scale changes (a new revision, the same images), so it takes a minute,
# not a redeploy. A warm replica is billed at the idle rate while no request runs; close
# the window when the session ends. A later infra/deploy.sh resets the minimum to
# MAGUTA_MIN_REPLICAS (0 by default).
set -euo pipefail
export MSYS_NO_PATHCONV=1
rg="${MAGUTA_RG:-rg-maguta-dev}"
app="${MAGUTA_APP:-ca-maguta}"
case "${1:-status}" in
  open) min=1 ;;
  close) min=0 ;;
  status)
    az containerapp show -g "$rg" -n "$app" --query properties.template.scale.minReplicas -o tsv
    exit 0 ;;
  *) echo "usage: $0 open|close|status" >&2; exit 2 ;;
esac
az containerapp update -g "$rg" -n "$app" --min-replicas "$min" -o none
echo "$app: minimum replicas $min"
