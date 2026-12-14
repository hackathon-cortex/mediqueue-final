"""ReportLab PDF invoice generator."""

from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def generate_invoice_pdf_bytes(
    *,
    invoice_number: str,
    invoice_type: str,
    bill_code: str,
    patient_name: str,
    patient_code: str,
    issued_at_str: str,
    items: list[dict[str, Any]],
    subtotal: str,
    tax_total: str,
    discount_total: str,
    net_total: str,
    paid_total: str,
    balance_due: str,
) -> bytes:
    """Render an immutable hospital invoice PDF."""
    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    y = height - 50
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(45, y, "Roshan Multispeciality Hospital")
    y -= 20
    pdf.setFont("Helvetica", 10)
    pdf.drawString(45, y, f"Invoice: {invoice_number} ({invoice_type})   |   Bill: {bill_code}")
    y -= 16
    pdf.drawString(45, y, f"Patient: {patient_name} ({patient_code})   |   Issued: {issued_at_str}")
    y -= 20
    pdf.line(45, y, width - 45, y)
    y -= 18

    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(45, y, "Description")
    pdf.drawRightString(340, y, "Qty")
    pdf.drawRightString(420, y, "Rate")
    pdf.drawRightString(480, y, "Tax")
    pdf.drawRightString(width - 45, y, "Total")
    y -= 14
    pdf.setFont("Helvetica", 9)

    for item in items:
        if y < 110:
            pdf.showPage()
            y = height - 50
            pdf.setFont("Helvetica", 9)
        pdf.drawString(45, y, str(item["description"])[:45])
        pdf.drawRightString(340, y, str(item["quantity"]))
        pdf.drawRightString(420, y, str(item["unit_price"]))
        pdf.drawRightString(480, y, str(item["tax_amount"]))
        pdf.drawRightString(width - 45, y, str(item["line_total"]))
        y -= 14

    y -= 10
    pdf.line(45, y, width - 45, y)
    y -= 16
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawRightString(width - 45, y, f"Subtotal: INR {subtotal}")
    y -= 15
    pdf.drawRightString(width - 45, y, f"Tax: INR {tax_total}")
    y -= 15
    pdf.drawRightString(width - 45, y, f"Discount: INR {discount_total}")
    y -= 15
    pdf.drawRightString(width - 45, y, f"Net Total: INR {net_total}")
    y -= 15
    pdf.drawRightString(width - 45, y, f"Paid: INR {paid_total}   |   Balance: INR {balance_due}")

    pdf.showPage()
    pdf.save()
    return buf.getvalue()
