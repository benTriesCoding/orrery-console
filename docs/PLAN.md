# Orrery Console - Implementation Plan

The requirements document (v0.1, 2026-10-08; not in this repository) defines *what* to build.
This file tracks *how and in what order*.
Tick each box (`[x]`) when its substep's expected result has been seen.

## Working agreement

- Every substep provides: complete file contents, the commands to run, and the expected result.
  Exception: new rows for `docs/DECISIONS.md` are given on their own, to paste at the end of its
  table (D-112).
- A substep is done only when its expected result is seen. Errors are fixed before moving on.
- One chat per phase. One branch per item (`feat/<name>`, or `docs/<name>` for documentation only),
  merged into `main` by pull request when the item's checks pass. `main` always runs.
- Commit messages follow Conventional Commits: `feat:`, `fix:`, `chore:`, `docs:`, `test:`,
  `refactor:`.
- Anything the requirements document does not cover is recorded in `docs/DECISIONS.md`.
- Effort is planned in sessions (one full Claude usage session each, about seven a week), not in
  days. Estimates are in brackets, e.g. [2] (D-112).

## Timeline

Built from 2026-10-08 to 2026-10-27 (re-planned on 2026-10-18, D-112). The tags are those
of the private development history; this repository starts at `v0.3.0`.

| Dates (2026)   | Work                                                         | Tag           |
| -------------- | ------------------------------------------------------------ | ------------- |
| 10-08 to 10-18 | Milestone 1: Phases 0-7                                      | `v0.1.0-m1`   |
| 10-18 to 10-25 | Milestone 2: Phases 8-12, every page built on simulated data | `v0.2.0-m2`   |
| 10-25 to 10-27 | Phase 13: realistic simulation (D-188)                       | `v0.3.0-m2.5` |
| Not started    | Milestone 3: Phase 14, a real dispatch system                |               |

Nothing is cut without asking (in Milestone 1 only 4.11 `/debug/sim` was cut, D-072). The
open points of the requirements document (its section 15) keep their stated defaults until
they are decided; they are listed in `docs/OPEN-QUESTIONS.md`.

---

## Phase 0 - Laptop and repository setup (branch: `main`)

- [x] 0.1 Install Docker Desktop (WSL 2 engine)
- [x] 0.2 Verify Docker (`docker run --rm hello-world`)
- [x] 0.3 Install VS Code extensions
- [x] 0.4 Confirm Python 3.12 is available (`py -3.12`)
- [x] 0.5 Clone the repository into `orrery-console`
- [x] 0.6 Open the folder in VS Code
- [x] 0.7 Add root files (.gitignore, .gitattributes, .editorconfig, .env.example, README,
      VS Code settings, docs/PLAN.md, docs/DECISIONS.md)
- [x] 0.8 Create the local `.env`
- [x] 0.9 First commit and push to `main`
- [x] 0.10 Verify on GitHub

**Checkpoint:** scaffold is on GitHub; Docker runs `hello-world`.

## Phase 1 - Backend foundation (branch: `feat/backend-foundation`)

Requirements: section 4, 5, 6; NFR-MNT-01, NFR-MNT-05, NFR-OBS-01, NFR-OBS-02

- [x] 1.1 Create `backend/` with a Python 3.12 virtual environment
- [x] 1.2 Pinned dependencies (`requirements.txt`, `requirements-dev.txt`) and `pyproject.toml`
      (ruff, mypy, pytest settings)
- [x] 1.3 Settings module (`core/config.py`) reading `.env`
- [x] 1.4 App entry point and `/api/v1/health`; run with uvicorn; open `/docs`
- [x] 1.5 Error format (RFC 9457 problem+json); structured JSON logs with request IDs
- [x] 1.6 Canonical schemas: enums, common types, every entity in section 5.2, `Query`, `Page[T]`
- [x] 1.7 Database layer: async engine and sessions; mock-provider tables; console-store tables
      (users, sessions, favorites, audit log)
- [x] 1.8 Alembic setup and first migration
- [x] 1.9 Provider interface (`providers/base.py`), provider errors, capabilities,
      `ExternalProvider` stub, provider factory (`ORRERY_PROVIDER`)
- [x] 1.10 Demo seed files in `seed/daejeon-demo/` (region, service areas GeoJSON, 40 stops,
      operator, 7 vehicles, 7 drivers)
- [x] 1.11 Seed loader: idempotent; generates 300 passengers and weekly schedules
      (Faker, fixed seed)
