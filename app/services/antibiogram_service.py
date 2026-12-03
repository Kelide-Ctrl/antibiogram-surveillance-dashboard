"""
Antibiogram business logic service.

Handles data query, isolate deduplication mapping, CSV parsing with
strict row-level validation, and export formatting.
"""

import csv
import io
from datetime import date
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.antibiogram.calc import (
    AntibiogramConfig,
    AntibiogramMatrix,
    IsolateRecord,
    OrganismAntibioticTrend,
    calculate_antibiogram_matrix,
    calculate_quarterly_trend,
)
from app.models import Antibiotic, Isolate, Organism, SusceptibilityResult


def get_all_organisms(db: Session) -> list[Organism]:
    """Retrieve all organisms ordered by name."""
    return list(db.scalars(select(Organism).order_by(Organism.name)).all())


def get_all_antibiotics(db: Session) -> list[Antibiotic]:
    """Retrieve all antibiotics ordered by category and name."""
    return list(db.scalars(select(Antibiotic).order_by(Antibiotic.category, Antibiotic.name)).all())


def get_distinct_specimens(db: Session) -> list[str]:
    """Retrieve distinct specimen types present in isolates table."""
    return list(
        db.scalars(
            select(Isolate.specimen_type).distinct().order_by(Isolate.specimen_type)
        ).all()
    )


def get_distinct_wards(db: Session) -> list[str]:
    """Retrieve distinct facility wards present in isolates table."""
    return list(
        db.scalars(
            select(Isolate.facility_ward).distinct().order_by(Isolate.facility_ward)
        ).all()
    )


def get_antibiogram_matrix_data(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    specimen_type: Optional[str] = None,
    facility_ward: Optional[str] = None,
    config: Optional[AntibiogramConfig] = None,
) -> dict[str, Any]:
    """
    Query database isolates and compute cumulative antibiogram matrix.

    Applies first-isolate de-duplication per CLSI M39 rules and generates
    the organism x antibiotic susceptibility summary.
    """
    if config is None:
        config = AntibiogramConfig()

    # Query isolates with preloaded results and relationships
    stmt = (
        select(Isolate)
        .options(
            joinedload(Isolate.organism),
            joinedload(Isolate.results).joinedload(SusceptibilityResult.antibiotic),
        )
        .order_by(Isolate.collection_date.asc(), Isolate.id.asc())
    )

    if start_date:
        stmt = stmt.where(Isolate.collection_date >= start_date)
    if end_date:
        stmt = stmt.where(Isolate.collection_date <= end_date)
    if specimen_type and specimen_type.strip():
        stmt = stmt.where(Isolate.specimen_type == specimen_type.strip())
    if facility_ward and facility_ward.strip():
        stmt = stmt.where(Isolate.facility_ward == facility_ward.strip())

    db_isolates = db.scalars(stmt).unique().all()

    # Transform into IsolateRecord domain objects
    domain_records: list[IsolateRecord] = []
    for iso in db_isolates:
        res_dict = {
            res.antibiotic.code: res.interpretation
            for res in iso.results
            if res.antibiotic is not None
        }
        domain_records.append(
            IsolateRecord(
                patient_code=iso.patient_code,
                organism_code=iso.organism.code,
                collection_date=iso.collection_date,
                results=res_dict,
                isolate_id=iso.id,
            )
        )

    all_orgs = get_all_organisms(db)
    all_abx = get_all_antibiotics(db)

    org_codes = [org.code for org in all_orgs]
    abx_codes = [abx.code for abx in all_abx]

    # Calculate antibiogram matrix
    matrix: AntibiogramMatrix = calculate_antibiogram_matrix(
        isolates=domain_records,
        organisms=org_codes,
        antibiotics=abx_codes,
        config=config,
        start_date=start_date,
        end_date=end_date,
    )

    return {
        "matrix": matrix,
        "organisms": all_orgs,
        "antibiotics": all_abx,
        "specimens": get_distinct_specimens(db),
        "wards": get_distinct_wards(db),
        "total_raw_isolates": len(db_isolates),
        "total_deduped_isolates": matrix.total_isolates_analyzed,
        "filters": {
            "start_date": start_date.isoformat() if start_date else "",
            "end_date": end_date.isoformat() if end_date else "",
            "specimen_type": specimen_type or "",
            "facility_ward": facility_ward or "",
        },
    }


