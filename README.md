# cargo-fit

Load planner for delivery trucks. Pick a truck and a customer's packages, and cargo-fit computes a
3D loading plan and shows it in an interactive view.

- **backend/**: Strapi 5 CMS (Node 22, PostgreSQL 17) that stores trucks, items and customers.
- **dashboard/**: Dash 4 web app (Python 3.14) with the packing engine (`cargo_fit/packing.py`)
  and the 3D view.

All data shipped in this repository is **fictional demo data** (`backend/data/mock-data.json`).

## Live demo

**https://cargo-fit-demo.onrender.com/**

The public demo runs only the dashboard, in standalone mode: it reads the demo JSON directly, with no
Strapi and no database (`Dockerfile.demo`, deployed to Render via `render.yaml`). It's on Render's
free plan, so the first visit after a while may take about a minute to wake up.

```bash
docker build -f Dockerfile.demo -t cargo-fit-demo . && docker run -p 8050:8050 cargo-fit-demo
```

Standalone mode is enabled with `DATA_FILE=<seed.json>`; without it the dashboard talks to Strapi.

## Quick start (Docker)

```bash
cp .env.example .env        # then replace every change-me (openssl rand -base64 32)
docker compose up -d --build
```

| URL | What |
|---|---|
| http://localhost:8050 | Dashboard |
| http://localhost:1337/admin | Strapi admin (create the first admin user on first visit) |

When the backend starts it:

- loads seed data if `SEED_DATA=true`. By default this is the fictional demo data; `SEED_DATA_FILE`
  points to another file. Rows are upserted by `ref`, and the import is skipped when the file
  hasn't changed.
- creates or updates a **read-only** API token whose secret is `DASHBOARD_API_TOKEN`, which the
  dashboard then uses.

## Running with real data (local only)

Real data lives in `private/`, which git ignores. It runs as a separate stack with its own
containers and database, so it never mixes with the demo.

```bash
# 1. Convert the spreadsheets into private/data/seed.json
python3 -m venv tools/.venv && tools/.venv/bin/pip install -r tools/requirements.txt
tools/.venv/bin/python tools/xlsx_to_seed.py --trucks private/source-data/<trucks>.xlsx \
                                             --packages private/source-data/<packages>.xlsx

# 2. Start the private stack (dashboard http://localhost:8051, Strapi http://localhost:1338/admin)
./private-stack.sh up -d --build
./private-stack.sh down          # stop; data stays in the cargo-fit-private_db-data volume
```

The converter only reads plate, size, type and dimensions from the truck sheet, and codes, names and
dimensions from the package sheet. Rows with missing or implausible dimensions are skipped, and it
prints a report of what was skipped. To update the data, re-run step 1 and restart the backend
(`./private-stack.sh restart backend`).

## Data model

All dimensions are in metres.

| Type | Fields |
|---|---|
| Truck | `ref` (unique), `name`, `length`, `width`, `height` (inner cargo box) |
| Item | `ref` (unique), `name`, `length`, `width`, `height`, `orientation` |
| Customer | `ref` (unique), `name`, `items` (many-to-many) |

`orientation` is a JSON list of allowed rotations. Leave it empty to allow all six. Use `[0, 4]` to
keep an item upright (it can still turn on the floor).

| id | x (length) | y (width) | z (height) |
|---|---|---|---|
| 0 | L | W | H |
| 1 | H | L | W |
| 2 | H | W | L |
| 3 | W | H | L |
| 4 | W | L | H |
| 5 | L | H | W |

## Packing algorithm

This is a greedy extreme-point heuristic:

1. Biggest items go first.
2. Each item goes to the first valid pivot, in wall-building order (towards the cab, then lowest,
   then across the width).
3. A placement is valid only if it:
   - stays inside the usable space,
   - doesn't overlap another item,
   - is supported from below: by default 100 % of its base must rest on other items. You can lower
     this in Settings.
4. Three rotation strategies are tried, and the best result is kept: most volume loaded, then the
   shortest load length.

Settings in the dashboard:

- **Safety margins**: the share of the cargo box that is usable. Defaults are 90 % length, 90 % width
  and 80 % height.
- **Minimum support**: how much of a stacked item's base must be supported.

The summary reports the fill ratio against both the usable space and the full cargo box.

## Local development

```bash
# backend (needs a Postgres; easiest: docker compose up -d db with a published port)
cd backend && npm install && npm run develop

# dashboard
cd dashboard
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
STRAPI_URL=http://localhost:1337 STRAPI_TOKEN=<DASHBOARD_API_TOKEN> .venv/bin/python app.py
.venv/bin/pytest            # packing engine tests
```

## Upgrading Strapi

```bash
cd backend && npm run upgrade:dry && npm run upgrade
```
