# Orrery Console - Architecture

This document explains how the console is built: the provider pattern that separates the
console from the dispatch system, how data flows from the simulator to the browser, and,
step by step, how to add the real dispatch-system adapter (`ExternalProvider`, Milestone 3).
Design choices made along the way are recorded in [DECISIONS.md](DECISIONS.md) (D-xxx).

## 1. Components

```
 Browser (React app)
   |  HTTPS: same origin only (pages, /api/v1/..., WebSocket /api/v1/live/ws)
   v
 nginx (web container)  --- serves the built app; passes /api and /docs on
   |
   v
 FastAPI backend (api container, one process)
   |-- API routers (app/api/v1/)  -> auth, permissions, region scope, validation, export
   |-- console store (app/store/) -> admin users, sessions, favorites, audit log, uploads,
   |                                   app content, app versions, scheduled changes
   |-- scheduled-change runner (app/admin/runner.py) -> applies due changes
   |-- live event bus + WebSocket (app/live/)
   `-- DispatchProvider  (app/providers/base.py)  <- the only door to operational data
          |-- MockProvider     (app/providers/mock/)      database tables + simulator [M1, M2]
          `-- ExternalProvider (app/providers/external/)  a dispatch system's API     [M3]
```

| Part | Responsibility | Where |
| ---- | -------------- | ----- |
| Web client | Every screen; talks only to the backend's REST API and WebSocket | `frontend/src/` |
| Backend API | Login, permissions, region and operator scope, validation, Excel export, WebSocket fan-out | `backend/app/` |
| Provider interface | The contract for all operational data (fleet, network, calls, trips, schedules, KPIs, live) | `backend/app/providers/base.py` |
| MockProvider | Implements the contract on its own tables (SQLite, or PostgreSQL 15+, D-181) and the simulator | `backend/app/providers/mock/` |
| ExternalProvider | Future adapter to the dispatch system; today every method answers 501 | `backend/app/providers/external/` |
| Simulator | Pure-Python discrete-event simulation of calls and vehicles; runs on its own too | `backend/simulator/` |
| Console store | Data the console owns whatever the provider: users, sessions, permissions, favorites, audit, files, rider-app content and versions, scheduled changes | `backend/app/store/` |
| Scheduled-change runner | Every `CHANGE_CHECK_SECONDS` (15 s) applies the changes that are due, oldest first, through the provider (D-169, D-171) | `backend/app/admin/` |
| Seed | Fictional demo regions (JSON and GeoJSON), one folder each | `seed/daejeon-demo/`, `seed/lumen-valley-demo/` |

## 2. The provider pattern

The console never talks to a dispatch system directly. Everything operational goes through
one Python `Protocol`, `DispatchProvider` (`app/providers/base.py`):

- **One switch (R-1).** `ORRERY_PROVIDER=mock|external` is read only by
  `app/providers/factory.py`, which builds the provider once and wraps it so every call is
  logged with its duration. No other code checks which provider is active.
- **Canonical schemas (R-2).** Methods take and return the Pydantic models in
  `app/schemas/` (`Vehicle`, `Trip`, `Page[T]`, `LiveSnapshot`, ...). A provider maps its
  own data to these models; the API and the UI never see provider-native shapes.
- **Scope travels with every call.** Each method receives a `RegionScope` (the regions the
  user may see, and the operator for operator accounts, D-019, D-033). The provider must
  apply it: something outside the scope is reported exactly like something missing.
- **Lists use one query object.** `Query` carries paging, sorting, search, filters and a
  UTC period (D-018, D-071, D-084); providers never deal with time zones.
- **Errors have meaning.** `ProviderValidationError` (field codes, shown under form
  fields) becomes 422, `NotFoundError` 404, `NotSupportedError` and `NotImplementedError`
  501 (`app/providers/errors.py`, `app/core/errors.py`). Anything else is a 500 problem
  response carrying the request ID.
