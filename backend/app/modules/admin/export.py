"""PDF (ReportLab) and Excel (openpyxl) export utilities for admin analytics dashboards."""

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def export_analytics_pdf(dashboard: str, data: dict[str, Any]) -> bytes:
    """Render an analytics dashboard summary as a downloadable PDF."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 790
    c.setFont("Helvetica-Bold", 14)
    c.drawString(48, y, f"Roshan Multispeciality Hospital — {dashboard.upper()} Report")
    y -= 26
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48, y, "Key Metrics")
    y -= 16
    c.setFont("Helvetica", 10)
    for k, v in (data.get("kpis") or {}).items():
        c.drawString(56, y, f"{k}: {v}")
        y -= 14
        if y < 80:
            c.showPage()
            y = 780

    y -= 10
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48, y, "Series Breakdown")
    y -= 16
    c.setFont("Helvetica", 10)
    for row in (data.get("series") or [])[:30]:
        c.drawString(56, y, str(row)[:95])
        y -= 14
        if y < 80:
            c.showPage()
            y = 780
    c.showPage()
    c.save()
    return buf.getvalue()


def export_analytics_excel(dashboard: str, data: dict[str, Any]) -> bytes:
    """Render an analytics dashboard summary as an Excel (.xlsx) workbook."""
    wb = Workbook()
    ws = wb.active
    ws.title = dashboard[:28]
    ws.append(["KPI Metric", "Value"])
    for k, v in (data.get("kpis") or {}).items():
        ws.append([str(k), str(v)])
    ws.append([])
    series = data.get("series") or []
    if series and isinstance(series[0], dict):
        headers = list(series[0].keys())
        ws.append(headers)
        for row in series:
            ws.append([row.get(h, "") for h in headers])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
