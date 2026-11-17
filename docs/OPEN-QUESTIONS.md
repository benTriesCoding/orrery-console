# Open questions for a production deployment

The console runs on simulated data. Connecting it to a real dispatch system (Milestone 3)
means deciding the points below. Each has a default that the current build follows, so none
of them blocks the demo. "Built on" lists the decisions that follow the default and would
change with a different answer. When a point is decided, write the answer into
`docs/DECISIONS.md` (a new row that names the question and the decisions it changes), then
update or remove its line here.

## Questions from the requirements document (section 15)

| ID | Decision to make | Default the build follows | Built on |
| --- | --- | --- | --- |
| Q-1 | Product name and brand assets | Working name, neutral logo, configurable colour | D-007, D-052 |
| Q-2 | Stay a demo on simulated data, or go to production on a real dispatch system, and on what timeline | Every page on simulated data (Milestone 2) | D-112 |
| Q-3 | Which data lives in the dispatch system and which in the console database | Operational data through the provider; console-only data local | D-022, D-127, D-145, D-169, D-173 |
| Q-4 | The dispatch system's API (REST, streaming, authentication), its documentation and a test environment | Provider stub only | Phase 14 |
| Q-5 | Whether rule changes apply at once to new calls, and who may change them | Administrators only; "applies to new calls" | D-119, D-120, D-171 |
| Q-6 | Live interventions (reassign a call, pull a vehicle, cancel for a rider) | Only staff call creation and cancellation | D-124 |
| Q-7 | The schedule file format, and whether a blank template is supplied | Our own .xlsx template | D-168 |
| Q-8 | The operator's own KPI definitions | Requirements 6.3 | D-067 |
| Q-9 | A second country: languages, units, data residency | Requirements 11 design; a second demo region in California (12.1) | 12.1 |
| Q-10 | Production hosting; single sign-on | Local only | Phase 14 |
| Q-11 | Map provider per country | OpenStreetMap through the map adapter | D-075 |
| Q-12 | Other fleet types (taxi, delivery, autonomous) | DRT only; `fleet_type` reserved | - |

## Our own readings to confirm

The requirements document does not say these; a reading was chosen so the pages could be
built. Each is cheap to change while the console still runs on simulated data.

| Decision | What we assumed | To settle with the operator |
| --- | --- | --- |
| D-174 | A service suspension stops new calls that start or end at a paused stop, refuses staff calls there, and gives a paused vehicle no new calls of the paused booking type. Calls already made go on. A service area pauses the stops assigned to it, not every stop inside its outline. Times may run past midnight (22:00-26:00). | What exactly does a suspension stop in the dispatch system, and what happens to calls and trips already under way? |
| D-173 | Suspensions are created and edited, never deleted; an ended suspension cannot change. | Do operators need to delete a suspension, or edit one after it ended? |
| D-163, D-166 | Service areas and stops are never deleted: an area is hidden from the maps, a stop is set to inactive. | Is that enough, or must they be removable? |
| D-156 | App versions are registered, never edited or deleted. | Is a registered version ever corrected or withdrawn? |
| D-171 | Scheduled changes offer two types: schedules and service-area files. Stops change at once on the map; operating rules apply to new calls when saved. | Which other changes should wait for a set time? |