- **Capabilities.** `capabilities()` says what the provider can do (live stream, replay,
  writes to vehicles, operators, drivers, operating rules, stops, service areas, schedules,
  suspensions...). The UI hides actions a provider cannot do (P-4), so a read-only adapter
  still gives a working console.
- **Lifecycle.** `start()` and `close()` run when the app starts and stops (D-024);
  MockProvider starts its simulator there.
- **Contract tests.** `backend/tests/contract/` tests any provider only through the
  interface. Each provider registers a `ContractWorld` in `SETUPS`; MockProvider passes
  today, and ExternalProvider must pass the same tests unchanged (requirements 6.1 P-5).

Data the console owns itself (admin accounts, sessions, permissions, favorites, the audit
log, uploaded licence files, rider-app content and versions, scheduled changes) lives in
the console store and is the same whichever provider runs (requirements 4.1, D-022; the Q-3
default, D-145, D-156, D-169). Operational data, including inquiries and service
suspensions, goes through the provider (D-127, D-173). The console store has no foreign keys
into provider data.

## 3. Data flow

### A page loads a list (for example Vehicles)

1. The page keeps its filters in the URL (D-090) and asks TanStack Query for the data. The
   request goes through the client generated from the backend's OpenAPI document
   (`frontend/src/api/`, `openapi-fetch`, D-047), so request and response types always
   match the API (R-3).
2. nginx passes `/api/...` to the backend with the browser's own Host header (D-114).
3. Middleware gives the request an ID, logs one JSON line for it (D-015) and adds the
   security headers (D-038).
4. Dependencies check the session cookie, the CSRF header on writes (D-035), the
   permission (`fleet.view`) and build the `RegionScope` from `region_id` (D-033).
5. The router builds a `Query` and calls `provider.list_vehicles(scope, query)`.
6. MockProvider reads its tables and returns `Page[Vehicle]`; the router masks
   contact data the user may not see (NFR-PRIV-02) and returns JSON.
7. `.../export` endpoints run the same query without paging and write an .xlsx file with
   translated headers (`app/export/`, D-085).

A write (POST/PATCH) follows the same path; the router writes an audit entry in the same
transaction (D-039), and MockProvider tells the running simulation about changes to
vehicles, operating rules, stops and suspensions, which it reads again at its next tick
(D-087, D-120, D-166, D-174).

### A change applied later (Scheduled changes)

A schedule file or a GeoJSON file of service areas is checked when it is uploaded and stored
with exactly what was previewed (D-169, D-171). The runner applies each change once it is
due (also those that fell due while the console was stopped): a schedule becomes the
operator's new version through `create_schedule`, areas go through `upsert_service_area`,
and the change is marked applied or failed with an audit entry.

### Live data (the dashboard)

```
simulator Engine --(calls, trips, events, positions)--> SimulationRuntime (1 s tick)
   --> saved to the database (one transaction per region)
   --> RegionUpdate published on the in-process event bus (app/live/bus.py)
   --> WebSocket /api/v1/live/ws (app/live/socket.py): snapshot, positions, events,
       call updates, kpi_tick every 30 s, ping every 20 s, filtered to the user's scope
   --> browser live store (frontend/src/live/) --> map layers, panels, event log
```

- The simulator (`backend/simulator/`) never reads a clock: the runtime advances it to
  "now" every second (`SIM_SPEED` times faster, D-060, D-065). Results depend only on the
  seed, the world and the start time (FR-SIM-01).
- On the first start a region gets `SIM_BACKFILL_DAYS` of history in fast-forward
  (D-066). A restart begins a fresh simulation and closes calls left open (D-065).
- Dispatch (D-193): each call goes where it scores best, the vehicle time it adds plus its
  rider's wait (cheapest insertion, `simulator/dispatch.py`); every minute calls not yet
  driven to are placed again, and every 10 minutes vehicles idle for 5 minutes move towards
  expected demand (`Engine._replan`, `Engine._rebalance`).
