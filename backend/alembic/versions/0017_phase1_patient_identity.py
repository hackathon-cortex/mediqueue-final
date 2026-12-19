"""Phase 1 Patient Identity: daily_id_counters, patient registration/alias/merge tables, and patients schema updates.

Revision ID: 0017_phase1_patient_identity
Revises: 0016_m17_admin
Create Date: 2026-12-17 17:36:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0017_phase1_patient_identity"
down_revision: str | None = "0016_m17_admin"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "daily_id_counters",
        sa.Column("prefix", sa.String(length=16), primary_key=True),
        sa.Column("counter_date", sa.Date(), primary_key=True),
        sa.Column("current_value", sa.Integer(), nullable=False),
    )

    bind = op.get_bind()
    dialect_name = bind.dialect.name
    family_code_ucs = []
    if not context.is_offline_mode():
        inspector = sa.inspect(bind)
        family_code_ucs = [
            uc
            for uc in inspector.get_unique_constraints("patients")
            if uc.get("column_names") == ["family_code"]
        ]

    if dialect_name == "sqlite":
        with op.batch_alter_table(
            "patients",
            naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"},
        ) as batch_op:
            for uc in family_code_ucs:
                batch_op.drop_constraint(
                    uc["name"] or "uq_patients_family_code", type_="unique"
                )
            batch_op.alter_column("phone", existing_type=sa.String(length=32), nullable=True)
            batch_op.alter_column(
                "family_suffix",
                existing_type=sa.String(length=8),
                nullable=True,
                server_default=None,
            )
            batch_op.alter_column("family_code", existing_type=sa.String(length=48), nullable=True)
            batch_op.add_column(
                sa.Column(
                    "is_temporary",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.text("false"),
                )
            )
            batch_op.add_column(
                sa.Column("merged_into_patient_id", sa.Uuid(as_uuid=True), nullable=True)
            )
            batch_op.add_column(
                sa.Column("registration_number", sa.String(length=32), nullable=True)
            )
            batch_op.add_column(
                sa.Column("registration_issued_at", sa.DateTime(timezone=True), nullable=True)
            )
            batch_op.add_column(
                sa.Column("registration_expires_at", sa.DateTime(timezone=True), nullable=True)
            )
            batch_op.add_column(
                sa.Column("last_reconfirmed_at", sa.DateTime(timezone=True), nullable=True)
            )
            batch_op.create_unique_constraint(
                "uq_patients_registration_number", ["registration_number"]
            )
    else:
        dropped = False
        for uc in family_code_ucs:
            if uc.get("name"):
                op.drop_constraint(uc["name"], "patients", type_="unique")
                dropped = True
        if not dropped:
            op.execute("ALTER TABLE patients DROP CONSTRAINT IF EXISTS patients_family_code_key")

        op.alter_column("patients", "phone", existing_type=sa.String(length=32), nullable=True)
        op.alter_column(
            "patients",
            "family_suffix",
            existing_type=sa.String(length=8),
            nullable=True,
            server_default=None,
        )
        op.alter_column("patients", "family_code", existing_type=sa.String(length=48), nullable=True)
        op.add_column(
            "patients",
            sa.Column(
                "is_temporary",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )
        op.add_column(
            "patients",
            sa.Column("merged_into_patient_id", sa.Uuid(as_uuid=True), nullable=True),
        )
        op.add_column(
            "patients",
            sa.Column("registration_number", sa.String(length=32), nullable=True),
        )
        op.add_column(
            "patients",
            sa.Column("registration_issued_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            "patients",
            sa.Column("registration_expires_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            "patients",
            sa.Column("last_reconfirmed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_unique_constraint(
            "uq_patients_registration_number", "patients", ["registration_number"]
        )

    op.create_index("ix_patients_is_temporary", "patients", ["is_temporary"])
    op.create_index("ix_patients_merged_into_patient_id", "patients", ["merged_into_patient_id"])
    op.create_index("ix_patients_registration_number", "patients", ["registration_number"])
    op.create_index(
        "ix_patients_registration_expires_at", "patients", ["registration_expires_at"]
    )

    op.create_table(
        "patient_registrations",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("registration_number", sa.String(length=32), nullable=False, unique=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("renewed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reconfirmed_fields", sa.JSON(), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
    )
    op.create_index("ix_patient_registrations_patient_id", "patient_registrations", ["patient_id"])
    op.create_index(
        "ix_patient_registrations_registration_number",
        "patient_registrations",
        ["registration_number"],
    )
    op.create_index("ix_patient_registrations_expires_at", "patient_registrations", ["expires_at"])
    op.create_index("ix_patient_registrations_status", "patient_registrations", ["status"])
    op.create_index("ix_patient_registrations_is_deleted", "patient_registrations", ["is_deleted"])

    op.create_table(
        "patient_aliases",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("alias_code", sa.String(length=48), nullable=False, unique=True),
        sa.Column("alias_type", sa.String(length=24), nullable=False, server_default="legacy_pat"),
        sa.Column("source_patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("merged_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("merged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
    )
    op.create_index("ix_patient_aliases_patient_id", "patient_aliases", ["patient_id"])
    op.create_index("ix_patient_aliases_alias_code", "patient_aliases", ["alias_code"])
    op.create_index("ix_patient_aliases_is_deleted", "patient_aliases", ["is_deleted"])

    op.create_table(
        "patient_merges",
        *_base_cols(),
        sa.Column("source_patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_code", sa.String(length=32), nullable=False),
        sa.Column("target_code", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("merged_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("merged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("relinked_counts", sa.JSON(), nullable=False),
    )
    op.create_index("ix_patient_merges_source_patient_id", "patient_merges", ["source_patient_id"])
    op.create_index("ix_patient_merges_target_patient_id", "patient_merges", ["target_patient_id"])
    op.create_index("ix_patient_merges_is_deleted", "patient_merges", ["is_deleted"])


def downgrade() -> None:
    op.drop_table("patient_merges")
    op.drop_table("patient_aliases")
    op.drop_table("patient_registrations")

    op.drop_index("ix_patients_registration_expires_at", table_name="patients")
    op.drop_index("ix_patients_registration_number", table_name="patients")
    op.drop_index("ix_patients_merged_into_patient_id", table_name="patients")
    op.drop_index("ix_patients_is_temporary", table_name="patients")

    bind = op.get_bind()
    dialect_name = bind.dialect.name

    if dialect_name == "sqlite":
        with op.batch_alter_table("patients") as batch_op:
            batch_op.drop_constraint("uq_patients_registration_number", type_="unique")
            batch_op.drop_column("last_reconfirmed_at")
            batch_op.drop_column("registration_expires_at")
            batch_op.drop_column("registration_issued_at")
            batch_op.drop_column("registration_number")
            batch_op.drop_column("merged_into_patient_id")
            batch_op.drop_column("is_temporary")
            batch_op.alter_column("family_code", existing_type=sa.String(length=48), nullable=False)
            batch_op.alter_column(
                "family_suffix",
                existing_type=sa.String(length=8),
                nullable=False,
                server_default="01",
            )
            batch_op.alter_column("phone", existing_type=sa.String(length=32), nullable=False)
            batch_op.create_unique_constraint("patients_family_code_key", ["family_code"])
    else:
        op.drop_constraint("uq_patients_registration_number", "patients", type_="unique")
        op.drop_column("patients", "last_reconfirmed_at")
        op.drop_column("patients", "registration_expires_at")
        op.drop_column("patients", "registration_issued_at")
        op.drop_column("patients", "registration_number")
        op.drop_column("patients", "merged_into_patient_id")
        op.drop_column("patients", "is_temporary")
        op.alter_column("patients", "family_code", existing_type=sa.String(length=48), nullable=False)
        op.alter_column(
            "patients",
            "family_suffix",
            existing_type=sa.String(length=8),
            nullable=False,
            server_default="01",
        )
        op.alter_column("patients", "phone", existing_type=sa.String(length=32), nullable=False)
        op.create_unique_constraint("patients_family_code_key", "patients", ["family_code"])

    op.drop_table("daily_id_counters")