def create_isolate_record(
    db: Session,
    patient_code: str,
    collection_date: date,
    specimen_type: str,
    facility_ward: str,
    organism_id: int,
    susceptibilities: dict[int, str],
) -> Isolate:
    """
    Create a single culture and sensitivity isolate record.

    Validates pseudonymous patient code and records S/I/R interpretations.
    """
    clean_patient_code = patient_code.strip()
    if not clean_patient_code:
        raise ValueError("Pseudonymous patient code is required.")

    # Validate organism exists
    org = db.get(Organism, organism_id)
    if not org:
        raise ValueError(f"Organism with ID {organism_id} does not exist.")

    isolate = Isolate(
        patient_code=clean_patient_code,
        collection_date=collection_date,
        specimen_type=specimen_type.strip(),
        facility_ward=facility_ward.strip(),
        organism_id=organism_id,
    )
    db.add(isolate)
    db.flush()

    for abx_id, interpretation in susceptibilities.items():
        interp = interpretation.strip().upper()
        if interp in ("S", "I", "R"):
            db.add(
                SusceptibilityResult(
                    isolate_id=isolate.id,
                    antibiotic_id=abx_id,
                    interpretation=interp,
                )
            )

    db.commit()
    db.refresh(isolate)
    return isolate


def import_csv_isolates(
    db: Session,
    file_content: str,
) -> dict[str, Any]:
    """
    Parse and import CSV isolates with row-level validation.

    REJECTION RULE:
    Reject invalid rows; never silently coerce.
    Each rejected row reports its exact line number and detailed error reason.
    Valid rows are persisted into the database.
    """
    lines = file_content.splitlines()
    if not lines:
        return {
            "total_rows": 0,
            "imported_count": 0,
            "rejected_count": 0,
            "errors": ["The submitted CSV file is empty."],
        }

    # Cache reference maps
    org_map = {org.code.upper(): org for org in db.scalars(select(Organism)).all()}
    abx_map = {abx.code.upper(): abx for abx in db.scalars(select(Antibiotic)).all()}

    # Filter out initial comment lines while tracking line numbers
    valid_csv_lines = []
    line_number_map = {}  # 0-indexed reader row -> original 1-based file line number
    file_line_num = 0

    for raw_line in lines:
        file_line_num += 1
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        line_number_map[len(valid_csv_lines)] = file_line_num
        valid_csv_lines.append(raw_line)

    if not valid_csv_lines:
        return {
            "total_rows": 0,
            "imported_count": 0,
            "rejected_count": 0,
            "errors": ["No CSV data rows found (only comments or blank lines)."],
        }

    reader = csv.reader(io.StringIO("\n".join(valid_csv_lines)))
    try:
        header = next(reader)
    except StopIteration:
        return {
            "total_rows": 0,
            "imported_count": 0,
            "rejected_count": 0,
            "errors": ["CSV header missing."],
        }

    clean_header = [h.strip() for h in header]
    required_cols = [
        "patient_code",
        "collection_date",
        "specimen_type",
        "facility_ward",
        "organism_code",
    ]

    for req in required_cols:
        if req not in clean_header:
            return {
                "total_rows": 0,
                "imported_count": 0,
                "rejected_count": 0,
                "errors": [f"CSV header missing required column: '{req}'."],
            }

    patient_idx = clean_header.index("patient_code")
    date_idx = clean_header.index("collection_date")
    specimen_idx = clean_header.index("specimen_type")
    ward_idx = clean_header.index("facility_ward")
    org_idx = clean_header.index("organism_code")

    # Map remaining columns to potential antibiotics
    abx_col_indices: dict[int, Antibiotic] = {}
    for idx, col_name in enumerate(clean_header):
        if idx in (patient_idx, date_idx, specimen_idx, ward_idx, org_idx):
            continue
        col_clean = col_name.strip().upper()
        if col_clean in abx_map:
            abx_col_indices[idx] = abx_map[col_clean]

    imported_count = 0
    rejected_count = 0
    errors: list[str] = []

    # Read data rows
    row_counter = 0
    for row in reader:
        row_counter += 1
        line_num = line_number_map.get(row_counter, row_counter + 1)

        if not any(cell.strip() for cell in row):
            continue  # ignore blank line

        if len(row) < len(clean_header):
            msg = (
                f"Row {line_num}: Insufficient columns "
                f"(expected {len(clean_header)}, found {len(row)})."
            )
            errors.append(msg)
            rejected_count += 1
            continue

        row_errors: list[str] = []

        # Validate patient code
        patient_code = row[patient_idx].strip()
        if not patient_code:
            row_errors.append("Missing pseudonymous patient code")

        # Validate collection date
        date_str = row[date_idx].strip()
        coll_date: Optional[date] = None
        if not date_str:
            row_errors.append("Missing collection date")
        else:
            try:
                coll_date = date.fromisoformat(date_str)
            except ValueError:
                row_errors.append(f"Invalid collection date '{date_str}' (expected YYYY-MM-DD)")

        # Validate specimen type
        specimen_type = row[specimen_idx].strip()
        if not specimen_type:
            row_errors.append("Missing specimen type")

        # Validate facility ward
        facility_ward = row[ward_idx].strip()
        if not facility_ward:
            row_errors.append("Missing facility/ward")

        # Validate organism code
        org_code = row[org_idx].strip().upper()
        if not org_code:
            row_errors.append("Missing organism code")
        elif org_code not in org_map:
            row_errors.append(
                f"Unknown organism code '{org_code}'. Must match seeded reference organisms."
            )

        # Validate antibiotic values
        valid_susceptibilities: dict[int, str] = {}
        for idx, abx_obj in abx_col_indices.items():
            if idx < len(row):
                val = row[idx].strip().upper()
                if not val:
                    continue
                if val in ("S", "I", "R"):
                    valid_susceptibilities[abx_obj.id] = val
                else:
                    row_errors.append(
                        f"Invalid interpretation '{row[idx]}' for antibiotic '{abx_obj.code}'. "
                        "Must be 'S', 'I', or 'R'."
                    )

        if row_errors:
            for err in row_errors:
                errors.append(f"Row {line_num}: {err}")
            rejected_count += 1
            continue

        # If all fields valid, insert
        assert coll_date is not None
        organism_id = org_map[org_code].id
        isolate = Isolate(
            patient_code=patient_code,
            collection_date=coll_date,
            specimen_type=specimen_type,
            facility_ward=facility_ward,
            organism_id=organism_id,
        )
        db.add(isolate)
        db.flush()

        for abx_id, interp in valid_susceptibilities.items():
            db.add(
                SusceptibilityResult(
                    isolate_id=isolate.id,
                    antibiotic_id=abx_id,
                    interpretation=interp,
                )
            )
        imported_count += 1

    db.commit()

    return {
        "total_rows": imported_count + rejected_count,
        "imported_count": imported_count,
        "rejected_count": rejected_count,
        "errors": errors,
    }


