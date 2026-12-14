"""M15 ICU: thresholds, readings, alarms/escalations, nursing reports, handovers.

Revision ID: 0014_m15_icu
Revises: 0013_m14_beds
Create Date: 2026-12-15 07:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014_m15_icu"
down_revision: str | None = "0013_m14_beds"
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
        "icu_threshold_configs",
        *_base_cols(),
        sa.Column("name", sa.String(length=64), nullable=False, unique=True),
        sa.Column("hr_min", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("hr_max", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("spo2_min", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("bp_sys_min", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("bp_sys_max", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("rr_min", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("rr_max", sa.Integer(), nullable=False, server_default="28"),
        sa.Column("temp_max", sa.Numeric(4, 1), nullable=False, server_default="39.0"),
        sa.Column("escalation_seconds", sa.Integer(), nullable=False, server_default="120"),
        sa.Column(
            "threshold_status",
            sa.String(length=64),
            nullable=False,
            server_default="REQUIRES CLINICAL SIGN-OFF",
        ),
    )
    op.create_table(
        "icu_readings",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_code", sa.String(length=32), nullable=False),
        sa.Column("admission_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("monitor_id", sa.String(length=64), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="monitor"),
        sa.Column("hr_bpm", sa.Integer(), nullable=False),
        sa.Column("bp_sys", sa.Integer(), nullable=False),
        sa.Column("bp_dia", sa.Integer(), nullable=False),
        sa.Column("spo2_pct", sa.Integer(), nullable=False),
        sa.Column("resp_rate", sa.Integer(), nullable=False, server_default="16"),
        sa.Column("temp_c", sa.Numeric(4, 1), nullable=False, server_default="37.0"),
        sa.Column("consciousness", sa.String(length=24), nullable=False, server_default="alert"),
        sa.Column("on_supplemental_o2", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("news2_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("news2_risk", sa.String(length=24), nullable=False, server_default="low"),
        sa.Column("ews_model_version", sa.String(length=48), nullable=False, server_default="news2-v1"),
        sa.Column("ews_breakdown", sa.JSON(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "icu_alarms",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_code", sa.String(length=32), nullable=False),
        sa.Column("patient_code", sa.String(length=32), nullable=False),
        sa.Column("admission_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reading_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("severity", sa.String(length=24), nullable=False, server_default="critical"),
        sa.Column("trigger_reason", sa.String(length=500), nullable=False),
        sa.Column("escalation_level", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("emergency_code", sa.String(length=48), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("escalation_seconds", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("escalated_l1_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_l2_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledgement_note", sa.String(length=400), nullable=True),
    )
    op.create_index("ix_icu_alarms_status", "icu_alarms", ["status"])
    op.create_table(
        "icu_nursing_reports",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shift", sa.String(length=24), nullable=False, server_default="morning"),
        sa.Column("assessment_notes", sa.Text(), nullable=False),
        sa.Column("medication_log", sa.JSON(), nullable=False),
        sa.Column("logged_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "icu_handovers",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("from_nurse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("to_nurse_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("shift_from", sa.String(length=24), nullable=False),
        sa.Column("shift_to", sa.String(length=24), nullable=False),
        sa.Column("sbar_summary", sa.Text(), nullable=False),
        sa.Column("pending_tasks", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("acknowledged_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("icu_handovers")
    op.drop_table("icu_nursing_reports")
    op.drop_index("ix_icu_alarms_status", table_name="icu_alarms")
    op.drop_table("icu_alarms")
    op.drop_table("icu_readings")
    op.drop_table("icu_threshold_configs")
