"""Tests for Phase 1.7 (BUG-010: patient search privacy) and Phase 1.8 (BUG-013: upload hardening)."""

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditLog
from app.core.config import settings
from app.core.storage import LocalStorageService


@pytest.mark.asyncio
async def test_bug010_patient_search_min_chars_pagination_audit_and_minimisation(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify BUG-010: >=3 char filter, pagination + X-Total-Count, search audit, and role minimisation."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    nurse = await auth_headers_for("opd_nurse")
    lab_staff = await auth_headers_for("lab_staff")
    radiologist = await auth_headers_for("radiologist")
    billing = await auth_headers_for("billing")
    bed_manager = await auth_headers_for("bed_manager")
    pharmacist = await auth_headers_for("pharmacist")
    housekeeping = await auth_headers_for("housekeeping")
    patient_headers = await auth_headers_for("patient")

    created_ids: list[str] = []
    first_code = ""
    for idx in range(3):
        res = await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={
                "phone": f"+91985550000{idx}",
                "full_name": f"Sharma Privacy {idx}",
                "gender": "male",
                "address": "123 Private Street, Ahmedabad",
                "emergency_contact": "Spouse +919800000001",
                "allergies": [{"substance": "Penicillin", "severity": "severe"}],
                "chronic_conditions": ["Asthma"],
                "current_medicines": [{"name": "Salbutamol"}],
                "background_notes": "Confidential clinical note",
            },
        )
        assert res.status_code == 201, res.text
        body = res.json()
        created_ids.append(body["id"])
        if idx == 0:
            first_code = body["patient_code"]

    # Unauthorized role gets 403 even without query filters
    assert (await client.get("/api/v1/patients", headers=housekeeping)).status_code == 403

    # Missing or <3-character query rejected with 422 for staff
    assert (await client.get("/api/v1/patients", headers=doctor)).status_code == 422
    assert (await client.get("/api/v1/patients?q=Sh", headers=doctor)).status_code == 422
    assert (await client.get("/api/v1/patients?name=ab", headers=front_desk)).status_code == 422

    # Pagination + X-Total-Count + full clinical DTO for doctor/nurse/front_desk
    page1 = await client.get("/api/v1/patients?q=Sharma&limit=2&offset=0", headers=doctor)
    assert page1.status_code == 200, page1.text
    assert int(page1.headers["X-Total-Count"]) == 3
    p1_items = page1.json()
    assert len(p1_items) == 2
    assert p1_items[0]["allergies"] == [{"substance": "Penicillin", "reaction": None, "severity": "severe"}]
    assert p1_items[0]["chronic_conditions"] == ["Asthma"]
    assert p1_items[0]["address"] == "123 Private Street, Ahmedabad"

    page2 = await client.get("/api/v1/patients?q=Sharma&limit=2&offset=2", headers=nurse)
    assert page2.status_code == 200
    assert int(page2.headers["X-Total-Count"]) == 3
    assert len(page2.json()) == 1
    assert "allergies" in page2.json()[0]

    # Audit log recorded for patient search
    search_audits = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "search",
                AuditLog.entity_type == "patient",
            )
        )
    ).scalars().all()
    assert len(search_audits) >= 2
    assert search_audits[-1].after_data["result_count"] >= 1
    assert "query_hash" in search_audits[-1].after_data

    # Non-clinical support roles receive PatientSummary (no clinical history/address/emergency_contact)
    minimised_fields = {
        "allergies",
        "chronic_conditions",
        "current_medicines",
        "background_notes",
        "address",
        "emergency_contact",
    }
    for role_headers in (lab_staff, radiologist, billing, bed_manager, pharmacist):
        search_min = await client.get("/api/v1/patients?q=Sharma", headers=role_headers)
        assert search_min.status_code == 200
        item = search_min.json()[0]
        assert item["patient_code"] == first_code
        assert item["full_name"].startswith("Sharma Privacy")
        for forbidden_key in minimised_fields:
            assert forbidden_key not in item

        single_min = await client.get(f"/api/v1/patients/{created_ids[0]}", headers=role_headers)
        assert single_min.status_code == 200
        for forbidden_key in minimised_fields:
            assert forbidden_key not in single_min.json()

    # Claimed patient can read own full record even without query filters
    await claim_patient_for(patient_headers, first_code, "+919855500000")
    own_list = await client.get("/api/v1/patients", headers=patient_headers)
    assert own_list.status_code == 200
    assert len(own_list.json()) == 1
    assert "allergies" in own_list.json()[0]


@pytest.mark.asyncio
async def test_bug013_radiology_upload_hardening_and_path_safety(
    client: AsyncClient,
    auth_headers_for,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify BUG-013: storage is_relative_to check, RBAC 403, 413 size limit, 415 magic bytes, UUID keys."""
    # Path traversal safety in LocalStorageService
    storage = LocalStorageService(base_dir=str(tmp_path / "uploads"))
    with pytest.raises(ValueError):
        storage.save_bytes("../uploads_evil/hack.txt", b"bad")
    with pytest.raises(FileNotFoundError):
        storage.get_bytes("../../etc/passwd")

    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    rad_staff = await auth_headers_for("radiology_staff")
    housekeeping = await auth_headers_for("housekeeping")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855511122", "full_name": "Upload Test Patient", "gender": "female"},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    order = (
        await client.post(
            "/api/v1/radiology/orders",
            headers=doctor,
            json={"visit_id": visit["id"], "modality_code": "CT", "study_name": "CT Chest"},
        )
    ).json()

    valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    valid_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    valid_pdf = b"%PDF-1.4\n%..."

    monkeypatch.setattr(settings, "FEATURE_RADIOLOGY_IMAGE_UPLOAD", True)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path / "rad_store"))

    # Permission denied
    denied = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/images",
        headers=housekeeping,
        files={"file": ("scan.png", valid_png, "image/png")},
    )
    assert denied.status_code == 403

    # Reject wrong magic bytes even when filename & client Content-Type spoof JPEG/DICOM
    bad_magic = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/images",
        headers=rad_staff,
        files={"file": ("fake.dcm", b"<html><script>alert(1)</script></html>", "image/jpeg")},
    )
    assert bad_magic.status_code == 415

    # Reject oversized payload with 413
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 2048)
    oversize = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/images",
        headers=rad_staff,
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + (b"A" * 3000), "image/png")},
    )
    assert oversize.status_code == 413

    # Valid PNG with spoofed Content-Type & traversal filename -> sanitized UUID .png key and detected mime
    ok_png = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/images",
        headers=rad_staff,
        files={"file": ("../../etc/passwd.exe", valid_png, "text/plain")},
    )
    assert ok_png.status_code == 200, ok_png.text
    ref = ok_png.json()["image_refs"][-1]
    assert ref["content_type"] == "image/png"
    assert ref["uri"].startswith(f"local://radiology/{order['order_code']}/")
    assert ref["uri"].endswith(".png")
    assert ".." not in ref["uri"]
    assert ref["filename"] == "passwd.exe"

    # Valid JPEG and PDF also accepted by magic bytes
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/images",
            headers=rad_staff,
            files={"file": ("slice.jpg", valid_jpeg, "application/octet-stream")},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/images",
            headers=rad_staff,
            files={"file": ("scan_sheet.pdf", valid_pdf, "application/octet-stream")},
        )
    ).status_code == 200