def generate_antibiogram_csv_content(data: dict[str, Any]) -> str:
    """
    Generate downloadable CSV content from antibiogram calculation data.
    Organism x Antibiotic grid with %S and n.
    """
    output = io.StringIO()
    output.write("# SYNTHETIC DATA ONLY - Antibiogram Surveillance Export\n")

    matrix: AntibiogramMatrix = data["matrix"]
    all_abx: list[Antibiotic] = data["antibiotics"]
    all_orgs: list[Organism] = data["organisms"]

    # Header row
    header = ["Organism Code", "Organism Name", "Total Isolates Tested"]
    for abx in all_abx:
        header.append(f"{abx.code} %S")
        header.append(f"{abx.code} n")
    writer = csv.writer(output)
    writer.writerow(header)

    for org in all_orgs:
        row = [
            org.code,
            org.name,
            matrix.organism_counts.get(org.code, 0),
        ]
        for abx in all_abx:
            cell = matrix.cells.get((org.code, abx.code))
            if cell and cell.n > 0:
                row.append(cell.display)
                row.append(cell.n)
            else:
                row.append("-")
                row.append(0)
        writer.writerow(row)

    return output.getvalue()


def generate_csv_template_content(db: Session) -> str:
    """Generate sample CSV import template with documented instructions."""
    all_abx = get_all_antibiotics(db)
    abx_codes = [abx.code for abx in all_abx]

    output = io.StringIO()
    output.write("# SYNTHETIC DATA ONLY - Documented Bulk Import Template\n")
    output.write("# INSTRUCTIONS: Enter one isolate per row. Antibiotic columns accept S, I, R.\n")
    output.write("# PRIVACY: Pseudonymous patient code ONLY (e.g. PT-10001). No names or DOB.\n")

    fieldnames = [
        "patient_code",
        "collection_date",
        "specimen_type",
        "facility_ward",
        "organism_code",
    ] + abx_codes

    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    # Sample row
    sample_row = {
        "patient_code": "PT-10001",
        "collection_date": "2026-01-15",
        "specimen_type": "Urine",
        "facility_ward": "Male Medical Ward",
        "organism_code": "ECO",
    }
    for code in abx_codes:
        sample_row[code] = ""
    if "CIP" in sample_row:
        sample_row["CIP"] = "S"
    if "GEN" in sample_row:
        sample_row["GEN"] = "R"
    writer.writerow(sample_row)

    return output.getvalue()


