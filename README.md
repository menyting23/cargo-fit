# cargo-fit

Load planner for delivery trucks. Pick a truck and a customer's packages, and cargo-fit computes a
3D loading plan and shows it in an interactive view.

- **backend/**: Strapi 5 CMS (Node 22, PostgreSQL 17) that stores trucks, items and customers.
- **dashboard/**: Dash 4 web app (Python 3.14) with the packing engine (`cargo_fit/packing.py`)
  and the 3D view.

All data shipped in this repository is **fictional demo data** (`backend/data/mock-data.json`).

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

- loads the demo data if `SEED_MOCK_DATA=true`. This is safe to repeat: rows are upserted by `ref`.
- creates or updates a **read-only** API token whose secret is `DASHBOARD_API_TOKEN`, which the
  dashboard then uses.

To use your own data, set `SEED_MOCK_DATA=false` and add trucks, items and customers in the admin
panel.

## Data model

All dimensions are in metres.

| Type | Fields |
|---|---|
| Truck | `ref` (unique), `name`, `length`, `width`, `height` (inner cargo box) |
| Item | `ref` (unique), `name`, `length`, `width`, `height`, `orientation` |
| Customer | `ref` (unique), `name`, `items` (one-to-many) |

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
