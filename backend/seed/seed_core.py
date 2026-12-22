"""Idempotent core seed for roles, permissions, staff records, and default users."""

import asyncio
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.core.ids import next_business_id
from app.core.security import hash_biometric_token, hash_password
from app.modules.auth.models import (
    ALL_ROLES,
    Permission,
    Role,
    RolePermission,
    UserAccount,
)
from app.modules.staff.models import Staff

PERMISSIONS: list[tuple[str, str, str]] = [
    ("audit:read", "audit", "Read audit logs"),
    ("roles:read", "auth", "View roles and permissions"),
    ("roles:write", "auth", "Modify role permissions"),
    ("staff:read", "staff", "View staff directory"),
    ("staff:write", "staff", "Create or update staff records"),
    ("staff:delete", "staff", "Soft-delete staff records"),
    ("patients:read", "patients", "View any patient profile and history"),
    ("patients:read_own", "patients", "View own patient profile and history"),
    ("patients:write", "patients", "Register or update patient records"),
    ("patients:write_own", "patients", "Update own patient profile"),
    ("patients:merge", "patients", "Merge temporary unknown patient records"),
    ("scheduling:read", "scheduling", "View doctor schedules and slots"),
    ("scheduling:write", "scheduling", "Manage doctor rosters, leaves, duty status"),
    ("appointments:read", "appointments", "View appointments and visits"),
    ("appointments:read_own", "appointments", "View own appointments and visits"),
    ("appointments:write", "appointments", "Book, cancel, or check-in appointments"),
    ("appointments:write_own", "appointments", "Book or cancel own appointments"),
    ("queue:read", "appointments", "View live consultation queue"),
    ("queue:manage", "appointments", "Call next patient or manage queue"),
    ("clinical:read", "clinical", "Read clinical vitals and consultation notes"),
    ("clinical:read_own", "clinical", "Read own clinical summaries"),
    ("clinical:write", "clinical", "Record vitals and consultations"),
    ("ai:triage", "ai", "Run AI triage assessment"),
    ("ai:override", "ai", "Confirm or override AI suggestions"),
    ("prescriptions:read", "prescriptions", "View prescriptions"),
    ("prescriptions:read_own", "prescriptions", "View own prescriptions"),
    ("prescriptions:write", "prescriptions", "Create or revise prescriptions"),
    ("pharmacy:read", "pharmacy", "View pharmacy worklist and inventory"),
    ("pharmacy:dispense", "pharmacy", "Dispense medicines and log ward doses"),
    ("pharmacy:inventory", "pharmacy", "Manage stock batches and purchase orders"),
    ("lab:read", "lab", "View lab orders and results"),
    ("lab:read_own", "lab", "View own lab reports"),
    ("lab:write", "lab", "Order tests, record samples and raw results"),
    ("lab:verify", "lab", "Verify, edit, approve, reject, and publish lab reports"),
    ("radiology:read", "radiology", "View radiology orders and reports"),
    ("radiology:read_own", "radiology", "View own radiology reports"),
    ("radiology:write", "radiology", "Order imaging, schedule, draft reports"),
    ("radiology:verify", "radiology", "Verify and publish radiology reports"),
    ("beds:read", "beds", "View beds, waiting list, and bed board"),
    ("beds:manage", "beds", "Create admissions, reserve, check-in, transfer, discharge"),
    ("housekeeping:tasks", "beds", "Manage cleaning and transport tasks"),
    ("icu:read", "icu", "View ICU readings, alarms, handovers, and rounds"),
    ("icu:write", "icu", "Record ICU readings, acknowledge alarms, write handovers"),
    ("billing:read", "billing", "View bills, invoices, and approvals"),
    ("billing:read_own", "billing", "View own bills and invoices"),
    ("billing:write", "billing", "Add charges, generate invoices, record payments"),
    ("billing:pay", "billing", "Initiate online payment for own visit"),
    ("billing:discount_request", "billing", "Request bill discount"),
    ("billing:discount_approve", "billing", "Approve, modify, or reject discounts"),
    ("billing:refund", "billing", "Process bill refunds"),
    ("notifications:read", "notifications", "Read in-app notifications"),
    ("notifications:send", "notifications", "Trigger WhatsApp or email notifications"),
    ("admin:overview", "admin", "View admin command centre and analytics"),
    ("admin:settings", "admin", "Update hospital thresholds, tariffs, and templates"),
]

