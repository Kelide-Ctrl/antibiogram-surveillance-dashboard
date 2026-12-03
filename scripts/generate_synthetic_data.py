"""
Synthetic data generator for Antibiogram surveillance prototype.

PRIVACY AND COMPLIANCE NOTICE:
- Generates SYNTHETIC DATA ONLY using a fixed pseudo-random seed (seed=42).
- Pseudonymous patient codes ONLY (e.g. 'PT-10001').
- NEVER generates or stores patient names, phone numbers, addresses, or dates of birth.
- All exported files and database rows are tagged as SYNTHETIC DATA.
"""

import argparse
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# Ensure repository root is on sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import DATABASE_URL  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import Antibiotic, Isolate, Organism, SusceptibilityResult  # noqa: E402
from app.seed_loader import seed_reference_data  # noqa: E402

RANDOM_SEED = 42

SPECIMEN_TYPES = [
    "Urine",
    "Blood",
    "Sputum",
    "Wound Swab",
    "Aspirate",
    "Cerebrospinal Fluid",
]

FACILITY_WARDS = [
    "Male Medical Ward",
    "Female Medical Ward",
    "Surgical Ward",
    "Pediatric Ward",
    "Intensive Care Unit",
    "Outpatient Clinic",
    "Accident & Emergency",
]

# Baseline resistance probabilities for realistic synthetic profiles (NOT clinical advice)
ORGANISM_ABX_PROFILES = {
    "ECO": {  # E. coli
        "AMK": (0.85, 0.10, 0.05),  # (P(S), P(I), P(R))
        "AMP": (0.25, 0.15, 0.60),
        "SAM": (0.45, 0.20, 0.35),
        "CIP": (0.55, 0.10, 0.35),
        "CRO": (0.60, 0.05, 0.35),
        "MEM": (0.95, 0.03, 0.02),
        "GEN": (0.70, 0.05, 0.25),
        "SXT": (0.40, 0.05, 0.55),
        "NIT": (0.88, 0.05, 0.07),
    },
    "KPN": {  # Klebsiella pneumoniae
        "AMK": (0.80, 0.10, 0.10),
        "AMP": (0.02, 0.03, 0.95),  # intrinsically resistant
        "SAM": (0.40, 0.15, 0.45),
        "CIP": (0.50, 0.10, 0.40),
        "CRO": (0.45, 0.05, 0.50),
        "MEM": (0.90, 0.05, 0.05),
        "GEN": (0.65, 0.05, 0.30),
        "SXT": (0.45, 0.05, 0.50),
    },
    "PAE": {  # Pseudomonas aeruginosa
        "AMK": (0.75, 0.10, 0.15),
        "CIP": (0.60, 0.10, 0.30),
        "CAZ": (0.70, 0.10, 0.20),
        "FEP": (0.72, 0.08, 0.20),
        "MEM": (0.82, 0.08, 0.10),
        "GEN": (0.65, 0.05, 0.30),
    },
    "SAU": {  # Staphylococcus aureus
        "OXA": (0.60, 0.00, 0.40),  # MRSA rate ~40%
        "VAN": (0.99, 0.01, 0.00),
        "CIP": (0.65, 0.10, 0.25),
        "GEN": (0.75, 0.05, 0.20),
        "SXT": (0.70, 0.05, 0.25),
        "CHL": (0.80, 0.05, 0.15),
    },
    "EFA": {  # Enterococcus faecalis
        "AMP": (0.85, 0.05, 0.10),
        "VAN": (0.92, 0.03, 0.05),
        "CIP": (0.50, 0.15, 0.35),
        "NIT": (0.90, 0.05, 0.05),
    },
    "ABA": {  # Acinetobacter baumannii
        "AMK": (0.40, 0.10, 0.50),
        "MEM": (0.45, 0.10, 0.45),
        "CIP": (0.30, 0.10, 0.60),
        "GEN": (0.35, 0.05, 0.60),
    },
    "PMI": {  # Proteus mirabilis
        "AMP": (0.50, 0.10, 0.40),
        "CIP": (0.70, 0.05, 0.25),
        "CRO": (0.80, 0.05, 0.15),
        "GEN": (0.75, 0.05, 0.20),
        "MEM": (0.98, 0.01, 0.01),
    },
}


def pick_interpretation(probs: tuple[float, float, float]) -> str:
    """Randomly pick S, I, or R according to assigned probabilities."""
    r = random.random()
    p_s, p_i, _ = probs
    if r < p_s:
        return "S"
    elif r < p_s + p_i:
        return "I"
    else:
        return "R"