- Booking (D-194): when an on-demand call first gets a vehicle, the rider is offered a
  ten-minute pickup window (`quote_window`) and declines it if it starts later than their
  patience; an accepted window narrows the call's limits, so dispatch and re-planning keep
  it. A reservation's window starts at its time, and it is booked only while that half hour
  has room (`Engine.reservation_open`, also checked for staff calls). The window is stored
  on the call (`pickup_window_from`, `pickup_window_until`, migration 0010).
- Demand (D-195): a region whose seed folder has a `demand.json` gets riders with personas
  (`simulator/personas.py`): each rider a persona, a home stop and usual destinations;
  each day's outings (to work, school, a clinic, a market... and most of them back home)
  drawn for that day's volume: `SIM_CALLS_PER_DAY` on weekdays, the same in every region,
  and on Saturdays and Sundays the region's ratio from the file (D-197). Without it, or
  with `SIM_ALL_DAY`, calls come at random by the hourly profile (`DemandModel`).
  Rebalancing reads where the coming hour's calls start.
- Roads (D-189 to D-191): a region whose seed folder has a `roads.json` (written from
  OpenStreetMap by `scripts/fetch_roads.py`, run on the owner's laptop) gets a road network
  in its World (`simulator/roads.py`). Stops attach to the nearest road a minibus may stop
  on (on a divided road to both sides), and fastest paths come from Dijkstra searches by
  travel time, with speeds per road class from the folder's `road_speeds.json` (defaults in
  code). Dispatch plans with those times, vehicles drive along the paths, and each trip
  stores its road path, so trip replay draws the streets. The dashboard's Routes layer asks
  `GET /live/routes` for the road path of each vehicle's planned route (capability
  `route_paths`) and trims it to the vehicle's position. Without a `roads.json`, or with
  `SIM_ROADS=false`, vehicles drive straight lines between stops. A `roads.json` that cannot
  be used stops the seed and the start. `python -m simulator.roads <folder>` checks a
  region's roads.
- The seeded schedule runs 06:00-22:00 in each region's own time (Daejeon Asia/Seoul,
  Lumen Valley America/Los_Angeles); `SIM_ALL_DAY=true` keeps every scheduled vehicle in
  service around the clock for demos at other hours (D-115).
- The event bus, the simulator and the WebSocket connections live in one process, which
  is why the API runs with one worker (D-113). A slow client is dropped and reconnects
  with a fresh snapshot (D-068).
- The browser reconnects with back-off and shows the "connection lost" banner after
  5 seconds (D-074). The client never polls the provider (R-4).

## 4. Frontend

- `src/app/navigation.ts` is the single table of pages (path, module, permission); the
  sidebar, routes, breadcrumbs and titles come from it (D-053).
- Shared list components (`src/components/list/`): FilterBar, DataTable, FormDrawer,
  ExportButton, StatusChip (D-091); `StatCard`, `MapView` and the map adapter
  (`src/map/`, tile source from `/meta/config`, D-075).
- Every visible text comes from `src/i18n/locales/{en,ko}/`; a script checks that both
  languages have the same keys (D-050). Server texts are never shown; error kinds and field
  codes are translated in the browser (D-048).
- Dates, numbers and units follow the selected region, never the browser (D-051).
- Rich text (notices, popups, FAQ) is edited with TipTap and shown with `RichTextView`,
  which turns only allowed elements into React elements (D-146, D-148, D-160). Content pages
  share ordered-content and article components (D-155) and bulk actions (D-159).
- Polygons are drawn with `src/map/PolygonEditor.tsx` on plain Leaflet markers (D-165).
- The theme (`src/theme/`) keeps every text at WCAG AA contrast (D-182); long labels wrap
  rather than being cut off.

## 5. Running it

