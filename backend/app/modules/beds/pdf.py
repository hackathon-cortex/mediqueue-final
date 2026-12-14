"""Discharge summary PDF generator using ReportLab."""

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def generate_discharge_summary_pdf(
    *,
    admission_code: str,
    patient_code: str,
    patient_name: str,
    diagnosis: str,
    discharge_summary: str,
    follow_up_instructions: str,
    admitted_at: str,
    discharged_at: str,
) -> bytes:
    """Render an inpatient Discharge Summary PDF document."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 790
    c.setFont("Helvetica-Bold", 15)
    c.drawString(48, y, "Roshan Multispeciality Hospital — Discharge Summary")
    y -= 24
    c.setFont("Helvetica", 10)
    c.drawString(48, y, f"Admission ID: {admission_code}    Patient ID: {patient_code}")
    y -= 16
    c.drawString(48, y, f"Patient Name: {patient_name}")
    y -= 16
    c.drawString(48, y, f"Admitted: {admitted_at}    Discharged: {discharged_at}")
    y -= 26
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48, y, "Diagnosis:")
    y -= 15
    c.setFont("Helvetica", 10)
    c.drawString(48, y, diagnosis[:100])
    y -= 24
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48, y, "Clinical Course & Summary:")
    y -= 15
    c.setFont("Helvetica", 10)
    for line in (discharge_summary or "").splitlines()[:15]:
        c.drawString(48, y, line[:100])
        y -= 14
    y -= 12
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48, y, "Follow-up & Discharge Medications:")
    y -= 15
    c.setFont("Helvetica", 10)
    for line in (follow_up_instructions or "Follow up in OPD as scheduled.").splitlines()[:8]:
        c.drawString(48, y, line[:100])
        y -= 14
    c.showPage()
    c.save()
    return buf.getvalue()