ROLE_PERMISSIONS_MAP: dict[str, list[str]] = {
    "patient": [
        "patients:read_own",
        "patients:write_own",
        "scheduling:read",
        "appointments:read_own",
        "appointments:write_own",
        "queue:read",
        "ai:triage",
        "clinical:read_own",
        "prescriptions:read_own",
        "lab:read_own",
        "radiology:read_own",
        "billing:read_own",
        "billing:pay",
        "notifications:read",
    ],
    "front_desk": [
        "patients:read",
        "patients:write",
        "patients:merge",
        "scheduling:read",
        "appointments:read",
        "appointments:write",
        "queue:read",
        "queue:manage",
        "ai:triage",
        "ai:override",
        "billing:read",
        "billing:write",
        "billing:discount_request",
        "notifications:read",
        "staff:read",
    ],
    "opd_nurse": [
        "patients:read",
        "scheduling:read",
        "appointments:read",
        "queue:read",
        "queue:manage",
        "clinical:read",
        "clinical:write",
        "ai:triage",
        "ai:override",
        "notifications:read",
        "staff:read",
    ],
    "icu_nurse": [
        "patients:read",
        "clinical:read",
        "clinical:write",
        "beds:read",
        "beds:manage",
        "icu:read",
        "icu:write",
        "pharmacy:dispense",
        "notifications:read",
        "staff:read",
    ],
    "doctor": [
        "patients:read",
        "scheduling:read",
        "scheduling:write",
        "appointments:read",
        "queue:read",
        "queue:manage",
        "clinical:read",
        "clinical:write",
        "prescriptions:read",
        "prescriptions:write",
        "lab:read",
        "lab:write",
        "radiology:read",
        "radiology:write",
        "beds:read",
        "beds:manage",
        "icu:read",
        "icu:write",
        "billing:discount_request",
        "notifications:read",
        "staff:read",
    ],
    "lab_staff": [
        "patients:read",
        "lab:read",
        "lab:write",
        "notifications:read",
        "staff:read",
    ],
    "lab_doctor": [
        "patients:read",
        "lab:read",
        "lab:write",
        "lab:verify",
        "notifications:read",
        "staff:read",
    ],
    "radiology_staff": [
        "patients:read",
        "radiology:read",
        "radiology:write",
        "notifications:read",
        "staff:read",
    ],
    "radiologist": [
        "patients:read",
        "radiology:read",
        "radiology:write",
        "radiology:verify",
        "notifications:read",
        "staff:read",
    ],
    "pharmacist": [
        "patients:read",
        "prescriptions:read",
        "pharmacy:read",
        "pharmacy:dispense",
        "pharmacy:inventory",
        "billing:write",
        "notifications:read",
        "staff:read",
    ],
    "bed_manager": [
        "patients:read",
        "beds:read",
        "beds:manage",
        "housekeeping:tasks",
        "notifications:read",
        "staff:read",
    ],
    "housekeeping": [
        "beds:read",
        "housekeeping:tasks",
        "notifications:read",
    ],
    "billing": [
        "patients:read",
        "billing:read",
        "billing:write",
        "billing:discount_request",
        "billing:refund",
        "notifications:read",
        "staff:read",
    ],
    "admin": [code for code, _, _ in PERMISSIONS],
}

SEED_USERS: list[dict[str, str | None]] = [
    {
        "username": "admin@roshanhospital.in",
        "role": "admin",
        "admin_level": "super_admin",
        "full_name": "Roshan Patel (Super Admin)",
        "department": "Administration",
        "specialization": None,
        "phone": "+919800000001",
    },
    {
        "username": "frontdesk@roshanhospital.in",
        "role": "front_desk",
        "admin_level": None,
        "full_name": "Meera Shah",
        "department": "Reception",
        "specialization": None,
        "phone": "+919800000002",
    },
    {
        "username": "opdnurse@roshanhospital.in",
        "role": "opd_nurse",
        "admin_level": None,
        "full_name": "Kavita Desai",
        "department": "OPD Nursing",
        "specialization": None,
        "phone": "+919800000003",
    },
    {
        "username": "icunurse@roshanhospital.in",
        "role": "icu_nurse",
        "admin_level": None,
        "full_name": "Anjali Nair",
        "department": "ICU",
        "specialization": None,
        "phone": "+919800000004",
    },
    {
        "username": "doctor@roshanhospital.in",
        "role": "doctor",
        "admin_level": None,
        "full_name": "Dr. Aarav Mehta",
        "department": "General Medicine",
        "specialization": "Internal Medicine",
        "phone": "+919800000005",
    },
    {
        "username": "labstaff@roshanhospital.in",
        "role": "lab_staff",
        "admin_level": None,
        "full_name": "Ramesh Joshi",
        "department": "Pathology Lab",
        "specialization": None,
        "phone": "+919800000006",
    },
    {
        "username": "labdoctor@roshanhospital.in",
        "role": "lab_doctor",
        "admin_level": None,
        "full_name": "Dr. Priya Kulkarni",
        "department": "Pathology Lab",
        "specialization": "Pathology",
        "phone": "+919800000007",
    },
    {
        "username": "radstaff@roshanhospital.in",
        "role": "radiology_staff",
        "admin_level": None,
        "full_name": "Suresh Parmar",
        "department": "Radiology",
        "specialization": None,
        "phone": "+919800000008",
    },
    {
        "username": "radiologist@roshanhospital.in",
        "role": "radiologist",
        "admin_level": None,
        "full_name": "Dr. Vikram Rao",
        "department": "Radiology",
        "specialization": "Radiology",
        "phone": "+919800000009",
    },
    {
        "username": "pharmacist@roshanhospital.in",
        "role": "pharmacist",
        "admin_level": None,
        "full_name": "Neha Trivedi",
        "department": "Pharmacy",
        "specialization": None,
        "phone": "+919800000010",
    },
    {
        "username": "bedmanager@roshanhospital.in",
        "role": "bed_manager",
        "admin_level": None,
        "full_name": "Kiran Gohil",
        "department": "Bed Management",
        "specialization": None,
        "phone": "+919800000011",
    },
    {
        "username": "housekeeping@roshanhospital.in",
        "role": "housekeeping",
        "admin_level": None,
        "full_name": "Mahesh Solanki",
        "department": "Housekeeping",
        "specialization": None,
        "phone": "+919800000012",
    },
    {
        "username": "billing@roshanhospital.in",
        "role": "billing",
        "admin_level": None,
        "full_name": "Pooja Verma",
        "department": "Billing & Accounts",
        "specialization": None,
        "phone": "+919800000013",
    },
    {
        "username": "patient@roshanhospital.in",
        "role": "patient",
        "admin_level": None,
        "full_name": "Rajesh Kumar",
        "department": None,
        "specialization": None,
        "phone": "+919800000014",
    },
]