def generate_synthetic_records(
    num_isolates: int = 400,
    seed: int = RANDOM_SEED,
    start_date: date = date(2025, 1, 1),
    end_date: date = date(2026, 11, 15),
) -> list[dict]:
    """
    Generate synthetic culture & sensitivity records.
    Fixed random seed ensures exact reproducibility.
    """
    random.seed(seed)
    total_days = (end_date - start_date).days

    # Pool of pseudonymous patient codes (e.g. 250 patients for 400 isolates -> duplicates exist)
    num_patients = max(50, int(num_isolates * 0.65))
    patient_pool = [f"PT-{10000 + i}" for i in range(num_patients)]

    records = []
    organisms = list(ORGANISM_ABX_PROFILES.keys())

    for _ in range(num_isolates):
        # Weighted organism distribution (E. coli, K. pneumoniae, S. aureus most common)
        org_code = random.choices(
            organisms,
            weights=[35, 25, 15, 15, 4, 3, 3],
            k=1,
        )[0]

        patient_code = random.choice(patient_pool)
        delta_days = random.randint(0, total_days)
        coll_date = start_date + timedelta(days=delta_days)
        specimen = random.choice(SPECIMEN_TYPES)
        ward = random.choice(FACILITY_WARDS)

        # Generate susceptibility results for tested antibiotics
        available_abx = ORGANISM_ABX_PROFILES.get(org_code, {})
        results = {}
        for abx_code, probs in available_abx.items():
            # Most antibiotics in panel are tested (85% probability of test)
            if random.random() < 0.85:
                # Add a synthetic trend drop in late 2026 for CIP in ECO to exercise flag rule
                current_probs = probs
                if org_code == "ECO" and abx_code == "CIP" and coll_date >= date(2026, 7, 1):
                    # Reduce S probability from 0.55 down to 0.40 to trigger flag rule
                    current_probs = (0.38, 0.10, 0.52)

                results[abx_code] = pick_interpretation(current_probs)

        records.append(
            {
                "patient_code": patient_code,
                "collection_date": coll_date.isoformat(),
                "specimen_type": specimen,
                "facility_ward": ward,
                "organism_code": org_code,
                "results": results,
            }
        )

    # Sort by date for realistic chronological ordering
    records.sort(key=lambda x: x["collection_date"])
    return records


def export_synthetic_csv(
    records: list[dict],
    output_path: Path,
    all_abx_codes: list[str],
) -> None:
    """Export synthetic records to wide-format CSV matching import template."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "patient_code",
        "collection_date",
        "specimen_type",
        "facility_ward",
        "organism_code",
    ] + sorted(all_abx_codes)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        # Documented header comment
        f.write("# SYNTHETIC DATA ONLY - Prototype bulk import template\n")
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            row = {
                "patient_code": r["patient_code"],
                "collection_date": r["collection_date"],
                "specimen_type": r["specimen_type"],
                "facility_ward": r["facility_ward"],
                "organism_code": r["organism_code"],
            }
            for abx in all_abx_codes:
                row[abx] = r["results"].get(abx, "")
            writer.writerow(row)


def populate_database_with_synthetic_data(
    records: list[dict],
    db: Session,
) -> int:
    """Populate database tables with synthetic records."""
    # Ensure reference lists exist
    seed_reference_data(db)

    # Cache organism and antibiotic IDs
    org_map = {org.code: org.id for org in db.scalars(select(Organism)).all()}
    abx_map = {abx.code: abx.id for abx in db.scalars(select(Antibiotic)).all()}

    inserted_count = 0
    for r in records:
        org_code = r["organism_code"]
        if org_code not in org_map:
            continue

        isolate = Isolate(
            patient_code=r["patient_code"],
            collection_date=date.fromisoformat(r["collection_date"]),
            specimen_type=r["specimen_type"],
            facility_ward=r["facility_ward"],
            organism_id=org_map[org_code],
        )
        db.add(isolate)
        db.flush()  # assign isolate.id

        for abx_code, interp in r["results"].items():
            if abx_code in abx_map:
                db.add(
                    SusceptibilityResult(
                        isolate_id=isolate.id,
                        antibiotic_id=abx_map[abx_code],
                        interpretation=interp,
                    )
                )
        inserted_count += 1

    db.commit()
    return inserted_count


def main(
    count: int = 400,
    populate_db: bool = True,
    csv_path: Optional[Path] = None,
) -> None:
    print("=" * 60)
    print("SYNTHETIC DATA GENERATOR (RANDOM SEED = 42)")
    print("DISCLAIMER: Prototype only. Synthetic records. No real patient data.")
    print("=" * 60)

    records = generate_synthetic_records(num_isolates=count, seed=RANDOM_SEED)
    print(f"Generated {len(records)} synthetic isolate records.")

    if csv_path:
        all_abx = sorted(
            list(
                {abx for org_abx in ORGANISM_ABX_PROFILES.values() for abx in org_abx.keys()}
            )
        )
        export_synthetic_csv(records, csv_path, all_abx)
        print(f"Exported synthetic CSV dataset to: {csv_path}")

    if populate_db:
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            inserted = populate_database_with_synthetic_data(records, db)
            print(f"Successfully populated database ({DATABASE_URL}) with {inserted} isolates.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic antibiogram data.")
    parser.add_argument(
        "--count", type=int, default=400, help="Number of synthetic isolate records to generate"
    )
    parser.add_argument(
        "--no-db", action="store_true", help="Do not populate database"
    )
    csv_options = parser.add_mutually_exclusive_group()
    csv_options.add_argument(
        "--csv",
        type=str,
        default=str(BASE_DIR / "data" / "synthetic_isolates_sample.csv"),
        help="Path to export synthetic CSV file",
    )
    csv_options.add_argument(
        "--no-csv", action="store_true", help="Do not write a CSV file"
    )
    args = parser.parse_args()

    main(
        count=args.count,
        populate_db=not args.no_db,
        csv_path=Path(args.csv) if args.csv and not args.no_csv else None,
    )
