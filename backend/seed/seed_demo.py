"""Idempotent comprehensive demo seeder: 14 roles, doctors + rosters, 50 patients, medicines, beds, tests, tariffs."""

import asyncio
from datetime import date, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal
from app.core.deps import CurrentUser
from app.modules.beds.service import ensure_default_beds
from app.modules.billing.schemas import TariffItemCreate
from app.modules.billing.service import list_tariffs, upsert_tariff_item
from app.modules.clinical.service import get_vital_thresholds
from app.modules.icu.service import ensure_icu_thresholds
from app.modules.lab.service import ensure_default_lab_catalog
from app.modules.patients.schemas import PatientCreate
from app.modules.patients.service import register_patient, search_patients
from app.modules.pharmacy.schemas import (
    MedicineCreate,
    PurchaseOrderCreate,
    PurchaseOrderItemInput,
    PurchaseOrderReceiveItem,
    PurchaseOrderReceiveRequest,
)
from app.modules.pharmacy.service import (
    create_purchase_order,
    get_inventory_stock,
    receive_purchase_order,
    upsert_medicine,
)
from app.modules.radiology.service import ensure_default_modalities
from app.modules.scheduling.schemas import DoctorProfileUpsert, DoctorRosterCreate
from app.modules.scheduling.service import add_doctor_roster, upsert_doctor_profile
from app.modules.staff.schemas import StaffCreate
from app.modules.staff.service import create_staff_member, list_doctors_dto
from seed.seed_core import DEV_DEFAULT_PASSWORD, seed_core_data

DEMO_FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Ananya", "Diya", "Saanvi", "Aadhya", "Kiara", "Pari", "Myra", "Navya", "Riya", "Meera",
    "Rohan", "Karan", "Nikhil", "Siddharth", "Rajesh", "Suresh", "Mahesh", "Ramesh", "Prakash", "Dinesh",
    "Kavita", "Sunita", "Priya", "Neha", "Pooja", "Swati", "Shreya", "Komal", "Nisha", "Bhavna",
    "Harsh", "Dev", "Yash", "Manav", "Parth", "Kiran", "Gaurav", "Nitin", "Deepak", "Tarun",
]

DEMO_LAST_NAMES = [
    "Patel", "Shah", "Desai", "Mehta", "Sharma", "Verma", "Joshi", "Trivedi", "Rathod", "Solanki",
]

DEMO_MEDICINES = [
    ("MED-PARA500", "Paracetamol 500mg", "Paracetamol", "tablet", "4.00", 100, 4000, []),
    ("MED-AMOX500", "Amoxicillin 500mg", "Amoxicillin", "capsule", "14.00", 40, 1500, ["penicillin"]),
    ("MED-AZI500", "Azithromycin 500mg", "Azithromycin", "tablet", "22.00", 30, 500, ["macrolide"]),
    ("MED-ASP75", "Aspirin 75mg", "Aspirin", "tablet", "5.00", 50, 300, ["nsaid"]),
    ("MED-MET500", "Metformin 500mg", "Metformin", "tablet", "6.50", 60, 2000, []),
    ("MED-AML5", "Amlodipine 5mg", "Amlodipine", "tablet", "7.00", 50, 10, []),
    ("MED-PAN40", "Pantoprazole 40mg", "Pantoprazole", "tablet", "11.00", 50, 80, []),
    ("MED-ATOR10", "Atorvastatin 10mg", "Atorvastatin", "tablet", "13.00", 40, 80, []),
    ("MED-OND4", "Ondansetron 4mg Inj", "Ondansetron", "injection", "32.00", 25, 24, []),
    ("MED-SALB", "Salbutamol Nebulizer Respule", "Salbutamol", "consumable", "28.00", 30, 20, []),
]