- [x] 1.12 Quality gates: pre-commit with ruff, mypy (strict on `schemas/` and `providers/`),
      deny-list check
- [x] 1.13 First tests: health, seed counts, unit conversion, contact masking
- [x] 1.14 Commit, push, pull request, merge

**Checkpoint:** `http://localhost:8000/docs` shows the API; health reports database and
provider OK; the demo region is seeded.

## Phase 2 - Login and permissions (branch: `feat/auth`)

Requirements: FR-AUTH-01..06, NFR-SEC-01..08

- [x] 2.1 Password hashing (Argon2id) and server-side sessions (8-hour idle expiry)
- [x] 2.2 Permission matrix (section 8.1) including `pii.reveal`; region and operator scope
- [x] 2.3 Request dependencies: current user, permission check, `RegionScope` from `region_id`
- [x] 2.4 `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`; lockout after 5 failures
      in 15 minutes; one generic error message
- [x] 2.5 CSRF protection on state-changing requests (`X-CSRF-Token`)
- [x] 2.6 Demo accounts (one per role) seeded from `.env`
- [x] 2.7 `GET /meta/config`, `GET /regions`, user preferences (default region, locale)
- [x] 2.8 Security headers (CSP, nosniff, frame-ancestors, referrer policy)
- [x] 2.9 Audit log helper
- [x] 2.10 Permission tests parametrized over the 4 roles
- [x] 2.11 Commit, push, pull request, merge

**Checkpoint:** every demo user can log in through `/docs`; the operator account cannot
read another operator's data.

## Phase 3 - Frontend foundation (branch: `feat/frontend-shell`)

Requirements: FR-SHELL-01..08, NFR-I18N-01..05, NFR-BRAND-01

- [x] 3.1 Create `frontend/` (Vite, React 18, TypeScript strict) and install dependencies
- [x] 3.2 Tooling: ESLint, Prettier, Vitest; dev-server proxy `/api` to the backend
      (including WebSocket)
- [x] 3.3 API client generated from OpenAPI (`openapi-typescript`, `openapi-fetch`);
      TanStack Query setup
- [x] 3.4 i18n: react-i18next with ICU messages; `en` and `ko` namespaces; key-parity script
- [x] 3.5 Formatting helpers: region timezone, units, numbers, phone numbers
- [x] 3.6 Theme and branding from `/meta/config` (Ant Design tokens)
- [x] 3.7 Auth: session context, login page, logout, CSRF header on writes
- [x] 3.8 Layout: dark sidebar (all Appendix A modules, groups, collapse), header (brand,
      region switcher, language switcher, user menu), page title and breadcrumbs
- [x] 3.9 Routing: permission guards, 403 and 404 pages, placeholder pages for M2 modules
- [x] 3.10 Shared states: loading, empty, error with retry
- [x] 3.11 First frontend tests
- [x] 3.12 Commit, push, pull request, merge

**Checkpoint:** each demo user logs in and sees the sidebar their role allows; switching
EN/KO changes every visible string.

## Phase 4 - Simulator and live dashboard (branch: `feat/live-dashboard`)

Requirements: FR-SIM-01..09, section 6.3, section 7.3, FR-DASH-01..09

Backend and simulator:

- [x] 4.1 `simulator/` package: clock (`SIM_SPEED`), seeded random numbers, geometry helpers
- [x] 4.2 Demand: Poisson arrivals with morning and evening peaks (about 150 calls/day),
      party sizes, 10% reservations
- [x] 4.3 Vehicle status driven by the schedule (in service, on break, offline)
- [x] 4.4 Greedy insertion assignment within the operating rules
- [x] 4.5 Movement between stops (20-35 km/h); arrive, board, alight, depart events;
      rider cancellations, system cancellations, no-shows
- [x] 4.6 Standalone runner and determinism test
- [x] 4.7 MockProvider: persists calls, trips and events; live snapshot; list methods
- [x] 4.8 30-day history backfill on first start
- [x] 4.9 KPI calculations (section 6.3) and `GET /stats/kpis`
- [x] 4.10 Event bus and WebSocket `/live/ws` (snapshot, positions at most 1/s, event,
      call_update, kpi_tick every 30 s, ping every 20 s); `GET /live/snapshot`
- [x] 4.11 `GET /stops` and `GET /service-areas` with shared list parameters
      (`app/api/listing.py`); the Should item `/debug/sim` was cut (D-072)