def get_trends_view_data(
    db: Session,
    organism_code: Optional[str] = None,
    antibiotic_code: Optional[str] = None,
    config: Optional[AntibiogramConfig] = None,
) -> dict[str, Any]:
    """
    Retrieve quarterly trends and evaluate resistance alert flag rules.
    """
    if config is None:
        config = AntibiogramConfig()

    all_orgs = get_all_organisms(db)
    all_abx = get_all_antibiotics(db)

    stmt = (
        select(Isolate)
        .options(
            joinedload(Isolate.organism),
            joinedload(Isolate.results).joinedload(SusceptibilityResult.antibiotic),
        )
        .order_by(Isolate.collection_date.asc())
    )
    db_isolates = db.scalars(stmt).unique().all()

    domain_records = []
    for iso in db_isolates:
        res_dict = {
            res.antibiotic.code: res.interpretation
            for res in iso.results
            if res.antibiotic is not None
        }
        domain_records.append(
            IsolateRecord(
                patient_code=iso.patient_code,
                organism_code=iso.organism.code,
                collection_date=iso.collection_date,
                results=res_dict,
                isolate_id=iso.id,
            )
        )

    selected_org = organism_code or (all_orgs[0].code if all_orgs else "ECO")
    selected_abx = antibiotic_code or (all_abx[0].code if all_abx else "CIP")

    selected_trend: OrganismAntibioticTrend = calculate_quarterly_trend(
        isolates=domain_records,
        organism_code=selected_org,
        antibiotic_code=selected_abx,
        config=config,
    )

    all_alerts: list[dict[str, Any]] = []
    for org in all_orgs:
        for abx in all_abx:
            t = calculate_quarterly_trend(
                isolates=domain_records,
                organism_code=org.code,
                antibiotic_code=abx.code,
                config=config,
            )
            for p in t.points:
                if p.is_flagged:
                    all_alerts.append(
                        {
                            "organism_code": org.code,
                            "organism_name": org.name,
                            "antibiotic_code": abx.code,
                            "antibiotic_name": abx.name,
                            "quarter": p.quarter,
                            "prev_quarter": p.prev_quarter,
                            "drop_pp": p.drop_from_previous,
                            "curr_n": p.n,
                            "prev_n": p.prev_n,
                            "curr_pct_s": p.pct_s,
                            "message": p.flag_message,
                        }
                    )

    return {
        "organisms": all_orgs,
        "antibiotics": all_abx,
        "selected_org": selected_org,
        "selected_abx": selected_abx,
        "trend": selected_trend,
        "alerts": all_alerts,
        "total_isolates": len(domain_records),
    }