async def seed_demo_data(db: AsyncSession) -> dict[str, int]:
    """Idempotently seed doctors + rosters, 50 patients, medicines + stock, beds, tests, and tariffs."""
    await seed_core_data(db)

    from app.modules.auth.models import UserAccount

    admin_user = (
        await db.execute(select(UserAccount).where(UserAccount.username == "admin@roshanhospital.in"))
    ).scalar_one()
    sys_admin = CurrentUser(
        id=admin_user.id,
        username=admin_user.username,
        role="admin",
        admin_level="super_admin",
        staff_id=admin_user.staff_id,
        patient_id=None,
        permissions=frozenset(),
    )

    # 1. Baseline system catalogs
    existing_tariffs = await list_tariffs(db)
    if not existing_tariffs:
        for t_code, t_name, t_type, t_price, t_tax, t_disc, t_imp in [
            ("TAR-OPD-GEN", "General OPD Consultation", "consult", "500.00", "0.00", True, False),
            ("TAR-OPD-SPC", "Specialist OPD Consultation", "consult", "700.00", "0.00", True, False),
            ("TAR-LAB-RFT", "Renal Function Test", "lab", "450.00", "0.00", True, False),
            ("TAR-RAD-CT", "CT Brain Scan", "radiology", "2800.00", "0.00", True, False),
            ("TAR-STENT", "Coronary Implant Stent", "procedure", "45000.00", "5.00", False, True),
        ]:
            await upsert_tariff_item(
                db,
                payload=TariffItemCreate(
                    code=t_code,
                    name=t_name,
                    item_type=t_type,
                    unit_price=Decimal(t_price),
                    tax_percent=Decimal(t_tax),
                    discount_allowed=t_disc,
                    is_implant=t_imp,
                ),
                actor=sys_admin,
                ip_address="seed_demo",
            )
    await get_vital_thresholds(db)
    await ensure_icu_thresholds(db)
    await ensure_default_lab_catalog(db)
    await ensure_default_modalities(db)
    await ensure_default_beds(db)
    await db.commit()

    # 2. Additional doctors across specialties + weekly rosters
    extra_doctors = [
        ("Dr. Priya Mehta", "Cardiology", "Interventional Cardiology", "+919800001001", "priya.cardio@roshanhospital.in"),
        ("Dr. Arjun Desai", "Orthopedics", "Joint Replacement", "+919800001002", "arjun.ortho@roshanhospital.in"),
        ("Dr. Kavita Shah", "Pediatrics", "Neonatology", "+919800001003", "kavita.peds@roshanhospital.in"),
    ]
    existing_docs = await list_doctors_dto(db)
    existing_emails = {d.email for d in existing_docs if d.email}
    for name, dept, spec, phone, email in extra_doctors:
        if email not in existing_emails:
            await create_staff_member(
                db,
                payload=StaffCreate(
                    full_name=name,
                    role_name="doctor",
                    department=dept,
                    specialization=spec,
                    phone=phone,
                    email=email,
                    username=email,
                    password=DEV_DEFAULT_PASSWORD,
                ),
                actor=sys_admin,
                ip_address="seed_demo",
            )

    all_docs = await list_doctors_dto(db)
    for idx, doc in enumerate(all_docs):
        fee = Decimal("700.00") if idx > 0 else Decimal("500.00")
        await upsert_doctor_profile(
            db,
            doctor_id=doc.id,
            payload=DoctorProfileUpsert(
                specialty=doc.specialization or "General Medicine",
                department=doc.department,
                consultation_fee=fee,
                slot_duration_minutes=15,
                duty_status="on_duty",
                assignment_type="opd",
            ),
            actor=sys_admin,
            ip_address="seed_demo",
        )
        # Ensure rosters Mon-Sat
        from app.modules.scheduling.models import DoctorRoster

        existing_rosters = (
            await db.execute(
                select(DoctorRoster).where(
                    DoctorRoster.doctor_id == doc.id,
                    DoctorRoster.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        if not existing_rosters:
            for dow in range(6):
                await add_doctor_roster(
                    db,
                    doctor_id=doc.id,
                    payload=DoctorRosterCreate(
                        day_of_week=dow,
                        shift="morning",
                        start_time=time(9, 0),
                        end_time=time(13, 0),
                        assignment="opd",
                        is_on_call=(idx % 2 == 0 and dow == 5),
                    ),
                    actor=sys_admin,
                    ip_address="seed_demo",
                )

    # 3. 50 Patients
    existing_pats = await search_patients(db, actor=sys_admin)
    existing_phones = {p.phone for p in existing_pats}
    created_patients = 0
    for i in range(1, 51):
        phone = f"+9199000000{i:02d}"
        if phone in existing_phones:
            continue
        full_name = f"{DEMO_FIRST_NAMES[i - 1]} {DEMO_LAST_NAMES[(i - 1) % len(DEMO_LAST_NAMES)]}"
        allergies = [{"substance": "Penicillin", "severity": "moderate"}] if i % 7 == 0 else []
        chronics = ["Type 2 Diabetes"] if i % 5 == 0 else []
        meds = [{"name": "Metformin", "dose": "500mg"}] if i % 5 == 0 else []
        await register_patient(
            db,
            payload=PatientCreate(
                phone=phone,
                full_name=full_name,
                gender="female" if 10 <= i < 20 or 30 <= i < 40 else "male",
                age=22 + (i % 55),
                address=f"{i} Ashram Road, Ahmedabad",
                blood_group=["A+", "B+", "O+", "AB+"][i % 4],
                allergies=allergies,
                chronic_conditions=chronics,
                current_medicines=meds,
            ),
            actor=sys_admin,
            ip_address="seed_demo",
        )
        created_patients += 1

    # 4. Medicines + FEFO Stock Batches
    existing_stock = await get_inventory_stock(db)
    existing_codes = {s.medicine.code for s in existing_stock}
    created_meds = 0
    po_items: list[PurchaseOrderItemInput] = []
    grn_items: list[PurchaseOrderReceiveItem] = []
    exp_date = date.today() + timedelta(days=365)

    for code, name, generic, cat, price, reorder, max_mg, tags in DEMO_MEDICINES:
        if code in existing_codes:
            continue
        med = await upsert_medicine(
            db,
            payload=MedicineCreate(
                code=code,
                name=name,
                generic_name=generic,
                category=cat,
                unit_price=Decimal(price),
                tax_percent=Decimal("5.00"),
                reorder_level=reorder,
                max_daily_dose_mg=max_mg,
                allergen_tags=tags,
            ),
            actor=sys_admin,
            ip_address="seed_demo",
        )
        po_items.append(
            PurchaseOrderItemInput(medicine_id=med.id, quantity=200, unit_cost=Decimal(price) * Decimal("0.6"))
        )
        grn_items.append(
            PurchaseOrderReceiveItem(
                medicine_id=med.id,
                batch_number=f"B-{code}",
                expiry_date=exp_date,
                quantity=200,
                cost_price=Decimal(price) * Decimal("0.6"),
            )
        )
        created_meds += 1

    if po_items:
        po = await create_purchase_order(
            db,
            payload=PurchaseOrderCreate(supplier_name="Gujarat Pharma Distributors", items=po_items),
            actor=sys_admin,
            ip_address="seed_demo",
        )
        await receive_purchase_order(
            db,
            po_id=po.id,
            payload=PurchaseOrderReceiveRequest(items=grn_items),
            actor=sys_admin,
            ip_address="seed_demo",
        )

    await db.commit()
    return {
        "doctors": len(all_docs),
        "patients_created": created_patients,
        "medicines_created": created_meds,
    }


async def main() -> None:
    """CLI entrypoint for `python -m seed.seed_demo`."""
    async with AsyncSessionLocal() as session:
        summary = await seed_demo_data(session)
        print(f"Demo seed complete: {summary}")


if __name__ == "__main__":
    asyncio.run(main())
