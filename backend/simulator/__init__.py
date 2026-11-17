"""The demo simulator: a pretend DRT service that produces calls, trips and events (requirements 9).

This is a pure-logic package (D-005). It imports only the Python standard library,
never the backend (app/), the database or the web framework. It receives a
description of the world (stops, vehicles, schedules, rules) and reports everything
that happens to a "sink" it is given. In the API process, MockProvider is that sink:
it saves each change and publishes it to the live event bus. Standalone, a simple
sink just counts or prints, so the simulator can be run and tested on its own
(FR-SIM-01).

Modules:
- clock: simulated time running SIM_SPEED times faster than the wall clock
- rng:   reproducible random numbers and IDs from SIM_SEED
- geo:   distances, headings, interpolation and polyline encoding
"""
