#!/bin/sh
# Start-up of the API container (PLAN 7.1).
#
# 1. Bring the database up to date (Alembic migrations, NFR-MNT-05).
# 2. Load the demo seed. It is insert-only (D-025), so a restart keeps every change
#    made in the console.
# 3. Run the API with ONE worker: the simulator and the live event bus live inside that
#    one process (D-065, D-068); a second worker would run a second simulation.
set -eu

cd /app/backend

echo "orrery: applying database migrations"
alembic upgrade head

echo "orrery: loading the demo seed"
python -m app.seed

echo "orrery: starting the API on port 8000"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
