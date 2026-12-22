"""M12 Radiology tests: modalities, slots, arrival safety checks, accession, flag-controlled images, AI measurements, verify & publish."""

from datetime import date

import pytest
from httpx import AsyncClient

from app.core.config import settings


@pytest.mark.asyncio
async def test_radiology_workflow_flag_and_rbac(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify full M12 radiology workflow, permissions, contrast allergy guard, storage flag, and publishing."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    rad_staff = await auth_headers_for("radiology_staff")
    radiologist = await auth_headers_for("radiologist")
    admin = await auth_headers_for("admin")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    # Modalities RBAC & seeding
    assert (await client.get("/api/v1/radiology/modalities", headers=housekeeping)).status_code == 403
    mods = await client.get("/api/v1/radiology/modalities", headers=rad_staff)
    assert mods.status_code == 200
    assert any(m["code"] == "CT" for m in mods.json())

    assert (
        await client.post(
            "/api/v1/radiology/modalities",
            headers=rad_staff,
            json={"code": "ECHO", "name": "2D Echo", "price": "1500.00"},
        )
    ).status_code == 403
    upsert_mod = await client.post(
        "/api/v1/radiology/modalities",
        headers=admin,
        json={"code": "DEXA", "name": "DEXA Bone Scan", "price": "1600.00"},
    )
    assert upsert_mod.status_code == 201

    # Register patient and walk-in visit
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919822200022", "full_name": "Kiran Imaging", "gender": "female", "age": 38},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]

    # Order radiology study (doctor only)
    assert (
        await client.post(
            "/api/v1/radiology/orders",
            headers=rad_staff,
            json={"visit_id": visit["id"], "modality_code": "CT", "study_name": "CT Brain Plain"},
        )
    ).status_code == 403
    order = (
        await client.post(
            "/api/v1/radiology/orders",
            headers=doctor,
            json={
                "visit_id": visit["id"],
                "modality_code": "CT",
                "study_name": "CT Brain",
                "priority": "STAT",
            },
        )
    ).json()
    assert order["order_code"].startswith("RAD-")
    assert order["status"] == "ordered"

    # Modality slots & scheduling
    today_str = date.today().isoformat()
    slots = (await client.get(f"/api/v1/radiology/slots?modality=CT&slot_date={today_str}", headers=rad_staff)).json()
    assert len(slots) > 0
    chosen_slot = slots[0]["slot_time"]

    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/schedule",
            headers=housekeeping,
            json={"scheduled_date": today_str, "slot_time": chosen_slot},
        )
    ).status_code == 403
    sched = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/schedule",
        headers=rad_staff,
        json={"scheduled_date": today_str, "slot_time": chosen_slot},
    )
    assert sched.status_code == 200
    assert sched.json()["status"] == "scheduled"

    # Arrival safety checklist: incomplete or contrast allergy blocked
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/arrival-check",
            headers=rad_staff,
            json={
                "identity_verified": True,
                "contrast_required": True,
                "allergy_checked": True,
                "has_contrast_allergy": True,
                "pregnancy_screened": True,
            },
        )
    ).status_code == 400

    # Complete scan fails before arrival check passes
    assert (
        await client.post(f"/api/v1/radiology/orders/{order['id']}/scan", headers=rad_staff)
    ).status_code == 409

    # Pass arrival check & complete scan -> Accession ID assigned
    arrived = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/arrival-check",
        headers=rad_staff,
        json={
            "identity_verified": True,
            "contrast_required": False,
            "allergy_checked": True,
            "pregnancy_screened": True,
        },
    )
    assert arrived.status_code == 200
    assert arrived.json()["status"] == "arrived"

    scanned = await client.post(f"/api/v1/radiology/orders/{order['id']}/scan", headers=rad_staff)
    assert scanned.status_code == 200
    assert scanned.json()["accession_id"] == f"ACC-{order['order_code']}"
    assert scanned.json()["status"] == "scanned"

    # Flag-controlled image upload
    valid_dicom = (b"\x00" * 128) + b"DICM" + b"STUDY1"
    prev_flag = settings.FEATURE_RADIOLOGY_IMAGE_UPLOAD
    try:
        settings.FEATURE_RADIOLOGY_IMAGE_UPLOAD = False
        disabled_up = await client.post(
            f"/api/v1/radiology/orders/{order['id']}/images",
            headers=rad_staff,
            files={"file": ("slice1.dcm", valid_dicom, "application/dicom")},
        )
        assert disabled_up.status_code == 403

        settings.FEATURE_RADIOLOGY_IMAGE_UPLOAD = True
        enabled_up = await client.post(
            f"/api/v1/radiology/orders/{order['id']}/images",
            headers=rad_staff,
            files={"file": ("slice1.dcm", valid_dicom, "application/dicom")},
        )
        assert enabled_up.status_code == 200
        assert len(enabled_up.json()["image_refs"]) == 1
    finally:
        settings.FEATURE_RADIOLOGY_IMAGE_UPLOAD = prev_flag

    # Draft report with urgent bleed keyword -> AI measurement assist + instant urgent alert
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/report-draft",
            headers=housekeeping,
            json={"draft_text": "Normal study"},
        )
    ).status_code == 403
    draft = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/report-draft",
        headers=rad_staff,
        json={
            "draft_text": "Small subdural bleed noted over left parietal convexity",
            "urgent_finding": True,
            "urgent_notes": "Acute subdural bleed",
        },
    )
    assert draft.status_code == 200
    rep = draft.json()["report"]
    assert rep["ai_model_version"] == "rad-assist-v1"
    assert rep["ai_measurements"]["midline_shift_mm"] == 5.2
    assert rep["urgent_finding"] is True

    # Doctor gets urgent unverified alert
    doc_notifs = (await client.get("/api/v1/notifications", headers=doctor)).json()
    assert any("UNVERIFIED URGENT" in n["title"] or "bleed" in n["body"].lower() for n in doc_notifs)

    # Verification: radiology_staff denied, radiologist allowed
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/verify",
            headers=rad_staff,
            json={"action": "approve"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/radiology/orders/{order['id']}/publish",
            headers=radiologist,
        )
    ).status_code == 409

    verified = await client.post(
        f"/api/v1/radiology/orders/{order['id']}/verify",
        headers=radiologist,
        json={
            "action": "edit_approve",
            "edited_report_text": "Verified: Left parietal subdural hematoma 5mm; neurosurgery alerted.",
        },
    )
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"

    # Patient sees nothing before publish
    pat_before = (await client.get("/api/v1/radiology/orders", headers=patient_headers)).json()
    assert all(o["id"] != order["id"] for o in pat_before)

    # Radiologist publishes report
    assert (
        await client.post(f"/api/v1/radiology/orders/{order['id']}/publish", headers=rad_staff)
    ).status_code == 403
    pub = await client.post(f"/api/v1/radiology/orders/{order['id']}/publish", headers=radiologist)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"

    # Billing charge recorded
    bills = (await client.get(f"/api/v1/bills?visit_id={visit['id']}", headers=front_desk)).json()
    detail = (await client.get(f"/api/v1/bills/{bills[0]['id']}", headers=front_desk)).json()
    assert any(item["source"] == "radiology" for item in detail["items"])