| Mode | How | Notes |
| ---- | --- | ----- |
| Docker (demo, acceptance) | `docker compose up` from the repository root | Two images: `api` (Python, migrations and seed at start, one uvicorn worker, data in the `orrery-data` volume) and `web` (nginx with the built app), D-113, D-114 |
| Development | uvicorn from `backend/` and `npm run dev` from `frontend/` | Vite proxies `/api` to the backend like nginx does (D-045) |
| Docker with PostgreSQL | `docker compose -f docker-compose.yml -f docker-compose.postgres.yml up` | Adds a `db` service (PostgreSQL 16, volume `orrery-pgdata`, no published port) and points the api at it (D-181) |

### Adding a demo region (FR-SIM-10)

Copy a folder in `seed/` under a new name and change its files; no code changes. A folder
is a region when it has a `region.json`. Every folder needs `region.json` (code, country,
timezone, language, currency, unit, phone code, minor age, map centre, plate pattern, first
day of the week), `service_areas.geojson`, `stops.geojson`, `operators.json`,
`vehicles.json`, `drivers.json`, `operating_rules.json` and `passengers.json` (D-177);
`content.json`, `app_versions.json` and `images/` are optional, and so are the roads:
`roads.json` with its `ROADS-LICENSE.md` (both written by `scripts/fetch_roads.py <folder>`
from the repository root, which needs access to the Overpass API) and `road_speeds.json`
(km/h per road class), and so is `demand.json` (D-195): the weekday, Saturday and Sunday
volumes, the share of each persona, and which stops are homes, workplaces, schools,
clinics, markets, places to go out and transit hubs (without it, calls come at random by
the hourly profile). Names and values must be invented (NFR-CONF-01). The seed adds the region on the next start without touching existing
data, and the simulation backfills its history then. Add the region's counts to `EXPECTED`
in `backend/tests/test_seed.py`. The demo accounts other than `demo.admin` stay in the
Daejeon region.

The OpenAPI document is committed as `docs/openapi.json` at each milestone
(`python -m app.export_openapi` from `backend/`).

## 6. How to add a real dispatch system (ExternalProvider, Milestone 3)

The goal: set `ORRERY_PROVIDER=external` and the whole console works on the dispatch
system's data, without changing the API routers or the frontend.

1. **Agree the interface.** For every method in `app/providers/base.py`, find the dispatch
   system's endpoint that serves it, how it authenticates, how it pushes or exposes live
   data (WebSocket, webhook or polling), and which writes it allows (questions Q-4 and Q-10
   in [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md)).
2. **Add settings.** Add the adapter's settings (for example `EXTERNAL_API_BASE_URL`,
   `EXTERNAL_API_TOKEN`) to `Settings` in `app/core/config.py` as `SecretStr` where secret,
   with placeholders in `.env.example`. Real values go only into `.env` (NFR-SEC-06).
3. **Add an HTTP client.** In `app/providers/external/client.py`, wrap the dispatch
   system's API with `httpx.AsyncClient` (pin httpx in `requirements.txt`; today it is a
   dev-only package). Create the client in `start()`, close it in `close()`, set timeouts,
   and never log request or response bodies (NFR-PRIV-03).
4. **Map its data to the canonical schemas.** Put the conversions in
   `app/providers/external/mapping.py`, as MockProvider does in `mock/mapping.py`: the
   dispatch system's IDs become opaque strings, times become timezone-aware UTC, distances
   metres, statuses the enums in `app/schemas/enums.py`. Unknown values are a mapping
   error, not a guess.
5. **Implement the methods** in `app/providers/external/provider.py`, one area at a time
   (regions and fleet, network and its writes, trips and replay, calls and passengers,
   inquiries, schedules, suspensions, KPIs and charts, live, publishing app content):
   - apply `RegionScope` to every call and raise `NotFoundError` for anything outside it;
   - turn the dispatch system's validation answers into `ProviderValidationError` with the
     field codes the UI already translates (`plate_pattern`, `plate_taken`, ... see
     `errors:field`);
   - raise `NotSupportedError` for what the dispatch system does not offer, and report it
     in `capabilities()` so the UI hides those actions;
   - `health()` pings the dispatch system and reports its latency;
   - `get_kpis()` may return the dispatch system's own KPI values; null where it has none;
   - `get_live_snapshot()` and `stream_events()`: start with a snapshot, then yield
     `positions`, `event` and `call_update` messages as the dispatch system reports them
     (subscribe to its push channel, or poll it and send only what changed). The WebSocket
     endpoint adds `kpi_tick` and `ping` itself.
