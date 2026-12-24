"""Add tariff_price_versions, admission price_snapshot, and final invoice unique index.

Revision ID: 0028_phase6_billing_pricing
Revises: 0027_refresh_token_family
Create Date: 2026-12-23
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, timezone
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "0028_phase6_billing_pricing"
down_revision: str | None = "0027_refresh_token_family"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_BED_TARIFFS: list[tuple[str, str, str, str]] = [
    ("TAR-BED-GENERAL", "General Ward Bed (per day)", "1500.00", "0.00"),
    ("TAR-BED-SEMI_PRIVATE", "Semi-Private Bed (per day)", "3000.00", "0.00"),
    ("TAR-BED-PRIVATE", "Private Room Bed (per day)", "5000.00", "0.00"),
    ("TAR-BED-ICU", "ICU Bed (per day)", "12000.00", "0.00"),
    ("TAR-BED-HDU", "HDU Bed (per day)", "8000.00", "0.00"),
    ("TAR-BED-ISOLATION", "Isolation Bed (per day)", "6500.00", "0.00"),
    ("TAR-BED-EMERGENCY", "Emergency Observation Bed (per day)", "2500.00", "0.00"),
]


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    now = datetime.now(timezone.utc)
    today = now.date()

    # 1. Price version history table
    op.create_table(
        "tariff_price_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tariff_item_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tariff_items.id", name="fk_tariff_price_versions_tariff_item_id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("effective_from", sa.Date(), nullable=False, index=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reason", sa.String(500), nullable=False, server_default="Initial version"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
    )

    # 2. Admission price snapshot columns
    op.add_column("admissions", sa.Column("price_snapshot", sa.JSON(), nullable=True))
    op.add_column("admissions", sa.Column("admitted_price_date", sa.Date(), nullable=True))

    # 3. Partial unique index enforcing ONE finalized OPD / IPD_final invoice per bill
    if dialect == "postgresql":
        op.create_index(
            "uq_final_invoice_per_bill",
            "invoices",
            ["bill_id", "invoice_type"],
            unique=True,
            postgresql_where=sa.text(
                "invoice_type IN ('OPD', 'IPD_final') AND is_finalized = true AND is_deleted = false"
            ),
        )
    else:
        op.create_index(
            "uq_final_invoice_per_bill",
            "invoices",
            ["bill_id", "invoice_type"],
            unique=True,
            sqlite_where=sa.text(
                "invoice_type IN ('OPD', 'IPD_final') AND is_finalized = 1 AND is_deleted = 0"
            ),
        )

    # 4. Backfill v1 price versions for all existing tariff items
    tariffs = bind.execute(
        sa.text("SELECT id, code, unit_price, tax_percent FROM tariff_items WHERE is_deleted = false")
    ).fetchall()
    existing_codes = {row.code for row in tariffs}

    for row in tariffs:
        bind.execute(
            sa.text(
                """
                INSERT INTO tariff_price_versions
                    (id, tariff_item_id, unit_price, tax_percent, effective_from, created_by, reason, created_at, updated_at, is_deleted)
                VALUES
                    (:id, :tid, :price, :tax, :eff, NULL, :reason, :now, :now, false)
                """
            ),
            {
                "id": uuid.uuid4(),
                "tid": row.id,
                "price": row.unit_price,
                "tax": row.tax_percent,
                "eff": today,
                "reason": "Initial migrated version",
                "now": now,
            },
        )

    # 5. Seed bed-type tariff items + initial price version if missing
    bed_rates: dict[str, dict[str, str]] = {}
    for code, name, default_price, default_tax in DEFAULT_BED_TARIFFS:
        bed_type = code.removeprefix("TAR-BED-").lower()
        # Use existing bed daily_charge if present in beds table
        bed_row = bind.execute(
            sa.text("SELECT daily_charge FROM beds WHERE bed_type = :bt AND is_deleted = false LIMIT 1"),
            {"bt": bed_type},
        ).fetchone()
        price_val = Decimal(str(bed_row.daily_charge)) if bed_row is not None else Decimal(default_price)
        tax_val = Decimal(default_tax)
        bed_rates[bed_type] = {"unit_price": str(price_val), "tax_percent": str(tax_val), "code": code}

        if code not in existing_codes:
            tid = uuid.uuid4()
            bind.execute(
                sa.text(
                    """
                    INSERT INTO tariff_items
                        (id, code, name, item_type, unit_price, tax_percent, discount_allowed, is_implant, is_active, created_at, updated_at, is_deleted)
                    VALUES
                        (:id, :code, :name, 'bed', :price, :tax, true, false, true, :now, :now, false)
                    """
                ),
                {
                    "id": tid,
                    "code": code,
                    "name": name,
                    "price": price_val,
                    "tax": tax_val,
                    "now": now,
                },
            )
            bind.execute(
                sa.text(
                    """
                    INSERT INTO tariff_price_versions
                        (id, tariff_item_id, unit_price, tax_percent, effective_from, created_by, reason, created_at, updated_at, is_deleted)
                    VALUES
                        (:id, :tid, :price, :tax, :eff, NULL, :reason, :now, :now, false)
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "tid": tid,
                    "price": price_val,
                    "tax": tax_val,
                    "eff": today,
                    "reason": "Initial bed-type tariff version",
                    "now": now,
                },
            )

    # 6. Backfill open admissions with snapshot
    import json

    snapshot_json = json.dumps({"bed_rates": bed_rates, "snapshot_date": today.isoformat()})
    bind.execute(
        sa.text(
            """
            UPDATE admissions
            SET price_snapshot = :snap, admitted_price_date = :adate
            WHERE status IN ('waiting', 'reserved', 'admitted') AND price_snapshot IS NULL
            """
        ),
        {"snap": snapshot_json, "adate": date.today()},
    )


def downgrade() -> None:
    op.drop_index("uq_final_invoice_per_bill", table_name="invoices")
    op.drop_column("admissions", "admitted_price_date")
    op.drop_column("admissions", "price_snapshot")
    op.drop_table("tariff_price_versions")