- [x] 4.12 Provider contract tests (`tests/contract/`)

Frontend:

- [x] 4.13 Live store and WebSocket client (backoff 1-30 s; "connection lost" banner after 5 s;
      reconnects for the new region when the region is switched)
- [x] 4.14 Map adapter (Leaflet, tile source from config) and `MapView` component; the live
      dashboard replaces the Home placeholder (`src/app/PageRoute.tsx`)
- [x] 4.15 Layers: service areas, stops by call type, vehicles (label, colour by status,
      rotation, smooth movement), waiting riders, destinations, planned routes; legend
- [x] 4.16 Toolbar: stop search and layer toggles
- [x] 4.17 Vehicle popover
- [x] 4.18 Key stats panel (Today / Week / Month)
- [x] 4.19 Real-time panel with Track button
- [x] 4.20 Event log (latest 200, localized) with click-to-highlight
- [x] 4.21 Commit, push, pull request, merge

**Checkpoint:** at least 6 vehicles move; events stream into the log; Today's stats update;
stopping the backend shows the reconnect banner and the dashboard recovers on restart.

## Phase 5 - List pages: Vehicles and Trip history (branch: `feat/list-pages`)

Requirements: FR-LIST-01..07, FR-FLEET-01..06, FR-OPS-10..14

- [x] 5.1 Backend list conventions: extend `app/api/listing.py` (paging, sort whitelist,
      `q` / `q_field`, from 4.11) with typed filters and region-local date ranges (D-084)
- [x] 5.2 Excel export helper (localized headers, masking, 50,000-row cap, file naming; D-085)
- [x] 5.3 Vehicles API: list, get, create, update, status, export; validation (plate unique
      and per-region pattern, capacity, model year, efficiency); audit entries
      (5.3a provider and live simulation, D-087; 5.3b endpoints, D-086)
- [x] 5.4 Trips API: list and export (D-088)
- [x] 5.5 Shared components: `FilterBar` (date presets), `DataTable`, `ListPage`,
      `FormDrawer` (unsaved-changes warning), `StatusChip`, URL-state hook
      (5.5a API hooks, download and texts; 5.5b components; D-090, D-091)
- [x] 5.6 Vehicles page (including the last 20 trips in the drawer - Could; D-092)
- [x] 5.7 Trip history (list) page (opens filtered by `?vehicle_id=` from the dashboard's
      vehicle popover, D-079; D-093)
- [x] 5.8 API, permission and component tests (plus a real-browser check of the checkpoint)
- [x] 5.9 Commit, push, pull request, merge

**Checkpoint:** a vehicle can be created, edited and deactivated (it disappears from the
live map); trips can be filtered, searched, paged and exported.

## Phase 6 - Should items, as time allows (branch per item)

- [x] 6.1 Operators page with license upload (FR-FLEET-07..09, NFR-SEC-05)
      (6.1a API, provider and uploads, D-098, D-099; 6.1b page, D-100)
- [x] 6.2 Drivers page (FR-FLEET-10..12)
      (6.2a API and provider, D-101; 6.2b page, D-102)
- [x] 6.3 Statistics KPI cards with definitions on hover (FR-STAT-01..03)
      (6.3a KPI export, D-097; 6.3b page and StatCard, D-096)
- [x] 6.4 Trip history map replay (FR-OPS-05..08)
      (6.4a replay API, D-103; 6.4b page, D-104)
- [x] 6.5 Sidebar favorites (FR-SHELL-02)
      (6.5a favorites API, D-105; 6.5b star and sidebar, D-106)
- [x] 6.6 Could: Stops list and map (FR-MAP-05..09); Schedule Gantt (FR-OPS-01..03)
      (6.6a stops API, D-108; 6.6b Stops page, D-109; 6.6c schedules API, D-110;
      6.6d Schedule page, D-111; FR-MAP-07 and FR-OPS-04 stay Milestone 2)

## Phase 7 - Packaging and M1 sign-off (branch: `feat/packaging`) [3]

Requirements: NFR-MNT-02..04, NFR-SEC-09, section 13. Must work both from the owner's laptop and for
someone else running it from a release zip.

- [x] 7.1 Backend Dockerfile (runs migrations and seed on start) (D-113)
- [x] 7.2 Frontend Dockerfile and nginx config (serves the app; proxies `/api` and the
      WebSocket; sends the same security headers as `app_policy()`, D-038) (D-114)
