"""
Main FastAPI web application for Antibiogram Surveillance Tool.
"""

from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, File, Request, Response, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import APP_NAME
from app.database import Base, engine, get_db
from app.seed_loader import seed_reference_data
from app.services.antibiogram_service import (
    create_isolate_record,
    generate_antibiogram_csv_content,
    generate_csv_template_content,
    get_all_antibiotics,
    get_all_organisms,
    get_antibiogram_matrix_data,
    get_trends_view_data,
    import_csv_isolates,
)
from app.services.pdf_export import generate_antibiogram_pdf

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup: ensure database schema and seed reference data are loaded."""
    Base.metadata.create_all(bind=engine)
    with Session(bind=engine) as db:
        seed_reference_data(db)
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan)


@app.get("/", response_class=HTMLResponse)
def index_view(
    request: Request,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    specimen_type: Optional[str] = None,
    facility_ward: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Cumulative antibiogram view.
    Defaults to current calendar year if no date range is provided.
    """
    current_year = date.today().year
    s_date = (
        date.fromisoformat(start_date)
        if start_date
        else date(current_year, 1, 1)
    )
    e_date = (
        date.fromisoformat(end_date)
        if end_date
        else date(current_year, 12, 31)
    )

    data = get_antibiogram_matrix_data(
        db=db,
        start_date=s_date,
        end_date=e_date,
        specimen_type=specimen_type,
        facility_ward=facility_ward,
    )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=data,
    )


