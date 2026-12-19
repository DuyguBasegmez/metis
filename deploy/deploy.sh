#!/usr/bin/env bash
# Deploy the current working tree to the VM: copy files, rebuild, restart, smoke-test.
# Needs SSH key access (see C-NOTLAR.md). Usage: ./deploy/deploy.sh [service...]
set -euo pipefail
HOST="${DEPLOY_HOST:-root@group7.gdgoncampusyu.com}"
URL="${DEPLOY_URL:-https://group7.gdgoncampusyu.com}"
cd "$(dirname "$0")/.."

rsync -az --delete \
  --exclude .git --exclude .env --exclude node_modules --exclude .venv --exclude __pycache__ \
  --exclude backend/data --exclude dist --exclude .claude \
  ./ "$HOST:/opt/metis/"
ssh -o BatchMode=yes "$HOST" "cd /opt/metis && docker compose up -d --build $* && docker image prune -f >/dev/null"

for i in $(seq 1 20); do
  if curl -fs -m 5 "$URL/api/health" >/dev/null; then echo "deployed: $URL is healthy"; exit 0; fi
  sleep 2
done
echo "health check failed: ssh $HOST 'cd /opt/metis && docker compose logs --tail 50'" >&2
exit 1
