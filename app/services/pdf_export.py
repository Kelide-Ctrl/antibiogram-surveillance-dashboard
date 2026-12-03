"""
PDF export service for Cumulative Antibiogram reports using ReportLab.
"""

import io
from datetime import date
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.antibiogram.calc import AntibiogramMatrix
from app.models import Antibiotic, Organism


def generate_antibiogram_pdf(data: dict[str, Any]) -> bytes:
    """
    Generate a formatted clinical antibiogram PDF document.
    Outputs binary PDF data in landscape orientation.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )

    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )

    notice_style = ParagraphStyle(
        "Notice",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#b45309"),
        backColor=colors.HexColor("#fef3c7"),
        borderColor=colors.HexColor("#fde68a"),
        borderWidth=1,
        borderPadding=4,
        spaceAfter=10,
    )

    footer_style = ParagraphStyle(
        "FooterText",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        textColor=colors.HexColor("#64748b"),
        spaceBefore=10,
    )

    cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        alignment=1,  # Center
    )

    cell_bold_style = ParagraphStyle(
        "TableCellBold",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        fontName="Helvetica-Bold",
        alignment=1,  # Center
    )

    header_cell_style = ParagraphStyle(
        "HeaderCell",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        fontName="Helvetica-Bold",
        alignment=1,
        textColor=colors.HexColor("#0f172a"),
    )

    org_cell_style = ParagraphStyle(
        "OrgCell",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        alignment=0,  # Left
    )

    elements = []

    # Title & Metadata
    elements.append(Paragraph("Cumulative Antibiogram Surveillance Report", title_style))

    filters = data.get("filters", {})
    start_str = filters.get("start_date") or str(date.today().year)
    end_str = filters.get("end_date") or str(date.today().year)
    ward_str = filters.get("facility_ward") or "All Wards"
    spec_str = filters.get("specimen_type") or "All Specimens"

    sub_text = (
        f"<b>Analysis Window:</b> {start_str} to {end_str} &nbsp;|&nbsp; "
        f"<b>Facility/Ward:</b> {ward_str} &nbsp;|&nbsp; "
        f"<b>Specimen:</b> {spec_str} &nbsp;|&nbsp; "
        f"<b>First-Isolate Deduplicated Count:</b> {data.get('total_deduped_isolates', 0)}"
    )
    elements.append(Paragraph(sub_text, subtitle_style))

    # Privacy & Synthetic Data Banner
    notice_text = (
        "<b>SYNTHETIC DATA ONLY:</b> Prototype demonstration tool. "
        "Not for real patient data. A real deployment requires a Nigeria Data Protection Act 2023 "
        "review, authentication and a security review. "
        "CLSI M39 unverified rules applied. No clinical breakpoint interpretation performed."
    )
    elements.append(Paragraph(notice_text, notice_style))

    # Grid Construction
    matrix: AntibiogramMatrix = data["matrix"]
    antibiotics: list[Antibiotic] = data["antibiotics"]
    organisms: list[Organism] = data["organisms"]

    # Table Header
    header_row = [
        Paragraph("<b>Organism / Pathogen</b>", org_cell_style),
        Paragraph("<b>Dedup n</b>", cell_bold_style),
    ]
    for abx in antibiotics:
        header_row.append(Paragraph(f"<b>{abx.code}</b>", header_cell_style))

    table_data = [header_row]

    for org in organisms:
        row = [
            Paragraph(f"<b>{org.code}</b> <i>{org.name}</i>", org_cell_style),
            Paragraph(str(matrix.organism_counts.get(org.code, 0)), cell_bold_style),
        ]
        for abx in antibiotics:
            cell = matrix.cells.get((org.code, abx.code))
            if cell and cell.n > 0:
                if cell.is_sufficient:
                    text = f"<b>{cell.display}</b><br/>(n={cell.n})"
                else:
                    text = f"<font color='#64748b'>insuff. n</font><br/>(n={cell.n})"
            else:
                text = "<font color='#94a3b8'>-</font>"
            row.append(Paragraph(text, cell_style))
        table_data.append(row)

    # Column widths calculation
    # Total available width in landscape letter = 792 - 72 = 720 points
    num_abx = len(antibiotics)
    org_width = 130
    n_width = 40
    abx_width = max(38, (720 - org_width - n_width) / max(1, num_abx))

    col_widths = [org_width, n_width] + [abx_width] * num_abx

    pdf_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    pdf_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(pdf_table)

    # Footer Explanations
    elements.append(Spacer(1, 10))
    footer_text = (
        "<b>Interpretation Notes:</b> %S = S / (S + I + R) * 100. "
        "Intermediate ('I') is excluded from %S. "
        "CLSI M39 unverified rules: %S is reported only when n >= 30; "
        "otherwise reported as 'insufficient n'. First isolate per patient per period included. "
        "Report generated by Open-Source Antibiogram Surveillance Tool (Synthetic Data Demo)."
    )
    elements.append(Paragraph(footer_text, footer_style))

    doc.build(elements)
    return buffer.getvalue()