6. **Register a contract setup.** In `backend/tests/contract/conftest.py`, add an
   `_external_world()` that builds a `ContractWorld` against the dispatch system's test
   environment (a region, an operator with vehicles, a vehicle of another operator, a
   period with calls and trips, valid new records) and add it to `SETUPS`. Run
   `pytest tests/contract` until ExternalProvider passes every test unchanged. Mark the
   setup so it runs only when the credentials are present, so CI without them still passes.
7. **Accounts and regions.** Demo accounts are seeded for the mock region (D-036). With a
   real dispatch system, create real accounts for its region IDs (the Accounts page,
   Phase 9) and do not run the demo seed against production.
8. **Switch.** Set `ORRERY_PROVIDER=external` in `.env` and restart. The `SIM_*` settings
   are then ignored; console-store data (users, favorites, audit log, files) is unchanged.
9. **Check.** `/api/v1/health` shows the provider as `ok`; run the walk-through in
   `docs/ACCEPTANCE-M2.md` and the end-to-end tests against the dispatch system's test
   environment.

## 7. Tests

| Level | Where | Run |
| ----- | ----- | --- |
| Backend unit, API, permissions, simulator | `backend/tests/` | `pytest` from `backend/` |
| Provider contract | `backend/tests/contract/` | part of `pytest` |
| nginx headers equal the API's | `backend/tests/test_nginx_headers.py` | part of `pytest` |
| Frontend unit and whole-app tests | `frontend/src/**/*.test.ts(x)` | `npm test` from `frontend/` |
| i18n key parity | `frontend/scripts/check-i18n-keys.mjs` | `npm run i18n:check` |
| End-to-end (Playwright, requirements 13.1) | `frontend/e2e/*.spec.ts` | `npm run e2e` from `frontend/` (first time: `npx playwright install chromium`) |
| Page speed, contrast, keyboard, 200 vehicles, a very busy event log, 40 % longer texts, bundle size | `frontend/e2e/checks/*.check.ts`, `frontend/scripts/check-bundle-size.mjs` | `npm run e2e:checks` from `frontend/` (D-182, D-196) |
| List speed with 50,000 rows (NFR-PERF-01) | `backend/app/perf_lists.py` | `python -m app.perf_lists` from `backend/` (D-182) |
| Stress: 2,000 calls a day, 30 vehicles, live at 60x (13.6) | `backend/app/stress.py` | `python -m app.stress` from `backend/` (D-196) |
| Plausible service figures for a demo week | `backend/tests/test_simulator_validation.py` | part of `pytest` (D-196) |
| Quality gates | `.pre-commit-config.yaml` | `pre-commit run --all-files` |
| Dependency audit | pinned files | `pip-audit` (backend), `npm audit` (frontend), see README |

Each test database is a fresh SQLite file created by the real migrations (D-027). With
`TEST_DATABASE_URL` set to a PostgreSQL server (e.g.
`postgresql+asyncpg://orrery:orrery@127.0.0.1:5432/postgres`), each test gets a new database
on that server instead, dropped afterwards, so the whole suite checks that every query
also runs on PostgreSQL (NFR-PORT-01, D-181).

The end-to-end tests build the app and start their own backend on port 8100 with a fresh
database in `frontend/e2e/.data/`, the demo seed and the simulation running all day at 10x
(`frontend/e2e/backend.mjs`), and serve the build with `vite preview` on port 4174, so a
running `npm run dev` or Docker stack is not touched. They cover login per role, moving
vehicles, vehicle create and edit, and trip filter and export (D-180).
