#!/usr/bin/env bash
# Run cargo-fit with real data, separate from the demo stack.
#   ./private-stack.sh up -d --build     start (first start imports private/data/seed.json)
#   ./private-stack.sh logs -f backend   follow the import
#   ./private-stack.sh down              stop (data is kept in the cargo-fit-private_db-data volume)
# Ports default to 1338 (Strapi) and 8051 (dashboard) so the demo can run at the same time.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f private/data/seed.json ]]; then
  echo "private/data/seed.json not found. Generate it first, e.g.:" >&2
  echo "  python tools/xlsx_to_seed.py --trucks <trucks.xlsx> --packages <packages.xlsx>" >&2
  exit 1
fi

export BACKEND_PORT="${PRIVATE_BACKEND_PORT:-1338}"
export DASHBOARD_PORT="${PRIVATE_DASHBOARD_PORT:-8051}"
exec docker compose -p cargo-fit-private -f docker-compose.yml -f docker-compose.private.yml "$@"