- [x] 7.3 `docker-compose.yml` with a data volume and health checks (D-113)
- [x] 7.4 Fresh-clone test: `Copy-Item .env.example .env; docker compose up`
      (plus `SIM_ALL_DAY` for demos outside 06:00-22:00 Asia/Seoul, D-115)
- [x] 7.5 All checks green: pytest, npm test, lint, type checks, i18n parity, deny-list;
      `pip-audit` and `npm audit` (D-116)
- [x] 7.6 Export `docs/openapi.json` (`python -m app.export_openapi`, D-116)
- [x] 7.7 `docs/ARCHITECTURE.md` (provider pattern, data flow, how to add ExternalProvider)
- [x] 7.8 README for someone new to the project: prerequisites (Docker only), setup, demo
      accounts, database reset, simulated service hours, a 5-minute demo script,
      troubleshooting (D-117)
- [x] 7.9 Review `docs/DECISIONS.md` (the requirements document is not committed, D-112)
- [x] 7.10 Run the section 13.2 acceptance checklist
- [x] 7.11 Merge and tag `v0.1.0-m1`
- [x] 7.12 Release zip from the tag (`git archive`), tested in an empty folder without git
      (D-117)

**Checkpoint:** the section 13.2 checklist passes on a fresh clone and from the release zip.
(Playwright end-to-end tests moved to 12.2.)

## Phase 8 - Operations and Customer center (branch per item) [10]

Requirements: FR-OPS-15, FR-PAX-01..03, FR-CS-01..04, FR-OPS-09

- [x] 8.1 Operating rules (`/operations/rules`): view and edit per operator with range
      validation, last-modified info and audit; changes reach the running simulation for new
      calls (FR-OPS-15; Q-5 default) [2]
      (8.1a API, provider and simulation, D-119, D-120; 8.1b page, D-121)
- [x] 8.2 Passengers (`/passengers`): filters, masked email and phone, reveal with `pii.reveal`
      written to the audit log, detail with call history (FR-PAX-01..03) [2]
      (8.2a API and provider, D-122; 8.2b page, D-123)
- [x] 8.3 Calls (`/support/calls`): list with status tabs In progress / Reserved / Completed;
      register a call for a phone-in rider (find or create the passenger, stops from a list or
      the map, party size, on-demand or reservation, estimated wait shown before confirming);
      cancel with a required reason; the same API serves an external script (FR-CS-01..03) [3]
      (8.3a API, provider and simulation, D-124, D-125; 8.3b page, D-126)
- [x] 8.4 Inquiries (`/support/inquiries`): synthetic inquiries from the simulator (templates,
      D-127); detail with an answer editor that records who answered and when; inquiries
      added to the passenger detail (FR-CS-04, FR-PAX-03) [2]
      (8.4a API, provider and simulation, D-127; 8.4b page, D-128)
