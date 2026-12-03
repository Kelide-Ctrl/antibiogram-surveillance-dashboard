"""
Integration tests for FastAPI endpoints:
- Mobile-first data entry
- CSV bulk import with row-level validation & row number reporting
- Cumulative Antibiogram matrix view with n >= 30 vs insufficient n
- CSV export
"""

import io

from sqlalchemy import select

from app.models import Isolate, Organism, SusceptibilityResult


def test_home_page_renders(client):
    """Test home page cumulative antibiogram view renders successfully."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Cumulative Antibiogram" in response.text
    assert "SYNTHETIC DATA" in response.text
    assert "Nigeria Data Protection Act 2023" in response.text


def test_entry_form_view_renders(client):
    """Test data entry form renders with seeded organisms and antibiotics."""
    response = client.get("/entry")
    assert response.status_code == 200
    assert "Culture" in response.text and "Susceptibility Entry Form" in response.text
    assert "Pseudonymous Patient Code" in response.text
    assert "Escherichia coli" in response.text


def test_entry_form_submission_success(client, db_session):
    """Test valid single isolate logging."""
    # Retrieve valid organism ID
    org = db_session.scalars(select(Organism).where(Organism.code == "ECO")).first()
    assert org is not None

    payload = {
        "patient_code": "PT-99001",
        "collection_date": "2026-03-20",
        "specimen_type": "Urine",
        "facility_ward": "Male Medical Ward",
        "organism_id": str(org.id),
        "abx_1": "S",
        "abx_2": "R",
    }

    response = client.post("/entry", data=payload)
    assert response.status_code == 200
    assert "Isolate successfully recorded" in response.text
    assert "PT-99001" in response.text


def test_entry_form_submission_missing_required(client):
    """Test entry form rejects missing patient code with 400 error."""
    payload = {
        "patient_code": "",  # missing
        "collection_date": "2026-03-20",
        "specimen_type": "Urine",
        "facility_ward": "Male Medical Ward",
        "organism_id": "1",
    }

    response = client.post("/entry", data=payload)
    assert response.status_code == 400
    assert "Pseudonymous patient code is required" in response.text


def test_csv_template_download(client):
    """Test downloading the documented CSV template."""
    response = client.get("/export/template.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "patient_code,collection_date,specimen_type,facility_ward,organism_code" in response.text
    assert "SYNTHETIC DATA" in response.text


def test_csv_import_valid(client, db_session):
    """Test valid CSV bulk import."""
    csv_content = (
        "# SYNTHETIC DATA ONLY\n"
        "patient_code,collection_date,specimen_type,facility_ward,organism_code,CIP,GEN,MEM\n"
        "PT-80001,2026-04-01,Urine,ICU,ECO,S,R,S\n"
        "PT-80002,2026-04-02,Blood,Surgical Ward,KPN,R,S,S\n"
    )
    files = {"csv_file": ("test_import.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")}

    response = client.post("/import", files=files)
    assert response.status_code == 200
    assert "Successfully imported" in response.text
    assert "2" in response.text
    assert "isolate records" in response.text


def test_csv_import_rejects_malformed_rows_and_reports_row_numbers(client):
    """
    Acceptance Criteria:
    CSV import rejects a malformed row and reports its row number.
    Reject invalid rows; never silently coerce.
    """
    csv_content = (
        "# SYNTHETIC DATA BULK IMPORT\n"
        "patient_code,collection_date,specimen_type,facility_ward,organism_code,CIP,MEM\n"
        "PT-81001,2026-05-01,Urine,Medical,ECO,S,S\n"  # Row 3: Valid
        "PT-81002,invalid-date,Blood,ICU,ECO,S,S\n"  # Row 4: Malformed date
        "PT-81003,2026-05-03,Sputum,Pediatric,UNKNOWN_ORG,S,S\n"  # Row 5: Unknown organism
        "PT-81004,2026-05-04,Wound,Surgical,ECO,INVALID_SIR,S\n"  # Row 6: Invalid S/I/R
    )
    files = {"csv_file": ("malformed.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")}

    response = client.post("/import", files=files)
    assert response.status_code == 200  # Partial import page rendered with error report

    # Verify error report lists exact row numbers and detailed reasons
    content = response.text
    assert "Validation Error Report" in content
    assert "Row 4:" in content
    assert "Invalid collection date" in content
    assert "Row 5:" in content
    assert "Unknown organism code" in content
    assert "Row 6:" in content
    assert "Invalid interpretation" in content
    assert "Imported: <strong>1</strong> valid rows" in content
    assert "Rejected: <strong>3</strong> malformed rows" in content


def test_antibiogram_shows_insufficient_n_and_percentage(client, db_session):
    """
    Acceptance Criteria:
    Antibiogram shows 'insufficient n' below 30 and %S at or above 30.
    """
    # Clean previous isolates for deterministic testing
    db_session.query(SusceptibilityResult).delete()
    db_session.query(Isolate).delete()
    db_session.commit()

    org_eco = db_session.scalars(select(Organism).where(Organism.code == "ECO")).first()
    org_sau = db_session.scalars(select(Organism).where(Organism.code == "SAU")).first()
    assert org_eco and org_sau

    # Generate CSV with:
    # 30 distinct patients for ECO with CIP=S (n=30 -> should report 100%)
    # 5 distinct patients for SAU with CIP=S (n=5 < 30 -> should report "insufficient n")
    csv_lines = [
        "patient_code,collection_date,specimen_type,facility_ward,organism_code,CIP,MEM"
    ]
    for i in range(1, 31):
        csv_lines.append(f"PT-DEMO-{i:03d},2026-06-01,Urine,Ward,ECO,S,S")
    for i in range(1, 6):
        csv_lines.append(f"PT-SAU-{i:03d},2026-06-01,Wound,Ward,SAU,S,")

    csv_data = "\n".join(csv_lines)
    files = {"csv_file": ("demo.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    client.post("/import", files=files)

    # View antibiogram for 2026
    response = client.get("/?start_date=2026-01-01&end_date=2026-12-31")
    assert response.status_code == 200

    # ECO x CIP should report 100% (n=30)
    assert "100%" in response.text
    # SAU x CIP should show "insufficient n" (n=5)
    assert "insufficient n" in response.text


def test_export_antibiogram_csv(client):
    """Test exporting the antibiogram matrix as CSV."""
    response = client.get("/export/csv?start_date=2026-01-01&end_date=2026-12-31")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment;" in response.headers.get("content-disposition", "")
    assert "Organism Code,Organism Name,Total Isolates Tested" in response.text
    assert "# SYNTHETIC DATA" in response.text


def test_export_antibiogram_pdf(client):
    """Test exporting cumulative antibiogram as formatted ReportLab PDF."""
    response = client.get("/export/pdf?start_date=2026-01-01&end_date=2026-12-31")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment;" in response.headers.get("content-disposition", "")
    assert response.content.startswith(b"%PDF-")


def test_trends_view(client):
    """Test quarterly trend view with flag rule rendering."""
    response = client.get("/trends?organism_code=ECO&antibiotic_code=CIP")
    assert response.status_code == 200
    assert "Longitudinal AMR Trends" in response.text
    assert "FLAG RULE SPECIFICATION" in response.text

