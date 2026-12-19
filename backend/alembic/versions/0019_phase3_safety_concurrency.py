"""Phase 3 Safety and Concurrency: prescription overrides, scan verification, payment flags, partial unique indexes, stock non-negative check.

Revision ID: 0019_phase3_safety_concurrency
Revises: 0018_phase2_queue_referrals
Create Date: 2026-12-18 09:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0019_phase3_safety_concurrency"
down_revision: str | None = "0018_phase2_queue_referrals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "prescriptions",
        sa.Column(
            "has_blocking_alert",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "prescriptions",
        sa.Column("safety_override_by", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "prescriptions",
        sa.Column("safety_override_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "prescriptions",
        sa.Column("safety_override_reason", sa.String(length=500), nullable=True),
    )

    op.add_column(
        "ward_dose_logs",
        sa.Column("scanned_patient_code", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "ward_dose_logs",
        sa.Column("scanned_medicine_code", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "ward_dose_logs",
        sa.Column(
            "scan_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.add_column(
        "payment_transactions",
        sa.Column("late_payment_action", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "payment_transactions",
        sa.Column("refund_flagged_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "uq_active_admission_per_bed",
        "admissions",
        ["bed_id"],
        unique=True,
        postgresql_where=sa.text(
            "bed_id IS NOT NULL AND status IN ('reserved', 'admitted') AND is_deleted = false"
        ),
        sqlite_where=sa.text(
            "bed_id IS NOT NULL AND status IN ('reserved', 'admitted') AND is_deleted = 0"
        ),
    )
    op.create_index(
        "uq_active_appointment_per_slot",
        "appointments",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text(
            "slot_id IS NOT NULL AND status IN ('held', 'confirmed', 'checked_in') AND is_deleted = false"
        ),
        sqlite_where=sa.text(
            "slot_id IS NOT NULL AND status IN ('held', 'confirmed', 'checked_in') AND is_deleted = 0"
        ),
    )

    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("stock_batches") as batch_op:
            batch_op.create_check_constraint(
                "ck_stock_batches_non_negative",
                "quantity_available >= 0",
            )
    else:
        op.create_check_constraint(
            "ck_stock_batches_non_negative",
            "stock_batches",
            "quantity_available >= 0",
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite_online = bind.dialect.name == "sqlite" and not context.is_offline_mode()

    if is_sqlite_online:
        with op.batch_alter_table("stock_batches") as batch_op:
            batch_op.drop_constraint("ck_stock_batches_non_negative", type_="check")
    else:
        op.drop_constraint("ck_stock_batches_non_negative", "stock_batches", type_="check")

    op.drop_index("uq_active_appointment_per_slot", table_name="appointments")
    op.drop_index("uq_active_admission_per_bed", table_name="admissions")

    if is_sqlite_online:
        with op.batch_alter_table("payment_transactions") as batch_op:
            batch_op.drop_column("refund_flagged_at")
            batch_op.drop_column("late_payment_action")
        with op.batch_alter_table("ward_dose_logs") as batch_op:
            batch_op.drop_column("scan_verified")
            batch_op.drop_column("scanned_medicine_code")
            batch_op.drop_column("scanned_patient_code")
        with op.batch_alter_table("prescriptions") as batch_op:
            batch_op.drop_column("safety_override_reason")
            batch_op.drop_column("safety_override_at")
            batch_op.drop_column("safety_override_by")
            batch_op.drop_column("has_blocking_alert")
    else:
        op.drop_column("payment_transactions", "refund_flagged_at")
        op.drop_column("payment_transactions", "late_payment_action")
        op.drop_column("ward_dose_logs", "scan_verified")
        op.drop_column("ward_dose_logs", "scanned_medicine_code")
        op.drop_column("ward_dose_logs", "scanned_patient_code")
        op.drop_column("prescriptions", "safety_override_reason")
        op.drop_column("prescriptions", "safety_override_at")
        op.drop_column("prescriptions", "safety_override_by")
        op.drop_column("prescriptions", "has_blocking_alert")
