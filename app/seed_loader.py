import json
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import SEEDS_FILE
from app.models import Antibiotic, Organism


def load_seed_reference_data(file_path: Optional[Path] = None) -> dict:
    """Load reference data definitions from seed JSON file."""
    path = file_path or SEEDS_FILE
    if not path.exists():
        raise FileNotFoundError(f"Reference seed file not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def seed_reference_data(db: Session, file_path: Optional[Path] = None) -> tuple[int, int]:
    """
    Populate organisms and antibiotics from the reference seed file.
    Does not duplicate existing entries by code.
    Returns (organisms_added_count, antibiotics_added_count).
    """
    data = load_seed_reference_data(file_path)

    existing_org_codes = set(db.scalars(select(Organism.code)).all())
    existing_abx_codes = set(db.scalars(select(Antibiotic.code)).all())

    orgs_added = 0
    for org_data in data.get("organisms", []):
        code = org_data["code"]
        if code not in existing_org_codes:
            db.add(
                Organism(
                    code=code,
                    name=org_data["name"],
                    gram_stain=org_data.get("gram_stain"),
                )
            )
            orgs_added += 1

    abx_added = 0
    for abx_data in data.get("antibiotics", []):
        code = abx_data["code"]
        if code not in existing_abx_codes:
            db.add(
                Antibiotic(
                    code=code,
                    name=abx_data["name"],
                    category=abx_data.get("category"),
                )
            )
            abx_added += 1

    db.commit()
    return orgs_added, abx_added