DEV_DEFAULT_PASSWORD = "Roshan@2026"
DEV_DEFAULT_BIOMETRIC_TOKEN = "bio-dev-token"


async def seed_core_data(db: AsyncSession) -> dict[str, str]:
    """Seed permissions, roles, role-permission mappings, and one user per role."""
    configured_pw = (settings.SEED_DEFAULT_PASSWORD or "").strip()
    if settings.APP_ENV.strip().lower() == "production":
        if not configured_pw or configured_pw == DEV_DEFAULT_PASSWORD:
            raise RuntimeError(
                "Refusing to seed accounts in production with empty or default SEED_DEFAULT_PASSWORD."
            )
    seed_password = configured_pw or DEV_DEFAULT_PASSWORD

    perm_by_code: dict[str, Permission] = {}
    for code, module, desc in PERMISSIONS:
        perm = (
            await db.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if perm is None:
            perm = Permission(code=code, module=module, description=desc)
            db.add(perm)
            await db.flush()
        perm_by_code[code] = perm

    role_by_name: dict[str, Role] = {}
    for role_name in ALL_ROLES:
        role = (
            await db.execute(select(Role).where(Role.name == role_name))
        ).scalar_one_or_none()
        if role is None:
            role = Role(
                name=role_name,
                description=f"{role_name.replace('_', ' ').title()} role",
                is_system=True,
            )
            db.add(role)
            await db.flush()
        role_by_name[role_name] = role

        desired_codes = set(ROLE_PERMISSIONS_MAP.get(role_name, []))
        existing_links = (
            await db.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        existing_perm_ids = {link.permission_id for link in existing_links}
        for code in desired_codes:
            perm_id = perm_by_code[code].id
            if perm_id not in existing_perm_ids:
                db.add(RolePermission(role_id=role.id, permission_id=perm_id))
        await db.flush()

    seeded_usernames: dict[str, str] = {}
    for item in SEED_USERS:
        username = item["username"]
        role_name = item["role"]
        assert username is not None and role_name is not None
        existing_user = (
            await db.execute(select(UserAccount).where(UserAccount.username == username))
        ).scalar_one_or_none()
        if existing_user is not None:
            seeded_usernames[role_name] = username
            continue

        staff_id = None
        if role_name != "patient":
            staff_code = await next_business_id(db, "STF")
            staff = Staff(
                staff_code=staff_code,
                full_name=item["full_name"] or username,
                role_name=role_name,
                department=item["department"] or "General",
                specialization=item["specialization"],
                registration_number=f"REG-{staff_code}" if "doctor" in role_name or role_name == "radiologist" else None,
                phone=item["phone"] or "+919800000000",
                email=username,
                joining_date=date(2026, 1, 1),
                status="active",
            )
            db.add(staff)
            await db.flush()
            staff_id = staff.id

        user = UserAccount(
            username=username,
            phone=item["phone"],
            email=username,
            password_hash=hash_password(seed_password),
            biometric_token_hash=hash_biometric_token(f"{DEV_DEFAULT_BIOMETRIC_TOKEN}-{role_name}"),
            role_id=role_by_name[role_name].id,
            admin_level=item["admin_level"],
            staff_id=staff_id,
            is_active=True,
            must_change_password=True,
        )
        db.add(user)
        await db.flush()

        if staff_id is not None:
            staff_row = await db.get(Staff, staff_id)
            if staff_row is not None:
                staff_row.user_id = user.id

        seeded_usernames[role_name] = username

    await db.commit()
    return seeded_usernames


async def main() -> None:
    """CLI entrypoint for `python -m seed.seed_core`."""
    async with AsyncSessionLocal() as session:
        result = await seed_core_data(session)
        print(f"Seeded {len(result)} roles/users successfully.")


if __name__ == "__main__":
    asyncio.run(main())
