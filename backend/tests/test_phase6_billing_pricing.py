"""Phase 6 billing, price history, admission-day snapshot, and invoice idempotency tests."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.beds.models import Admission, Bed
from app.modules.billing.models import Bill, BillItem, Invoice, TariffItem, TariffPriceVersion


async def _create_patient_and_visit(client: AsyncClient, front_desk: dict, doctor: dict, phone: str):
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": phone, "full_name": "Phase6 Billing Patient", "gender": "male"},
        )
    ).json()
    slots = (
        await client.get(
            f"/api/v1/doctors/{doc_id}/slots?date={(date.today() + timedelta(days=2)).isoformat()}",
            headers=front_desk,
        )
    ).json()
    free_slot = next(s for s in slots if s["state"] == "free")
    book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": patient["id"], "doctor_id": doc_id, "slot_id": free_slot["id"]},
    )
    assert book.status_code == 201, book.text
    return patient, book.json()["visit"], doc_id


@pytest.mark.asyncio
async def test_price_history_admission_snapshot_and_transfer_rates(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Raising bed tariffs after admission leaves admitted patient on old rate; new admission gets new rate."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")

    # Seed bed tariffs
    gen_t = (
        await client.post(
            "/api/v1/tariffs",
            headers=admin,
            json={
                "code": "TAR-BED-GENERAL",
                "name": "General Bed",
                "item_type": "bed",
                "unit_price": "1500.00",
                "tax_percent": "0.00",
            },
        )
    ).json()
    icu_t = (
        await client.post(
            "/api/v1/tariffs",
            headers=admin,
            json={
                "code": "TAR-BED-ICU",
                "name": "ICU Bed",
                "item_type": "bed",
                "unit_price": "12000.00",
                "tax_percent": "0.00",
            },
        )
    ).json()

    # Past effective_from rejected with 400
    past_res = await client.post(
        f"/api/v1/tariffs/{gen_t['id']}/prices",
        headers=admin,
        json={
            "unit_price": "1600.00",
            "tax_percent": "0.00",
            "effective_from": (date.today() - timedelta(days=1)).isoformat(),
            "reason": "Invalid backdate",
        },
    )
    assert past_res.status_code == 400

    # Patient 1 admitted at old rates (general=1500, icu=12000)
    _, visit1, _ = await _create_patient_and_visit(client, front_desk, doctor, "+919866600001")
    adm1 = (
        await client.post(
            "/api/v1/admissions",
            headers=bed_mgr,
            json={"visit_id": visit1["id"], "requested_bed_type": "general"},
        )
    ).json()

    # Raise general to 2200 and ICU to 15000 effective today
    up_gen = await client.post(
        f"/api/v1/tariffs/{gen_t['id']}/prices",
        headers=admin,
        json={
            "unit_price": "2200.00",
            "tax_percent": "5.00",
            "effective_from": date.today().isoformat(),
            "reason": "Annual revision",
        },
    )
    assert up_gen.status_code == 201
    up_icu = await client.post(
        f"/api/v1/tariffs/{icu_t['id']}/prices",
        headers=admin,
        json={
            "unit_price": "15000.00",
            "tax_percent": "5.00",
            "effective_from": date.today().isoformat(),
            "reason": "Annual ICU revision",
        },
    )
    assert up_icu.status_code == 201

    # Price history preserves BOTH old and new versions
    hist = (await client.get(f"/api/v1/tariffs/{gen_t['id']}/prices", headers=admin)).json()
    assert len(hist) == 2

    # Check bed-rates view flags adm1 as open admission on old price
    rates = (await client.get("/api/v1/tariffs/bed-rates", headers=admin)).json()
    gen_overview = next(r for r in rates if r["bed_type"] == "general")
    assert any(a["admission_id"] == adm1["id"] for a in gen_overview["open_admissions_on_old_price"])

    # Check in adm1 to a general bed and transfer to an ICU bed
    beds = (await client.get("/api/v1/beds", headers=bed_mgr)).json()
    gen_bed = next(b for b in beds if b["bed_type"] == "general" and b["status"] == "available")
    icu_bed = next(b for b in beds if b["bed_type"] == "icu" and b["status"] == "available")

    ci1 = await client.post(
        f"/api/v1/beds/{gen_bed['id']}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm1["id"]},
    )
    assert ci1.status_code == 200

    tr1 = await client.post(
        "/api/v1/beds/transfer",
        headers=bed_mgr,
        json={"admission_id": adm1["id"], "target_bed_id": icu_bed["id"], "reason": "Escalation"},
    )
    assert tr1.status_code == 200

    # Both bed items on adm1 bill must use OLD snapshot rates (1500 and 12000)
    adm1_items = (
        await db_session.execute(
            select(BillItem).where(
                BillItem.visit_id == uuid.UUID(visit1["id"]),
                BillItem.source == "bed",
                BillItem.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    prices_used = sorted(Decimal(str(it.unit_price)) for it in adm1_items)
    assert prices_used == [Decimal("1500.00"), Decimal("12000.00")]

    # New admission adm2 gets NEW snapshot rates (2200 and 15000)
    _, visit2, _ = await _create_patient_and_visit(client, front_desk, doctor, "+919866600002")
    adm2 = (
        await client.post(
            "/api/v1/admissions",
            headers=bed_mgr,
            json={"visit_id": visit2["id"], "requested_bed_type": "general"},
        )
    ).json()
    assert Decimal(str(adm2["price_snapshot"]["bed_rates"]["general"]["unit_price"])) == Decimal("2200.00")
    assert Decimal(str(adm2["price_snapshot"]["bed_rates"]["icu"]["unit_price"])) == Decimal("15000.00")


@pytest.mark.asyncio
async def test_opd_single_invoice_idempotent_and_late_charge_supplementary(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Two OPD final invoice calls return the same invoice; late charge issues supplementary."""
    billing = await auth_headers_for("billing")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")

    patient, visit, _ = await _create_patient_and_visit(client, front_desk, doctor, "+919866600003")
    bill = Bill(
        bill_code=f"BILL-{uuid.uuid4().hex[:6].upper()}",
        visit_id=uuid.UUID(visit["id"]),
        patient_id=uuid.UUID(patient["id"]),
        status="open",
        subtotal=Decimal("500.00"),
        net_total=Decimal("500.00"),
        balance_due=Decimal("500.00"),
    )
    db_session.add(bill)
    await db_session.flush()
    db_session.add(
        BillItem(
            bill_id=bill.id,
            visit_id=uuid.UUID(visit["id"]),
            patient_id=uuid.UUID(patient["id"]),
            source="consult",
            description="OPD Consultation",
            quantity=Decimal("1.00"),
            unit_price=Decimal("500.00"),
            tax_percent=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("500.00"),
        )
    )
    await db_session.commit()

    i1 = await client.post(
        f"/api/v1/bills/{bill.id}/invoice",
        headers=billing,
        json={"invoice_type": "OPD", "finalize": True},
    )
    i2 = await client.post(
        f"/api/v1/bills/{bill.id}/invoice",
        headers=billing,
        json={"invoice_type": "OPD", "finalize": True},
    )
    assert i1.status_code == 201 and i2.status_code == 201
    assert i1.json()["id"] == i2.json()["id"]
    assert i1.json()["invoice_number"] == i2.json()["invoice_number"]

    # Record a late lab charge after finalization -> supplementary invoice for delta only
    db_session.add(
        BillItem(
            bill_id=bill.id,
            visit_id=uuid.UUID(visit["id"]),
            patient_id=uuid.UUID(patient["id"]),
            source="lab",
            description="Late CBC Report",
            quantity=Decimal("1.00"),
            unit_price=Decimal("300.00"),
            tax_percent=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("300.00"),
        )
    )
    bill_row = await db_session.get(Bill, bill.id)
    assert bill_row is not None
    bill_row.subtotal = Decimal("800.00")
    bill_row.net_total = Decimal("800.00")
    bill_row.balance_due = Decimal("800.00")
    await db_session.commit()

    supp = await client.post(
        f"/api/v1/bills/{bill.id}/invoice",
        headers=billing,
        json={"invoice_type": "supplementary", "finalize": True},
    )
    assert supp.status_code == 201
    assert supp.json()["invoice_type"] == "supplementary"
    assert Decimal(str(supp.json()["net_total"])) == Decimal("300.00")

    # Original OPD invoice untouched
    orig = await db_session.get(Invoice, uuid.UUID(i1.json()["id"]))
    assert orig is not None and orig.net_total == Decimal("500.00")


