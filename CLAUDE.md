# Notes for Claude sessions

This project is built across several Claude chats. None of them remembers the others:
**this repository is the only shared memory.** Every session starts by reading this file,
then `docs/PLAN.md` (what is done and what is next) and the decisions in `docs/DECISIONS.md`
that touch the work at hand (and at least its newest 15 rows). `docs/ARCHITECTURE.md`
explains the provider pattern and data flow. Every session ends by updating
[Current state](#current-state).

## Current state

Update this section at the end of every session, in the same pull request as the work.

- **Updated:** 2026-11-17
- **`main`:** version 0.3.0, the first commit of this repository. Phases 0-13 are done:
  Milestone 1, Milestone 2 (D-177 to D-187; the walk-through `docs/ACCEPTANCE-M2.md` passed
  on the owner's laptop on 2026-10-25) and Phase 13 (realistic simulation, D-188 to D-197):
  roads, cheapest insertion with re-planning and rebalancing, booking with pickup windows,
  persona demand, validation tests and the stress check; every check passed on the owner's
  laptop on 2026-10-27. The development history (292 commits and 61 pull requests from
  2026-10-08 to 2026-10-27, milestone tags `v0.1.0-m1`, `v0.2.0-m2` and `v0.3.0-m2.5`) is
  kept in a private repository; pull request numbers in `docs/` refer to it.
- **Last decision:** D-197 (the next new row is D-198).
- **Last migration:** `0010_call_pickup_window` (the next is `0011`).
- **In progress:** nothing.
- **Next:** maintenance only (dependency updates, bug fixes, documentation), starting with
  the dev-tool upgrades in Known gaps. Phase 14 (Milestone 3), integrating a real dispatch
  system through the provider interface, is not started; the points to decide first are in
  `docs/OPEN-QUESTIONS.md`, and their stated defaults apply until then.
- **Known gaps:** dependency fixes waiting for the two-week rule (D-183, D-186), all dev
  tools only: zod 4.6.6 (in the lockfile, under eslint-plugin-react-hooks) from 2026-10-25,
  vitest 4.1.12 from 2026-10-29, filelock 4.2.1 and virtualenv 21.14.9 from 2026-10-31,
  certifi 2026.10.19 from 2026-11-03. One `chore:` pull request on or after 2026-11-03
  takes them all, then `pip-audit` and `npm audit` should be clean. The full frontend test
  run takes about 20 minutes on a 2-CPU cloud machine and 4 on the owner's laptop; the
  full backend run about 20 minutes on both. SQLite queries that read rows out of order
  were about 3 times slower on the laptop than in the cloud (D-185), so list timings
  measured in the cloud need that margin.

## How the owner works

- **One chat per phase**, one branch per item (`feat/<name>`, `fix/<name>`, or `docs/<name>`
  for documentation only), merged into `main` by pull request when the item's checks pass.
  `main` always runs.
- **Delivery: files by default.** The owner applies the work himself on his Windows laptop.
  Each substep gives:
  1. complete contents of every new or changed file (never diffs or partial snippets);
  2. the commands to run, in PowerShell, saying which folder they run from;
  3. the expected result.

  New rows for `docs/DECISIONS.md` are given on their own, to paste at the end of its table
  (D-112).
- **Direct pushes only when the owner says so in that chat.** Then the same branch and pull
  request rules apply. Run every check below before pushing, and say in the chat what was
  pushed and the pull request link.
- A substep is done only when its expected result has been seen. Errors are fixed before
  moving on.
- Commits follow Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`,
  `refactor:`). An item is usually its feature commit(s) followed by a `docs:` commit that
  ticks `docs/PLAN.md` and adds the item's decision rows (see `git log`).
- Effort is planned in Claude usage sessions; estimates are in brackets in the plan, e.g. [2].
- Nothing is cut, re-ordered or started from "Parked" without asking the owner.
- The requirements document is **not** in the repository (D-112). The owner attaches it to
  each phase chat. Never commit it. Requirement IDs (`FR-...`, `NFR-...`) and section
  numbers ("requirements 7.1") in comments and documents refer to it. Anything it does not
  cover becomes a new row in `docs/DECISIONS.md`.

## Public repository, invented data

The repository is public, and all names in demo data are invented (NFR-CONF-01): people,
operators, stops, plates, phone numbers and addresses in the seed files, tests and
examples. Never write the name of a real person, organization, deployment, product or
domain into files, commits, branch names or pull requests. Never commit secrets: real
values go only into `.env` (git-ignored); `.env.example` holds demo values that are safe to
publish.

The deny-list check enforces this (D-011). Its terms (`.denylist.txt`) are git-ignored and
exist only on the owner's laptop. In a cloud session the deny-list hook passes without
checking anything, so after a direct push the owner runs
`python scripts/check_denylist.py --all` once after pulling. Its result counts only when it
says "Confidentiality check passed (… files, … terms)": "not found" or "has no terms -
confidentiality check skipped" means nothing was checked, even though the pre-commit hook
still shows "Passed".

## Where a session may be running

| | Owner's laptop | Claude cloud session |
| --- | --- | --- |
| Shell | PowerShell (Windows) | bash (Linux) |
| Clone folder | `orrery-console` (D-002) | wherever it was cloned |
| Python | `py -3.12`, venv `backend\.venv` | `python3.12 -m venv .venv` (`python3` may be newer) |
| Docker | yes (packaging, acceptance) | usually not |

Cloud sessions: if `pip` or `npm` cannot resolve `pypi.org` or `registry.npmjs.org`, set
`NO_PROXY=localhost,127.0.0.1` (and `no_proxy`, `npm_config_noproxy`) for the install so it
goes through the session's proxy. Copy `.env.example` to `.env` before running the backend.

## Repository map

```
backend/app/api/v1/      one module per area (accounts, calls, fleet, stats, ...); router.py
backend/app/api/listing.py   shared list parameters, filters, periods (D-084)
backend/app/providers/   provider interface, MockProvider, ExternalProvider stub
backend/app/schemas/     canonical schemas (mypy strict)
backend/app/store/       console-store tables (users, sessions, favorites, audit, ...)
backend/simulator/       pure-logic simulation (no backend imports, D-005)
backend/alembic/versions/    migrations
backend/tests/           pytest; tests/contract/ = provider contract tests
frontend/src/pages/<area>/   one folder per sidebar group
frontend/src/components/list/  ListPage, FilterBar, DataTable, FormDrawer, StatusChip, ...
frontend/src/app/        routes, navigation (sidebar), layout, permission guards
frontend/src/api/        openapi-fetch client; schema.d.ts is generated
frontend/src/i18n/locales/{en,ko}/<namespace>.json   every visible string
frontend/src/format/     dates, numbers, units, phone numbers (region-aware)
seed/<region>/           demo region seed files (daejeon-demo, lumen-valley-demo)
docs/                    PLAN, DECISIONS, ARCHITECTURE, OPEN-QUESTIONS, openapi.json
```

## Conventions that are easy to miss

`docs/DECISIONS.md` is authoritative; these come up in almost every item.

- Errors are RFC 9457 problem+json. Check order: permission, scope, region, dates, so 403
  comes before 404 before 422 (D-033, D-084). A region or operator outside the user's scope
  is the same 404 as a missing one.
- List endpoints use the helpers in `app/api/listing.py`; list pages keep their state in the
  URL under the API's own parameter names (D-090).
- Writes are audited; names and personal data are redacted, passwords never stored (D-133).
- Every visible string exists in `en` and `ko` with the same keys (`npm run i18n:check`).
- Dependencies are pinned exactly, and a new one must be at least two weeks old:
  `npm install --save-exact --before=<date two weeks ago> <pkg>@<version>` (D-043, D-141);
  Python pins go in `requirements*.txt`. Ask before adding any dependency.
- A database change needs a new Alembic migration. After any API schema change, regenerate
  the frontend types: backend running, then `npm run api:generate` from `frontend/`.
- Each item adds backend tests (including permissions per role) and frontend tests next to
  the code (`*.test.ts(x)`).
- Rich text (notices, text popups, FAQ answers) is HTML cleaned on the server by
  `app/core/richtext.py` (D-146), edited in the browser with `RichTextField` (TipTap,
  lazy-loaded, D-148) and shown with `RichTextView` (D-160). Never render stored HTML with
  `dangerouslySetInnerHTML`.
- Docs and decision rows are written in plain, short English, like the existing rows.

## Checks (all must pass before a merge)

GitHub Actions (`.github/workflows/ci.yml`) runs the first three rows on every push and
pull request. The others are run by hand when their row says so.

| Check | From | Command |
| --- | --- | --- |
| Lint, format, types | `backend/` | `ruff check .` ; `ruff format --check .` ; `mypy --config-file pyproject.toml app simulator` |
| Tests | `backend/` | `pytest` |
| Types, lint, format, i18n, tests | `frontend/` | `npm run check` |
| End-to-end (milestones, and changes to login, dashboard, Vehicles or Trip history) | `frontend/` | `npm run e2e` (first time `npx playwright install chromium`; a cloud session sets `E2E_CHROMIUM_PATH=/opt/pw-browsers/chromium`) |
| PostgreSQL (milestones, and changes to queries or migrations) | `backend/` | `pytest` with `TEST_DATABASE_URL=postgresql+asyncpg://<user>:<password>@127.0.0.1:5432/postgres` (D-181) |
| Speed, contrast, keyboard, long texts, bundle (milestones, and layout or list changes) | `frontend/`, `backend/` | `npm run e2e:checks` ; `python -m app.perf_lists` (D-182) |
| Stress (milestones, and changes to the simulator, dispatch or live updates) | `backend/` | `python -m app.stress` (D-196) |
| Commit hooks incl. deny-list | root | `pre-commit run --all-files` |
| Vulnerabilities (milestones) | `backend/`, `frontend/` | `pip-audit -r requirements.txt -r requirements-dev.txt --no-deps --disable-pip` ; `npm audit` |

## Ending a session

1. Everything worth keeping is committed and pushed, including unfinished work on its item
   branch (say in the commit body that it is unfinished). A branch that exists only on one
   computer or in one chat is lost to the next session.
2. Update [Current state](#current-state): last item, last decision and migration numbers,
   what is in progress (branch name, last finished substep, what is left) and what is next.
3. When delivering files to the owner, include the updated `CLAUDE.md` among them.
