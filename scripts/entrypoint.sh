#!/bin/sh
set -e

echo "Applying database migrations..."
alembic upgrade head

echo "Checking if database requires synthetic seed data..."
python -c "
from app.database import SessionLocal
from app.models import Isolate
import subprocess

with SessionLocal() as db:
    count = db.query(Isolate).count()
    if count == 0:
        print('Database empty: generating 400 synthetic isolates (Seed=42)...')
        subprocess.run(
            ['python', 'scripts/generate_synthetic_data.py', '--count', '400', '--no-csv'],
            check=True,
        )
    else:
        print(f'Database already contains {count} isolates.')
"

echo "Starting Uvicorn web server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
