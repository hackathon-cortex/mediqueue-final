"""Reconcile missing B-tree/FK indexes, drop duplicate & is_deleted indexes, add hot partial indexes (BUG-004).

Revision ID: 0023_missing_indexes
Revises: 0022_security_must_change_password
Create Date: 2026-12-22 09:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0023_missing_indexes"
down_revision: str | None = "0022_security_must_change_password"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 134 regular B-tree and FK-supporting indexes present in ORM models but omitted from 0001-0020.
_REGULAR_INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("ix_accounting_sync_logs_status", "accounting_sync_logs", ("status",)),
    ("ix_admissions_admitting_doctor_id", "admissions", ("admitting_doctor_id",)),
    ("ix_admissions_bed_id", "admissions", ("bed_id",)),
    ("ix_admissions_patient_code", "admissions", ("patient_code",)),
    ("ix_admissions_patient_id", "admissions", ("patient_id",)),
    ("ix_admissions_status", "admissions", ("status",)),
    ("ix_admissions_visit_id", "admissions", ("visit_id",)),
    ("ix_appointment_slots_held_by_visit_id", "appointment_slots", ("held_by_visit_id",)),
    ("ix_appointments_doctor_id", "appointments", ("doctor_id",)),
    ("ix_appointments_scheduled_date", "appointments", ("scheduled_date",)),
    ("ix_appointments_slot_id", "appointments", ("slot_id",)),
    ("ix_bed_events_bed_id", "bed_events", ("bed_id",)),
    ("ix_beds_bed_type", "beds", ("bed_type",)),
    ("ix_beds_ward_name", "beds", ("ward_name",)),
    ("ix_bill_items_bill_id", "bill_items", ("bill_id",)),
    ("ix_bill_items_patient_id", "bill_items", ("patient_id",)),
    ("ix_bill_items_source", "bill_items", ("source",)),
    ("ix_bill_items_visit_id", "bill_items", ("visit_id",)),
    ("ix_bills_patient_id", "bills", ("patient_id",)),
    ("ix_bills_status", "bills", ("status",)),
    ("ix_biometric_attendance_staff_id", "biometric_attendance", ("staff_id",)),
    ("ix_cashier_shifts_cashier_id", "cashier_shifts", ("cashier_id",)),
    ("ix_cashier_shifts_status", "cashier_shifts", ("status",)),
    ("ix_consultations_doctor_id", "consultations", ("doctor_id",)),
    ("ix_discount_requests_bill_id", "discount_requests", ("bill_id",)),
    ("ix_discount_requests_patient_id", "discount_requests", ("patient_id",)),
    ("ix_discount_requests_status", "discount_requests", ("status",)),
    ("ix_discount_requests_visit_id", "discount_requests", ("visit_id",)),
    ("ix_discount_rules_role_name", "discount_rules", ("role_name",)),
    ("ix_doctor_leaves_end_date", "doctor_leaves", ("end_date",)),
    ("ix_doctor_leaves_start_date", "doctor_leaves", ("start_date",)),
    ("ix_doctor_profiles_duty_status", "doctor_profiles", ("duty_status",)),
    ("ix_drug_interactions_drug_a", "drug_interactions", ("drug_a",)),
    ("ix_drug_interactions_drug_b", "drug_interactions", ("drug_b",)),
    ("ix_hospital_tasks_bed_id", "hospital_tasks", ("bed_id",)),
    ("ix_hospital_tasks_status", "hospital_tasks", ("status",)),
    ("ix_hospital_tasks_task_type", "hospital_tasks", ("task_type",)),
    ("ix_icu_alarms_admission_id", "icu_alarms", ("admission_id",)),
    ("ix_icu_alarms_bed_id", "icu_alarms", ("bed_id",)),
    ("ix_icu_alarms_patient_id", "icu_alarms", ("patient_id",)),
    ("ix_icu_alarms_visit_id", "icu_alarms", ("visit_id",)),
    ("ix_icu_handovers_bed_id", "icu_handovers", ("bed_id",)),
    ("ix_icu_handovers_patient_id", "icu_handovers", ("patient_id",)),
    ("ix_icu_handovers_status", "icu_handovers", ("status",)),
    ("ix_icu_handovers_visit_id", "icu_handovers", ("visit_id",)),
    ("ix_icu_nursing_reports_bed_id", "icu_nursing_reports", ("bed_id",)),
    ("ix_icu_nursing_reports_patient_id", "icu_nursing_reports", ("patient_id",)),
    ("ix_icu_nursing_reports_visit_id", "icu_nursing_reports", ("visit_id",)),
    ("ix_icu_readings_admission_id", "icu_readings", ("admission_id",)),
    ("ix_icu_readings_bed_id", "icu_readings", ("bed_id",)),
    ("ix_icu_readings_patient_id", "icu_readings", ("patient_id",)),
    ("ix_icu_readings_visit_id", "icu_readings", ("visit_id",)),
    ("ix_invoices_bill_id", "invoices", ("bill_id",)),
    ("ix_invoices_patient_id", "invoices", ("patient_id",)),
    ("ix_invoices_visit_id", "invoices", ("visit_id",)),
    ("ix_lab_orders_doctor_id", "lab_orders", ("doctor_id",)),
    ("ix_lab_orders_patient_code", "lab_orders", ("patient_code",)),
    ("ix_lab_orders_priority", "lab_orders", ("priority",)),
    ("ix_lab_results_patient_id", "lab_results", ("patient_id",)),
    ("ix_lab_results_visit_id", "lab_results", ("visit_id",)),
    ("ix_medicines_generic_name", "medicines", ("generic_name",)),
    ("ix_medicines_name", "medicines", ("name",)),
    ("ix_notification_messages_channel", "notification_messages", ("channel",)),
    ("ix_notification_messages_is_read", "notification_messages", ("is_read",)),
    ("ix_notification_messages_recipient_patient_id", "notification_messages", ("recipient_patient_id",)),
    ("ix_notification_messages_recipient_user_id", "notification_messages", ("recipient_user_id",)),
    ("ix_notification_messages_status", "notification_messages", ("status",)),
    ("ix_notification_templates_event_key", "notification_templates", ("event_key",)),
    ("ix_otp_challenges_phone", "otp_challenges", ("phone",)),
    ("ix_patient_feedback_patient_id", "patient_feedback", ("patient_id",)),
    ("ix_patient_feedback_status", "patient_feedback", ("status",)),
    ("ix_patients_user_id", "patients", ("user_id",)),
    ("ix_payment_transactions_bill_id", "payment_transactions", ("bill_id",)),
    ("ix_payment_transactions_gateway_order_id", "payment_transactions", ("gateway_order_id",)),
    ("ix_payment_transactions_gateway_payment_id", "payment_transactions", ("gateway_payment_id",)),
    ("ix_payment_transactions_patient_id", "payment_transactions", ("patient_id",)),
    ("ix_payment_transactions_shift_id", "payment_transactions", ("shift_id",)),
    ("ix_payment_transactions_status", "payment_transactions", ("status",)),
    ("ix_payment_transactions_visit_id", "payment_transactions", ("visit_id",)),
    ("ix_prescription_items_medicine_id", "prescription_items", ("medicine_id",)),
    ("ix_prescription_items_prescription_id", "prescription_items", ("prescription_id",)),
    ("ix_prescriptions_doctor_id", "prescriptions", ("doctor_id",)),
    ("ix_prescriptions_patient_code", "prescriptions", ("patient_code",)),
    ("ix_prescriptions_patient_id", "prescriptions", ("patient_id",)),
    ("ix_prescriptions_qr_payload", "prescriptions", ("qr_payload",)),
    ("ix_prescriptions_status", "prescriptions", ("status",)),
    ("ix_prescriptions_visit_id", "prescriptions", ("visit_id",)),
    ("ix_purchase_orders_status", "purchase_orders", ("status",)),
    ("ix_queue_tokens_patient_id", "queue_tokens", ("patient_id",)),
    ("ix_queue_tokens_referral_id", "queue_tokens", ("referral_id",)),
    ("ix_queue_tokens_status", "queue_tokens", ("status",)),
    ("ix_queue_tokens_token_display", "queue_tokens", ("token_display",)),
    ("ix_radiology_orders_doctor_id", "radiology_orders", ("doctor_id",)),
    ("ix_radiology_orders_modality_code", "radiology_orders", ("modality_code",)),
    ("ix_radiology_orders_patient_code", "radiology_orders", ("patient_code",)),
    ("ix_radiology_orders_priority", "radiology_orders", ("priority",)),
    ("ix_radiology_orders_scheduled_date", "radiology_orders", ("scheduled_date",)),
    ("ix_radiology_reports_patient_id", "radiology_reports", ("patient_id",)),
    ("ix_radiology_reports_visit_id", "radiology_reports", ("visit_id",)),
    ("ix_refresh_tokens_user_id", "refresh_tokens", ("user_id",)),
    ("ix_refund_requests_bill_id", "refund_requests", ("bill_id",)),
    ("ix_report_reviews_order_code", "report_reviews", ("order_code",)),
    ("ix_report_reviews_patient_id", "report_reviews", ("patient_id",)),
    ("ix_report_reviews_report_type", "report_reviews", ("report_type",)),
    ("ix_report_reviews_routing_outcome", "report_reviews", ("routing_outcome",)),
    ("ix_report_reviews_visit_id", "report_reviews", ("visit_id",)),
    ("ix_role_permissions_permission_id", "role_permissions", ("permission_id",)),
    ("ix_role_permissions_role_id", "role_permissions", ("role_id",)),
    ("ix_staff_phone", "staff", ("phone",)),
    ("ix_staff_status", "staff", ("status",)),
    ("ix_staff_user_id", "staff", ("user_id",)),
    ("ix_staff_leave_requests_staff_id", "staff_leave_requests", ("staff_id",)),
    ("ix_staff_leave_requests_status", "staff_leave_requests", ("status",)),
    ("ix_staff_rosters_roster_date", "staff_rosters", ("roster_date",)),
    ("ix_staff_rosters_staff_id", "staff_rosters", ("staff_id",)),
    ("ix_staff_rosters_ward_name", "staff_rosters", ("ward_name",)),
    ("ix_stock_batches_batch_number", "stock_batches", ("batch_number",)),
    ("ix_stock_batches_medicine_id", "stock_batches", ("medicine_id",)),
    ("ix_stock_movements_batch_id", "stock_movements", ("batch_id",)),
    ("ix_stock_movements_medicine_id", "stock_movements", ("medicine_id",)),
    ("ix_stock_movements_movement_type", "stock_movements", ("movement_type",)),
    ("ix_tariff_items_item_type", "tariff_items", ("item_type",)),
    ("ix_user_accounts_patient_id", "user_accounts", ("patient_id",)),
    ("ix_user_accounts_role_id", "user_accounts", ("role_id",)),
    ("ix_user_accounts_staff_id", "user_accounts", ("staff_id",)),
    ("ix_visits_urgency", "visits", ("urgency",)),
    ("ix_vital_records_is_critical", "vital_records", ("is_critical",)),
    ("ix_ward_dose_logs_patient_id", "ward_dose_logs", ("patient_id",)),
    ("ix_ward_dose_logs_visit_id", "ward_dose_logs", ("visit_id",)),
    ("ix_ward_dose_logs_ward_order_id", "ward_dose_logs", ("ward_order_id",)),
    ("ix_ward_medication_orders_bed_id", "ward_medication_orders", ("bed_id",)),
    ("ix_ward_medication_orders_medicine_id", "ward_medication_orders", ("medicine_id",)),
    ("ix_ward_medication_orders_patient_id", "ward_medication_orders", ("patient_id",)),
    ("ix_ward_medication_orders_visit_id", "ward_medication_orders", ("visit_id",)),
)

# 5 hot composite partial indexes (WHERE is_deleted = false).
_PARTIAL_HOT_INDEXES: tuple[tuple[str, str, tuple[str, ...], str, str], ...] = (
    ("ix_visits_active_patient_status", "visits", ("patient_id", "status"), "is_deleted = false", "is_deleted = 0"),
    (
        "ix_queue_tokens_active_doc_date_status",
        "queue_tokens",
        ("doctor_id", "queue_date", "status"),
        "is_deleted = false",
        "is_deleted = 0",
    ),
    ("ix_bills_active_patient_status", "bills", ("patient_id", "status"), "is_deleted = false", "is_deleted = 0"),
    (
        "ix_notification_messages_active_user_read",
        "notification_messages",
        ("recipient_user_id", "is_read"),
        "is_deleted = false",
        "is_deleted = 0",
    ),
    (
        "ix_icu_readings_active_bed_recorded",
        "icu_readings",
        ("bed_id", "recorded_at"),
        "is_deleted = false",
        "is_deleted = 0",
    ),
)

# 6 single-column is_deleted indexes + 11 duplicate non-unique indexes on unique-constrained columns.
_OBSOLETE_INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("ix_appointments_visit_id", "appointments", ("visit_id",)),
    ("ix_doctor_profiles_doctor_id", "doctor_profiles", ("doctor_id",)),
    ("ix_patient_aliases_alias_code", "patient_aliases", ("alias_code",)),
    ("ix_patient_aliases_is_deleted", "patient_aliases", ("is_deleted",)),
    ("ix_patient_merges_is_deleted", "patient_merges", ("is_deleted",)),
    ("ix_patient_referrals_is_deleted", "patient_referrals", ("is_deleted",)),
    ("ix_patient_registrations_is_deleted", "patient_registrations", ("is_deleted",)),
    ("ix_patient_registrations_registration_number", "patient_registrations", ("registration_number",)),
    ("ix_patients_is_deleted", "patients", ("is_deleted",)),
    ("ix_patients_patient_code", "patients", ("patient_code",)),
    ("ix_patients_registration_number", "patients", ("registration_number",)),
    ("ix_permissions_code", "permissions", ("code",)),
    ("ix_roles_is_deleted", "roles", ("is_deleted",)),
    ("ix_roles_name", "roles", ("name",)),
    ("ix_staff_staff_code", "staff", ("staff_code",)),
    ("ix_user_accounts_username", "user_accounts", ("username",)),
    ("ix_visits_visit_code", "visits", ("visit_code",)),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for idx_name, _table, _cols in _OBSOLETE_INDEXES:
                op.execute(sa.text(f'DROP INDEX CONCURRENTLY IF EXISTS "{idx_name}"'))
            for idx_name, table, cols in _REGULAR_INDEXES:
                col_sql = ", ".join(f'"{c}"' for c in cols)
                op.execute(
                    sa.text(
                        f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{idx_name}" ON "{table}" ({col_sql})'
                    )
                )
            for idx_name, table, cols, pg_where, _sq_where in _PARTIAL_HOT_INDEXES:
                col_sql = ", ".join(f'"{c}"' for c in cols)
                op.execute(
                    sa.text(
                        f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{idx_name}" '
                        f'ON "{table}" ({col_sql}) WHERE {pg_where}'
                    )
                )
        return

    for idx_name, table, _cols in _OBSOLETE_INDEXES:
        op.drop_index(idx_name, table_name=table, if_exists=True)
    for idx_name, table, cols in _REGULAR_INDEXES:
        op.create_index(idx_name, table, list(cols), if_not_exists=True)
    for idx_name, table, cols, _pg_where, sq_where in _PARTIAL_HOT_INDEXES:
        op.create_index(
            idx_name,
            table,
            list(cols),
            if_not_exists=True,
            sqlite_where=sa.text(sq_where),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for idx_name, _table, _cols, _pg_where, _sq_where in reversed(_PARTIAL_HOT_INDEXES):
                op.execute(sa.text(f'DROP INDEX CONCURRENTLY IF EXISTS "{idx_name}"'))
            for idx_name, _table, _cols in reversed(_REGULAR_INDEXES):
                op.execute(sa.text(f'DROP INDEX CONCURRENTLY IF EXISTS "{idx_name}"'))
            for idx_name, table, cols in reversed(_OBSOLETE_INDEXES):
                col_sql = ", ".join(f'"{c}"' for c in cols)
                op.execute(
                    sa.text(
                        f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{idx_name}" ON "{table}" ({col_sql})'
                    )
                )
        return

    if context.is_offline_mode():
        for idx_name, table, _cols, _pg_where, _sq_where in reversed(_PARTIAL_HOT_INDEXES):
            op.drop_index(idx_name, table_name=table)
        for idx_name, table, _cols in reversed(_REGULAR_INDEXES):
            op.drop_index(idx_name, table_name=table)
        for idx_name, table, cols in reversed(_OBSOLETE_INDEXES):
            op.create_index(idx_name, table, list(cols))
        return

    for idx_name, table, _cols, _pg_where, _sq_where in reversed(_PARTIAL_HOT_INDEXES):
        op.drop_index(idx_name, table_name=table, if_exists=True)
    for idx_name, table, _cols in reversed(_REGULAR_INDEXES):
        op.drop_index(idx_name, table_name=table, if_exists=True)
    for idx_name, table, cols in reversed(_OBSOLETE_INDEXES):
        op.create_index(idx_name, table, list(cols), if_not_exists=True)