@app.get("/antibiogram/table", response_class=HTMLResponse)
def table_partial_view(
    request: Request,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    specimen_type: Optional[str] = None,
    facility_ward: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """HTMX partial endpoint to re-render the antibiogram matrix without full page reload."""
    current_year = date.today().year
    s_date = (
        date.fromisoformat(start_date)
        if start_date
        else date(current_year, 1, 1)
    )
    e_date = (
        date.fromisoformat(end_date)
        if end_date
        else date(current_year, 12, 31)
    )

    data = get_antibiogram_matrix_data(
        db=db,
        start_date=s_date,
        end_date=e_date,
        specimen_type=specimen_type,
        facility_ward=facility_ward,
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/antibiogram_table.html",
        context=data,
    )


@app.get("/entry", response_class=HTMLResponse)
def entry_form_view(request: Request, db: Session = Depends(get_db)):
    """Render the mobile-first isolate culture and sensitivity entry form."""
    organisms = get_all_organisms(db)
    antibiotics = get_all_antibiotics(db)
    return templates.TemplateResponse(
        request=request,
        name="entry.html",
        context={
            "organisms": organisms,
            "antibiotics": antibiotics,
            "today": date.today().isoformat(),
            "form_data": None,
            "success_message": None,
            "error_message": None,
        },
    )


@app.post("/entry", response_class=HTMLResponse)
async def submit_entry_form(request: Request, db: Session = Depends(get_db)):
    """
    Handle single isolate data submission.
    Enforces privacy constraints and records S/I/R interpretations.
    """
    form_data = await request.form()
    patient_code = str(form_data.get("patient_code", "")).strip()
    coll_date_str = str(form_data.get("collection_date", "")).strip()
    specimen_type = str(form_data.get("specimen_type", "")).strip()
    facility_ward = str(form_data.get("facility_ward", "")).strip()
    organism_id_str = str(form_data.get("organism_id", "")).strip()

    organisms = get_all_organisms(db)
    antibiotics = get_all_antibiotics(db)

    try:
        if not patient_code:
            raise ValueError("Pseudonymous patient code is required.")
        if not coll_date_str:
            raise ValueError("Collection date is required.")
        coll_date = date.fromisoformat(coll_date_str)
        if not organism_id_str:
            raise ValueError("Organism selection is required.")
        organism_id = int(organism_id_str)

        # Parse antibiotic interpretations from form keys matching 'abx_{id}'
        susceptibilities: dict[int, str] = {}
        for abx in antibiotics:
            field_name = f"abx_{abx.id}"
            val = form_data.get(field_name)
            if val and str(val).strip().upper() in ("S", "I", "R"):
                susceptibilities[abx.id] = str(val).strip().upper()

        create_isolate_record(
            db=db,
            patient_code=patient_code,
            collection_date=coll_date,
            specimen_type=specimen_type,
            facility_ward=facility_ward,
            organism_id=organism_id,
            susceptibilities=susceptibilities,
        )

        return templates.TemplateResponse(
            request=request,
            name="entry.html",
            context={
                "organisms": organisms,
                "antibiotics": antibiotics,
                "today": date.today().isoformat(),
                "form_data": None,
                "success_message": (
                    f"Isolate successfully recorded for patient {patient_code} "
                    f"with {len(susceptibilities)} tested antimicrobials."
                ),
                "error_message": None,
            },
        )
    except Exception as exc:
        return templates.TemplateResponse(
            request=request,
            name="entry.html",
            context={
                "organisms": organisms,
                "antibiotics": antibiotics,
                "today": date.today().isoformat(),
                "form_data": dict(form_data),
                "success_message": None,
                "error_message": str(exc),
            },
            status_code=400,
        )


@app.get("/import", response_class=HTMLResponse)
def import_view(request: Request):
    """Render CSV bulk import upload view."""
    return templates.TemplateResponse(
        request=request,
        name="import.html",
        context={
            "import_result": None,
        },
    )


@app.post("/import", response_class=HTMLResponse)
async def import_csv_post(
    request: Request,
    csv_file: Annotated[UploadFile, File(...)],
    db: Session = Depends(get_db),
):
    """
    Handle bulk CSV upload and perform row-level validation.
    Rejects malformed rows with line numbers reported; never silently coerces.
    """
    if not csv_file.filename or not csv_file.filename.lower().endswith(".csv"):
        result = {
            "total_rows": 0,
            "imported_count": 0,
            "rejected_count": 0,
            "errors": ["Uploaded file must be a valid .csv file."],
        }
        return templates.TemplateResponse(
            request=request,
            name="import.html",
            context={
                "import_result": result,
            },
            status_code=400,
        )

    content_bytes = await csv_file.read()
    try:
        content_str = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content_str = content_bytes.decode("latin-1")

    result = import_csv_isolates(db, content_str)

    status_code = 400 if (result["errors"] and result["imported_count"] == 0) else 200
    return templates.TemplateResponse(
        request=request,
        name="import.html",
        context={
            "import_result": result,
        },
        status_code=status_code,
    )


@app.get("/export/csv")
def export_antibiogram_csv(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    specimen_type: Optional[str] = None,
    facility_ward: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Export current antibiogram matrix calculation as a downloadable CSV."""
    current_year = date.today().year
    s_date = (
        date.fromisoformat(start_date)
        if start_date
        else date(current_year, 1, 1)
    )
    e_date = (
        date.fromisoformat(end_date)
        if end_date
        else date(current_year, 12, 31)
    )

    data = get_antibiogram_matrix_data(
        db=db,
        start_date=s_date,
        end_date=e_date,
        specimen_type=specimen_type,
        facility_ward=facility_ward,
    )
    csv_str = generate_antibiogram_csv_content(data)

    filename = f"antibiogram_{s_date}_{e_date}.csv"
    return Response(
        content=csv_str,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/export/pdf")
def export_antibiogram_pdf_view(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    specimen_type: Optional[str] = None,
    facility_ward: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Export cumulative antibiogram matrix calculation as a downloadable PDF report."""
    current_year = date.today().year
    s_date = (
        date.fromisoformat(start_date)
        if start_date
        else date(current_year, 1, 1)
    )
    e_date = (
        date.fromisoformat(end_date)
        if end_date
        else date(current_year, 12, 31)
    )

    data = get_antibiogram_matrix_data(
        db=db,
        start_date=s_date,
        end_date=e_date,
        specimen_type=specimen_type,
        facility_ward=facility_ward,
    )
    pdf_bytes = generate_antibiogram_pdf(data)

    filename = f"antibiogram_{s_date}_{e_date}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/trends", response_class=HTMLResponse)
def trends_view(
    request: Request,
    organism_code: Optional[str] = None,
    antibiotic_code: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Quarterly trend view with automated resistance flag rule.
    Flags pairs when %S drops by >= 10 percentage points between consecutive quarters,
    only if both quarters meet the minimum-n rule (n >= 30).
    """
    data = get_trends_view_data(
        db=db,
        organism_code=organism_code,
        antibiotic_code=antibiotic_code,
    )
    return templates.TemplateResponse(
        request=request,
        name="trends.html",
        context=data,
    )


@app.get("/export/template.csv")
def download_csv_template(db: Session = Depends(get_db)):
    """Download documented sample CSV import template."""
    csv_str = generate_csv_template_content(db)
    return Response(
        content=csv_str,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="antibiogram_import_template.csv"'},
    )