@pytest.mark.asyncio
async def test_ipd_invoice_blocked_before_discharge_and_created_on_discharge(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """IPD_final before discharge returns 409; billing preview works; discharge creates single IPD_final."""
    billing = await auth_headers_for("billing")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")

    _, visit, _ = await _create_patient_and_visit(client, front_desk, doctor, "+919866600004")
    adm = (
        await client.post(
            "/api/v1/admissions",
            headers=bed_mgr,
            json={"visit_id": visit["id"], "requested_bed_type": "general"},
        )
    ).json()
    beds = (await client.get("/api/v1/beds", headers=bed_mgr)).json()
    gen_bed = next(b for b in beds if b["bed_type"] == "general" and b["status"] == "available")
    await client.post(
        f"/api/v1/beds/{gen_bed['id']}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm["id"]},
    )

    # Preview works while admitted (not an invoice)
    prev = await client.get(f"/api/v1/admissions/{adm['id']}/billing-preview", headers=bed_mgr)
    assert prev.status_code == 200
    assert prev.json()["total_bed_days"] >= 1
    assert len(prev.json()["bed_segments"]) == 1

    # Trying to issue IPD_final before discharge -> 409
    bill = (
        await db_session.execute(select(Bill).where(Bill.visit_id == uuid.UUID(visit["id"])))
    ).scalar_one()
    blocked = await client.post(
        f"/api/v1/bills/{bill.id}/invoice",
        headers=billing,
        json={"invoice_type": "IPD_final", "finalize": True},
    )
    assert blocked.status_code == 409

    # Discharge creates exactly one IPD_final invoice
    dis = await client.post(
        f"/api/v1/admissions/{adm['id']}/discharge",
        headers=bed_mgr,
        json={"discharge_summary": "Stable", "skip_billing_clearance": True},
    )
    assert dis.status_code == 200

    invs = (
        await db_session.execute(
            select(Invoice).where(
                Invoice.bill_id == bill.id,
                Invoice.invoice_type == "IPD_final",
            )
        )
    ).scalars().all()
    assert len(invs) == 1


@pytest.mark.asyncio
async def test_cancelled_visit_bill_void_blocks_invoice(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Cancelled visit's void bill cannot be invoiced (409)."""
    billing = await auth_headers_for("billing")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")

    patient, visit, _ = await _create_patient_and_visit(client, front_desk, doctor, "+919866600005")
    bill = Bill(
        bill_code=f"BILL-{uuid.uuid4().hex[:6].upper()}",
        visit_id=uuid.UUID(visit["id"]),
        patient_id=uuid.UUID(patient["id"]),
        status="open",
        subtotal=Decimal("500.00"),
        net_total=Decimal("500.00"),
        balance_due=Decimal("500.00"),
    )
    db_session.add(bill)
    await db_session.commit()

    cancel_res = await client.post(
        f"/api/v1/visits/{visit['id']}/cancel",
        headers=front_desk,
        json={"reason": "Cancelled before visit"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["bill_status"] == "void"

    inv_res = await client.post(
        f"/api/v1/bills/{bill.id}/invoice",
        headers=billing,
        json={"invoice_type": "OPD", "finalize": True},
    )
    assert inv_res.status_code == 409