- [x] 8.5 Could: playback on Trip history (map), play/pause, 1x-16x (FR-OPS-09) [1]
      (brought forward at the owner's request; D-129)

**Checkpoint:** a call registered by the counselor account is dispatched and shown live on
the dashboard; operating-rule changes apply to new calls.

## Phase 9 - Accounts and Statistics (branch per item) [7]

Requirements: FR-USER-01..03, FR-STAT-04..05

- [x] 9.1 Admin accounts (`/accounts`): list, create, edit, deactivate, reset password
      (forces a change at next login), change own password (FR-USER-01/02) [3]
- [x] 9.2 Permission editor: module x action grid overriding role defaults per user
      (FR-USER-03) [2]
- [x] 9.3 Statistics charts: calls by outcome, pooling ratio, calls by hour of day, daily
      trend; filter by operator (FR-STAT-04/05) [2]

**Checkpoint:** a new account must change its password at first login and sees only what
its role allows.

## Phase 10 - App content (branch per item) [9]

Requirements: FR-APP-01..05, FR-LIST-08..09

- [x] 10.1 Content model (console store) and Notices (`/app/notices`) with a rich-text body
      [2] (10.1a model, API and seed, D-145, D-146, D-147; 10.1b page and editor, D-148, D-149)
- [x] 10.2 Home content (`/app/home`): Top banners and Spot bubbles tabs, reorder, publish
      window, Publish (FR-APP-01, FR-LIST-09) [2]
      (images D-150; API, order and seed D-151; Publish through the provider D-152; page D-153)
- [x] 10.3 Popups (`/app/popups`) and FAQ (`/app/faq`) (FR-APP-02, FR-APP-05) [2]
      (API and seed D-154; pages and shared content code D-155)
- [x] 10.4 App versions (`/app/versions`) (FR-APP-04) [1] (API and seed D-156; page D-157)
- [x] 10.5 Rider-app preview of content items; row checkboxes with bulk actions where a page
      specifies them (FR-LIST-08) [2] (bulk API D-158; checkboxes and bulk bar D-159;
      preview D-160)

**Checkpoint:** every App content page lists, creates, edits and previews items in EN and KO.

## Phase 11 - Network and Administration (branch per item) [14]

Requirements: FR-MAP-01..03, FR-MAP-07, FR-OPS-04, FR-ADM-01..03

- [x] 11.1 Service areas (`/map/areas`): list, and a map of the checked areas
      (FR-MAP-01/02) [2] (API D-161; page D-162)
- [x] 11.2 Draw and edit polygons; import and export GeoJSON (FR-MAP-03) [2]
      (polygons and API D-163; files D-164; drawing and page D-165)
- [x] 11.3 Stops: create by clicking the map, move by dragging, edit names in each language
      (FR-MAP-07) [2] (API and simulation D-166; page D-167)
- [x] 11.4 Schedule upload: our own .xlsx template (Q-7 default), validation, preview;
      creates a scheduled change (FR-OPS-04) [3] (file D-168; scheduled changes and applying
      them D-169; upload drawer D-170)
- [x] 11.5 Scheduled changes (`/admin/changes`): tabs Scheduled / Applied, create, delete
      while scheduled; applied at their time (FR-ADM-01) [2] (API D-171; page D-172)
- [x] 11.6 Service suspensions (`/admin/suspensions`): tabs Planned / Active / Ended, create,
      edit; active suspensions greyed on the live dashboard (FR-ADM-02/03) [3] (API D-173;
      in the simulation D-174; page and dashboard D-175)

**Checkpoint:** an uploaded schedule applies at its time and the simulation follows it.

## Phase 12 - Hardening and M2 acceptance (branch per item) [4]

Requirements: FR-SIM-10, section 13, NFR-PERF-01..03, NFR-PORT-01, NFR-USE-02, NFR-I18N-10, NFR-SEC-09

Open points for a production deployment are kept in `docs/OPEN-QUESTIONS.md`.

- [x] 12.1 A second fictional demo region in another country (miles, USD), added from seed
      files only (FR-SIM-10)
  - [x] 12.1a Generated passengers follow the region's seed files (names, placeholder
        phones) instead of always being Korean; tests stop assuming a single region (D-177)
  - [x] 12.1b "Lumen Valley Demo" (LV), an invented zone in California: seed files only
        (America/Los_Angeles, USD, miles, English, +1); `demo.admin` sees both regions,
        the other demo accounts stay in DJ (D-178; simulation IDs per region, D-179)
- [x] 12.2 Playwright end-to-end tests: login per role, moving vehicles, vehicle create and
      edit, trip filter and export (requirements 13.1) (D-180)
- [x] 12.3 PostgreSQL check through a Compose option (NFR-PORT-01) (D-181)
- [x] 12.4 Performance (50,000 rows, 200 vehicles), contrast and keyboard use, 40 % longer
      texts, bundle size (D-182)
- [x] 12.5 `pip-audit` and `npm audit`; README, ARCHITECTURE and `docs/openapi.json` updated;
      demo script refreshed (D-183)
- [x] 12.6 M2 acceptance; merge, tag `v0.2.0-m2`, release zip
  - [x] 12.6a `docs/ACCEPTANCE-M2.md`: a step-by-step browser walk-through of every
        Appendix A page (plus login, 403 and 404) that the owner can follow on his laptop:
        which demo account to use, what to click or type, and what should happen. It
        includes the Phase 11 pages in full: drawing and editing service areas, GeoJSON
        import and export, adding, editing and moving stops, schedule upload, scheduled
        changes (registered, applied at their time, deleted while scheduled), service
        suspensions and the greyed stops and vehicles on the dashboard, and the region
        official's view-only access to them. It also covers switching to the second region
        (miles, USD, English) and the language switch on every page. Checking it against
        the running app found seven bugs, fixed in `fix/acceptance-findings` (D-184).
  - [x] 12.6b The owner runs the walk-through and the automated checks; problems are fixed
        before the tag (his first run of the checks: `fix/laptop-check-findings`, D-185;
        the walk-through passed on 2026-10-25, its one failed test fixed in D-187)
  - [x] 12.6c Merge, tag `v0.2.0-m2`, release zip tested in an empty folder

