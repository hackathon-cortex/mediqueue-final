"""Check all planned foreign-key relationships for orphan rows before applying 0025_foreign_keys.

Usage:
    python scripts/check_orphans.py
    python scripts/check_orphans.py --database-url sqlite:///path/to/db.sqlite
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

# (constraint_name, child_table, child_col, parent_table, parent_col)
PLANNED_FKS: tuple[tuple[str, str, str, str, str], ...] = (
    # Auth & Staff & Patients linkage
    ("fk_user_accounts_staff_id", "user_accounts", "staff_id", "staff", "id"),
    ("fk_user_accounts_patient_id", "user_accounts", "patient_id", "patients", "id"),
    ("fk_staff_user_id", "staff", "user_id", "user_accounts", "id"),
    ("fk_patients_user_id", "patients", "user_id", "user_accounts", "id"),
    ("fk_patients_merged_into_patient_id", "patients", "merged_into_patient_id", "patients", "id"),
    ("fk_patient_registrations_patient_id", "patient_registrations", "patient_id", "patients", "id"),
    ("fk_patient_aliases_patient_id", "patient_aliases", "patient_id", "patients", "id"),
    ("fk_patient_aliases_source_patient_id", "patient_aliases", "source_patient_id", "patients", "id"),
    ("fk_patient_merges_source_patient_id", "patient_merges", "source_patient_id", "patients", "id"),
    ("fk_patient_merges_target_patient_id", "patient_merges", "target_patient_id", "patients", "id"),
    ("fk_patient_feedback_patient_id", "patient_feedback", "patient_id", "patients", "id"),
    ("fk_patient_feedback_visit_id", "patient_feedback", "visit_id", "visits", "id"),
    # Staff operations
    ("fk_biometric_attendance_staff_id", "biometric_attendance", "staff_id", "staff", "id"),
    ("fk_staff_rosters_staff_id", "staff_rosters", "staff_id", "staff", "id"),
    ("fk_staff_leave_requests_staff_id", "staff_leave_requests", "staff_id", "staff", "id"),
    ("fk_staff_leave_requests_substitute_staff_id", "staff_leave_requests", "substitute_staff_id", "staff", "id"),
    # Scheduling
    ("fk_doctor_profiles_doctor_id", "doctor_profiles", "doctor_id", "staff", "id"),
    ("fk_doctor_rosters_doctor_id", "doctor_rosters", "doctor_id", "staff", "id"),
    ("fk_doctor_leaves_doctor_id", "doctor_leaves", "doctor_id", "staff", "id"),
    ("fk_doctor_leaves_covering_doctor_id", "doctor_leaves", "covering_doctor_id", "staff", "id"),
    ("fk_appointment_slots_doctor_id", "appointment_slots", "doctor_id", "staff", "id"),
    ("fk_appointment_slots_held_by_visit_id", "appointment_slots", "held_by_visit_id", "visits", "id"),
    # Visits, Appointments, Queue, Referrals
    ("fk_visits_patient_id", "visits", "patient_id", "patients", "id"),
    ("fk_visits_doctor_id", "visits", "doctor_id", "staff", "id"),
    ("fk_appointments_visit_id", "appointments", "visit_id", "visits", "id"),
    ("fk_appointments_patient_id", "appointments", "patient_id", "patients", "id"),
    ("fk_appointments_doctor_id", "appointments", "doctor_id", "staff", "id"),
    ("fk_appointments_slot_id", "appointments", "slot_id", "appointment_slots", "id"),
    ("fk_queue_tokens_visit_id", "queue_tokens", "visit_id", "visits", "id"),
    ("fk_queue_tokens_patient_id", "queue_tokens", "patient_id", "patients", "id"),
    ("fk_queue_tokens_doctor_id", "queue_tokens", "doctor_id", "staff", "id"),
    ("fk_queue_tokens_returned_from_doctor_id", "queue_tokens", "returned_from_doctor_id", "staff", "id"),
    ("fk_queue_tokens_referral_id", "queue_tokens", "referral_id", "patient_referrals", "id"),
    ("fk_patient_referrals_visit_id", "patient_referrals", "visit_id", "visits", "id"),
    ("fk_patient_referrals_patient_id", "patient_referrals", "patient_id", "patients", "id"),
    ("fk_patient_referrals_from_doctor_id", "patient_referrals", "from_doctor_id", "staff", "id"),
    ("fk_patient_referrals_to_doctor_id", "patient_referrals", "to_doctor_id", "staff", "id"),
    ("fk_patient_referrals_new_token_id", "patient_referrals", "new_token_id", "queue_tokens", "id"),
    # Billing & Payments
    ("fk_bills_visit_id", "bills", "visit_id", "visits", "id"),
    ("fk_bills_patient_id", "bills", "patient_id", "patients", "id"),
    ("fk_bill_items_bill_id", "bill_items", "bill_id", "bills", "id"),
    ("fk_bill_items_visit_id", "bill_items", "visit_id", "visits", "id"),
    ("fk_bill_items_patient_id", "bill_items", "patient_id", "patients", "id"),
    ("fk_discount_requests_bill_id", "discount_requests", "bill_id", "bills", "id"),
    ("fk_discount_requests_visit_id", "discount_requests", "visit_id", "visits", "id"),
    ("fk_discount_requests_patient_id", "discount_requests", "patient_id", "patients", "id"),
    ("fk_invoices_bill_id", "invoices", "bill_id", "bills", "id"),
    ("fk_invoices_visit_id", "invoices", "visit_id", "visits", "id"),
    ("fk_invoices_patient_id", "invoices", "patient_id", "patients", "id"),
    ("fk_invoices_parent_invoice_id", "invoices", "parent_invoice_id", "invoices", "id"),
    ("fk_cashier_shifts_cashier_id", "cashier_shifts", "cashier_id", "user_accounts", "id"),
    ("fk_payment_transactions_bill_id", "payment_transactions", "bill_id", "bills", "id"),
    ("fk_payment_transactions_visit_id", "payment_transactions", "visit_id", "visits", "id"),
    ("fk_payment_transactions_patient_id", "payment_transactions", "patient_id", "patients", "id"),
    ("fk_payment_transactions_shift_id", "payment_transactions", "shift_id", "cashier_shifts", "id"),
    ("fk_refund_requests_bill_id", "refund_requests", "bill_id", "bills", "id"),
    ("fk_refund_requests_payment_id", "refund_requests", "payment_id", "payment_transactions", "id"),
    # Clinical & AI Triage
    ("fk_vital_records_patient_id", "vital_records", "patient_id", "patients", "id"),
    ("fk_vital_records_visit_id", "vital_records", "visit_id", "visits", "id"),
    ("fk_consultations_patient_id", "consultations", "patient_id", "patients", "id"),
    ("fk_consultations_visit_id", "consultations", "visit_id", "visits", "id"),
    ("fk_consultations_doctor_id", "consultations", "doctor_id", "staff", "id"),
    ("fk_report_reviews_patient_id", "report_reviews", "patient_id", "patients", "id"),
    ("fk_report_reviews_visit_id", "report_reviews", "visit_id", "visits", "id"),
    ("fk_report_reviews_doctor_id", "report_reviews", "doctor_id", "staff", "id"),
    ("fk_report_reviews_original_doctor_id", "report_reviews", "original_doctor_id", "staff", "id"),
    ("fk_report_reviews_follow_up_visit_id", "report_reviews", "follow_up_visit_id", "visits", "id"),
    ("fk_triage_assessments_patient_id", "triage_assessments", "patient_id", "patients", "id"),
    ("fk_triage_assessments_visit_id", "triage_assessments", "visit_id", "visits", "id"),
    # Prescriptions & Pharmacy
    ("fk_prescriptions_patient_id", "prescriptions", "patient_id", "patients", "id"),
    ("fk_prescriptions_visit_id", "prescriptions", "visit_id", "visits", "id"),
    ("fk_prescriptions_parent_prescription_id", "prescriptions", "parent_prescription_id", "prescriptions", "id"),
    ("fk_prescription_items_prescription_id", "prescription_items", "prescription_id", "prescriptions", "id"),
    ("fk_prescription_items_medicine_id", "prescription_items", "medicine_id", "medicines", "id"),
    ("fk_stock_batches_medicine_id", "stock_batches", "medicine_id", "medicines", "id"),
    ("fk_stock_movements_medicine_id", "stock_movements", "medicine_id", "medicines", "id"),
    ("fk_stock_movements_batch_id", "stock_movements", "batch_id", "stock_batches", "id"),
    ("fk_stock_movements_prescription_id", "stock_movements", "prescription_id", "prescriptions", "id"),
    ("fk_stock_movements_visit_id", "stock_movements", "visit_id", "visits", "id"),
    ("fk_stock_movements_patient_id", "stock_movements", "patient_id", "patients", "id"),
    ("fk_ward_medication_orders_patient_id", "ward_medication_orders", "patient_id", "patients", "id"),
    ("fk_ward_medication_orders_visit_id", "ward_medication_orders", "visit_id", "visits", "id"),
    ("fk_ward_medication_orders_bed_id", "ward_medication_orders", "bed_id", "beds", "id"),
    ("fk_ward_medication_orders_medicine_id", "ward_medication_orders", "medicine_id", "medicines", "id"),
    ("fk_ward_dose_logs_ward_order_id", "ward_dose_logs", "ward_order_id", "ward_medication_orders", "id"),
    ("fk_ward_dose_logs_medicine_id", "ward_dose_logs", "medicine_id", "medicines", "id"),
    ("fk_ward_dose_logs_patient_id", "ward_dose_logs", "patient_id", "patients", "id"),
    ("fk_ward_dose_logs_visit_id", "ward_dose_logs", "visit_id", "visits", "id"),
    # Lab & Radiology
    ("fk_lab_orders_patient_id", "lab_orders", "patient_id", "patients", "id"),
    ("fk_lab_orders_visit_id", "lab_orders", "visit_id", "visits", "id"),
    ("fk_lab_results_lab_order_id", "lab_results", "lab_order_id", "lab_orders", "id"),
    ("fk_lab_results_patient_id", "lab_results", "patient_id", "patients", "id"),
    ("fk_lab_results_visit_id", "lab_results", "visit_id", "visits", "id"),
    ("fk_radiology_orders_patient_id", "radiology_orders", "patient_id", "patients", "id"),
    ("fk_radiology_orders_visit_id", "radiology_orders", "visit_id", "visits", "id"),
    ("fk_radiology_reports_radiology_order_id", "radiology_reports", "radiology_order_id", "radiology_orders", "id"),
    ("fk_radiology_reports_patient_id", "radiology_reports", "patient_id", "patients", "id"),
    ("fk_radiology_reports_visit_id", "radiology_reports", "visit_id", "visits", "id"),
    # Beds & Admissions & Tasks
    ("fk_beds_current_patient_id", "beds", "current_patient_id", "patients", "id"),
    ("fk_beds_current_admission_id", "beds", "current_admission_id", "admissions", "id"),
    ("fk_beds_reserved_for_patient_id", "beds", "reserved_for_patient_id", "patients", "id"),
    ("fk_bed_events_bed_id", "bed_events", "bed_id", "beds", "id"),
    ("fk_bed_events_patient_id", "bed_events", "patient_id", "patients", "id"),
    ("fk_bed_events_admission_id", "bed_events", "admission_id", "admissions", "id"),
    ("fk_bed_events_actor_id", "bed_events", "actor_id", "user_accounts", "id"),
    ("fk_admissions_patient_id", "admissions", "patient_id", "patients", "id"),
    ("fk_admissions_visit_id", "admissions", "visit_id", "visits", "id"),
    ("fk_admissions_bed_id", "admissions", "bed_id", "beds", "id"),
    ("fk_hospital_tasks_bed_id", "hospital_tasks", "bed_id", "beds", "id"),
    ("fk_hospital_tasks_admission_id", "hospital_tasks", "admission_id", "admissions", "id"),
    ("fk_hospital_tasks_patient_id", "hospital_tasks", "patient_id", "patients", "id"),
    # ICU
    ("fk_icu_readings_bed_id", "icu_readings", "bed_id", "beds", "id"),
    ("fk_icu_readings_admission_id", "icu_readings", "admission_id", "admissions", "id"),
    ("fk_icu_readings_patient_id", "icu_readings", "patient_id", "patients", "id"),
    ("fk_icu_readings_visit_id", "icu_readings", "visit_id", "visits", "id"),
    ("fk_icu_alarms_bed_id", "icu_alarms", "bed_id", "beds", "id"),
    ("fk_icu_alarms_admission_id", "icu_alarms", "admission_id", "admissions", "id"),
    ("fk_icu_alarms_reading_id", "icu_alarms", "reading_id", "icu_readings", "id"),
    ("fk_icu_alarms_patient_id", "icu_alarms", "patient_id", "patients", "id"),
    ("fk_icu_alarms_visit_id", "icu_alarms", "visit_id", "visits", "id"),
    ("fk_icu_nursing_reports_bed_id", "icu_nursing_reports", "bed_id", "beds", "id"),
    ("fk_icu_nursing_reports_patient_id", "icu_nursing_reports", "patient_id", "patients", "id"),
    ("fk_icu_nursing_reports_visit_id", "icu_nursing_reports", "visit_id", "visits", "id"),
    ("fk_icu_handovers_bed_id", "icu_handovers", "bed_id", "beds", "id"),
    ("fk_icu_handovers_patient_id", "icu_handovers", "patient_id", "patients", "id"),
    ("fk_icu_handovers_visit_id", "icu_handovers", "visit_id", "visits", "id"),
    ("fk_icu_handovers_from_nurse_id", "icu_handovers", "from_nurse_id", "user_accounts", "id"),
    # Notifications
    ("fk_notification_messages_recipient_user_id", "notification_messages", "recipient_user_id", "user_accounts", "id"),
    ("fk_notification_messages_recipient_patient_id", "notification_messages", "recipient_patient_id", "patients", "id"),
)


def _sync_url(raw_url: str) -> str:
    return raw_url.replace("+asyncpg", "+psycopg2").replace("+aiosqlite", "")


def check_orphans(database_url: str) -> dict[str, int]:
    """Return mapping of fk_name -> orphan count (non-zero entries only)."""
    engine = create_engine(_sync_url(database_url))
    orphans: dict[str, int] = {}
    try:
        insp = inspect(engine)
        existing_tables = set(insp.get_table_names())
        with engine.connect() as conn:
            for fk_name, child_table, child_col, parent_table, parent_col in PLANNED_FKS:
                if child_table not in existing_tables or parent_table not in existing_tables:
                    continue
                cnt = conn.execute(
                    text(
                        f'SELECT COUNT(*) FROM "{child_table}" c '
                        f'WHERE c."{child_col}" IS NOT NULL '
                        f'AND NOT EXISTS (SELECT 1 FROM "{parent_table}" p '
                        f'WHERE p."{parent_col}" = c."{child_col}")'
                    )
                ).scalar_one()
                if cnt > 0:
                    orphans[fk_name] = int(cnt)
    finally:
        engine.dispose()
    return orphans


def main() -> int:
    parser = argparse.ArgumentParser(description="Check planned FK relationships for orphan rows.")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    args = parser.parse_args()

    db_url = args.database_url.strip()
    if not db_url:
        backend_dir = Path(__file__).resolve().parents[1] / "backend"
        sys.path.insert(0, str(backend_dir))
        os.environ.setdefault("APP_ENV", "development")
        from app.core.config import settings

        db_url = settings.DATABASE_URL

    try:
        orphans = check_orphans(db_url)
    except Exception as exc:
        print(f"ERROR: Could not check orphans against database: {exc}", file=sys.stderr)
        return 2

    if orphans:
        print("ORPHAN ROWS DETECTED (aborting FK migration; resolve manually):", file=sys.stderr)
        for fk_name, count in orphans.items():
            print(f"  {fk_name}: {count} orphan row(s)", file=sys.stderr)
        return 1

    print(f"OK: 0 orphan rows across {len(PLANNED_FKS)} planned foreign-key relationships.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
