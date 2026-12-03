# Antibiogram Surveillance Dashboard

A DevOps and microbiology portfolio project that turns synthetic antimicrobial susceptibility records into a cumulative antibiogram and quarterly trend reports. I built it to explore how small diagnostic laboratories could summarize susceptibility results without manually compiling spreadsheets.

**Status:** Educational prototype. Use synthetic data only. The calculation rules have not been independently validated against CLSI M39. The app has no authentication and should run locally.

> The source upload is pending.

## What the dashboard does

- Filters the antibiogram by date range, specimen type, and ward.
- Accepts manual entries and CSV imports with row-level validation messages.
- Shows the percentage susceptible (%S) and the tested isolate count for each organism and antibiotic pair.
- Displays quarterly trends and flags qualifying declines in %S.
- Exports the current antibiogram to CSV and PDF.

## Run the demo with Docker

From the repository root, with Docker and the Compose plugin installed:

```bash
docker compose up --build
```

Open <http://127.0.0.1:8000>. On first startup, the app applies Alembic migrations and seeds 400 synthetic isolates. Compose keeps PostgreSQL on the internal network and publishes the app on localhost.

For a reproducible walkthrough:

1. On the dashboard, set the date range to **2025-01-01 through 2026-11-15** to cover the bundled dataset.
2. Open **Trends** and select an organism and antibiotic to see the quarterly breakdown. A result with too few tested isolates displays **insufficient n**.
3. Export the filtered matrix as CSV or PDF. To try the CSV importer using the bundled sample, start with an empty local database so the demo records are entered once.

Stop the stack with `docker compose down`. PostgreSQL data persists in the Compose volume.

## Run without Docker

Use Python 3.12. From the repository root:

```bash
python -m venv .venv
```

Activate with `source .venv/bin/activate` in Bash or `.\.venv\Scripts\Activate.ps1` in PowerShell. With `DATABASE_URL` unset, the app uses a local SQLite file.

```bash
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m scripts.generate_synthetic_data --count 400 --no-csv
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run the generator once per demo database. To start with empty isolate tables for an import demo, skip the generator and upload `data/synthetic_isolates_sample.csv` from the **Import** page.

## Calculation rules

The prototype retains the first isolate for each patient code and organism within the analysis period. It computes %S as `100 × S / (S + I + R)` for each tested pair. It suppresses percentages below 30 tested isolates by default. The quarterly trend rule flags a decrease of at least 10 percentage points between consecutive quarters when both counts meet the threshold. The tool accepts preassigned S, I, and R categories.

## Project layout

| Path | Contents |
| --- | --- |
| `app/antibiogram/` | Calculation and quarterly trend rules |
| `app/services/` | Data import, reporting, and PDF export |
| `app/templates/` | Jinja2 and HTMX dashboard |
| `alembic/` | SQLite and PostgreSQL schema migrations |
| `data/` and `scripts/` | Synthetic CSV, generator, and container entrypoint |
| `tests/` and `.github/workflows/` | pytest suite and GitHub Actions CI |
| `infra/terraform/` | Experimental AWS EC2 infrastructure |

The Dockerfile uses a multi-stage build and runs the application as a non-root user. The GitHub Actions workflow defines lint, test, and container build jobs. The supplied AWS Terraform bootstrap uses a placeholder container image and does not launch the Compose stack. AWS deployment remains unfinished.

## Development checks

```bash
python -m pytest
python -m ruff check .
```
