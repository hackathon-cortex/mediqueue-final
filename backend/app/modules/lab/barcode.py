"""Sample barcode label PDF generator using ReportLab Code128."""

from io import BytesIO

from reportlab.graphics.barcode import code128
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


def generate_sample_barcode_pdf(
    *,
    patient_code: str,
    patient_name: str,
    order_code: str,
    sample_id: str,
    priority: str,
) -> bytes:
    """Generate a printable sample barcode label PDF carrying Patient ID, Order ID, and Sample ID."""
    buf = BytesIO()
    width, height = 100 * mm, 55 * mm
    pdf = canvas.Canvas(buf, pagesize=(width, height))

    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(8 * mm, height - 10 * mm, "Roshan Multispeciality Hospital - LAB")
    pdf.setFont("Helvetica", 8)
    pdf.drawString(8 * mm, height - 16 * mm, f"Patient: {patient_name[:22]} ({patient_code})")
    pdf.drawString(8 * mm, height - 22 * mm, f"Order: {order_code}  |  Priority: {priority.upper()}")
    pdf.drawString(8 * mm, height - 28 * mm, f"Sample ID: {sample_id}")

    barcode = code128.Code128(sample_id, barHeight=12 * mm, barWidth=0.35 * mm)
    barcode.drawOn(pdf, 8 * mm, 6 * mm)

    pdf.showPage()
    pdf.save()
    return buf.getvalue()