**Checkpoint:** every Appendix A page passes its FR acceptance on mock data; i18n is complete
in EN and KO (requirements 3, M2 exit criteria).

## Phase 13 - Realistic simulation (branch per item) [8-10]

Demo realism only (D-188). Requirements 1.2 leaves dispatch and routing to the dispatch
system itself; in production the console shows what the dispatch-system adapter reports
(Phase 14). The work stays inside `backend/simulator/` (standard library only, D-059) and
the MockProvider, plus what the pages need to draw road paths. No new dependency without
asking. Demand stays invented: no real service data is used.

- [x] 13.1 Road network per region [1-2]
  - [x] 13.1a `scripts/fetch_roads.py`; the owner fetched both regions on his laptop
        (roads.json 335 KB and 373 KB, with ROADS-LICENSE.md) (D-189)
  - [x] 13.1b Road graph and fastest paths in the simulator (`simulator/roads.py`),
        `road_speeds.json`, `SIM_ROADS`, `python -m simulator.roads`; the engine still drives
        straight lines until 13.2 (D-190)
  - `scripts/fetch_roads.py` (standard library only), run by the owner on his laptop because
    cloud sessions cannot reach OpenStreetMap: downloads the drivable roads around a
    region's boundary area from the Overpass API and writes `seed/<region>/roads.json`
    (compact: nodes, edges with length, road class and one-way) and
    `seed/<region>/ROADS-LICENSE.md` (ODbL, "© OpenStreetMap contributors"). Run once per
    region; the files are committed like the other seed files.
  - Simulator: a road graph, fastest paths by travel time (Dijkstra or A*, speeds by road
    class), each stop attached to its nearest road; stop-to-stop times and paths computed
    once at start-up. A region without `roads.json` keeps straight lines (tests, new regions).
- [x] 13.2 Vehicles drive on roads [1-2]
  - [x] Dispatch plans with road travel times; vehicles move along the road path; `Trip.path`
        (already in the schema, an encoded polyline) and `distance_m` come from it; trip
        replay and the dashboard's planned routes (`GET /live/routes`) draw the streets (D-191)
  - [x] Checked: backfill time, the live dashboard with 200 vehicles, the same seed giving the
        same run, and the affected walk-through steps (dashboard, trip history list and map)
- [x] 13.3 Dispatch: cheapest insertion [2] - each new request goes where it adds the least
      vehicle time within the operating rules (the standard online method for dial-a-ride,
      as in the MATSim DRT module); requests not yet picked up are re-optimised every minute
      with small moves; idle vehicles are sent towards expected demand (D-193).
- [x] 13.4 Booking [1] - a quoted pickup window before a call is confirmed (accept or
      reject); reservations are checked for feasibility when booked (D-194).
- [x] 13.5 Persona-based demand over a month [2] - invented personas (commuter, student,
      senior to a clinic or market, shift worker, shopper), each rider with a home stop and
      usual destinations; weekday and weekend patterns, return trips, regular riders;
      targets (calls per day, shares) in the region's seed files (`demand.json`);
      `SIM_CALLS_PER_DAY` sets every region's weekday volume (D-195, D-197).
- [x] 13.6 Validation [1] - plausible KPIs (wait, detour, occupancy, pooling), the speed
      checks (D-182), a short walk-through of the affected pages; a stress scenario (for
      example 2,000 calls a day with 30 vehicles) checking that the dashboard, event log and
      lists stay fast under high volume; tag agreed with the owner (D-196, D-197): every
      check passed on the owner's laptop on 2026-10-27; tagged `v0.3.0-m2.5`.

**Checkpoint:** in both demo regions vehicles follow the streets, dispatch and booking work
as above, a month of persona-based history is generated, and every check passes on the
owner's laptop.

## Phase 14 - Milestone 3: a real dispatch system (not started)

Integrate a real dispatch system through the provider interface: an ExternalProvider adapter
passing the contract tests, a production database, hosting, and single sign-on if required.
Substeps are written once Q-4 and Q-10 of `docs/OPEN-QUESTIONS.md` are decided.

## Parked (not planned; ask before starting)

- Simulator controls `/debug/sim` (FR-SIM-09; cut in M1, D-072)
- Configurable data-retention periods (NFR-PRIV-05, Could)
- Audit-log viewer (not in the requirements document)
