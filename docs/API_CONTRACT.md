# Roshan Multispeciality Hospital HMS — API Contract

OpenAPI Version: `3.1.0` · App Version: `0.1.0`

## WebSocket Channels
- `ws://<host>/ws/queue` — Live OPD queue & wait-time updates (Redis pub/sub `ws:queue` with `LocalWebSocketHub` fallback; Bearer JWT auth requiring `queue:read`; role-scoped so `doctor` receives only their own `doctor_id` updates and `patient` receives only their own `patient_id` items with minimal fields)
- `ws://<host>/ws/beds` — Live inpatient bed board & occupancy updates (Bearer JWT auth requiring `beds:read`)
- `ws://<host>/ws/alarms` — Live ICU physiological alarm, monitor-offline & emergency code broadcasts (Bearer JWT auth requiring `icu:read`; sends persisted active/escalated alarms snapshot immediately on connect/reconnect)
- `ws://<host>/ws/admin` — Live Admin Command Centre overview updates (Bearer JWT auth requiring `admin:overview`)
- `ws://<host>/ws/slots` — Live doctor schedule slot updates: `slot_held`, `slot_booked`, and `slot_released` events (Bearer JWT auth requiring `scheduling:read`, `appointments:read`, or `appointments:read_own`)

## REST Endpoints (`/api/v1`)

| Method | Path | Summary | Auth |
|---|---|---|---|
| `POST` | `/api/v1/accounting/sync` | Accounting Sync | Bearer JWT |
| `GET` | `/api/v1/admin/approvals` | List Discount Approvals | Bearer JWT |
| `GET` | `/api/v1/admin/overview` | Get Admin Overview | Bearer JWT |
| `POST` | `/api/v1/admissions` | Create Admission | Bearer JWT |
| `GET` | `/api/v1/admissions` | List Admissions | Bearer JWT |
| `POST` | `/api/v1/admissions/{admission_id}/discharge` | Discharge Admission | Bearer JWT |
| `GET` | `/api/v1/admissions/{admission_id}/billing-preview` | Running IPD/ICU Statement Preview (not an invoice) | Bearer JWT |
| `GET` | `/api/v1/admissions/{admission_id}/discharge-pdf` | Download Discharge Pdf | Bearer JWT |
| `POST` | `/api/v1/ai/results/calculate` | Ai Calculate Lab Results | Bearer JWT |
| `POST` | `/api/v1/ai/triage` | Assess Triage | Bearer JWT |
| `GET` | `/api/v1/analytics/{dashboard}` | Get Analytics Dashboard | Bearer JWT |
| `GET` | `/api/v1/analytics/{dashboard}/export` | Export Analytics Dashboard | Bearer JWT |
| `POST` | `/api/v1/appointments` | Book Appointment | Bearer JWT |
| `POST` | `/api/v1/appointments/{appointment_id}/cancel` | Cancel Appointment | Bearer JWT |
| `POST` | `/api/v1/attendance/biometric` | Biometric Attendance | Public / Signature / Device Key |
| `GET` | `/api/v1/attendance/reports` | Attendance Reports | Bearer JWT |
| `GET` | `/api/v1/audit-logs` | List Audit Logs | Bearer JWT |
| `POST` | `/api/v1/auth/change-password` | Change Password | Bearer JWT |
| `POST` | `/api/v1/auth/login` | Login | Public / Signature / Device Key |
| `POST` | `/api/v1/auth/logout` | Logout & Revoke Token Family | Bearer JWT or Refresh Token |
| `GET` | `/api/v1/auth/me` | Me | Bearer JWT |
| `POST` | `/api/v1/auth/otp` | Otp Action | Public / Signature / Device Key |
| `POST` | `/api/v1/auth/refresh` | Refresh | Public / Signature / Device Key |
| `POST` | `/api/v1/auth/signup` | Signup Patient | Public / Signature / Device Key |
| `POST` | `/api/v1/ws/ticket` | Create Single-Use WS Ticket | Bearer JWT |
| `GET` | `/api/v1/beds` | List Beds | Bearer JWT |
| `POST` | `/api/v1/beds` | Create Bed | Bearer JWT |
| `GET` | `/api/v1/beds/metrics` | Get Metrics | Bearer JWT |
| `POST` | `/api/v1/beds/run-daily-charges` | Trigger Daily Charges | Bearer JWT |
| `GET` | `/api/v1/beds/suggest` | Suggest Beds | Bearer JWT |
| `POST` | `/api/v1/beds/transfer` | Transfer Bed | Bearer JWT |
| `GET` | `/api/v1/beds/waiting-list` | Waiting List | Bearer JWT |
| `POST` | `/api/v1/beds/{bed_id}/check-in` | Check In Bed | Bearer JWT |
| `POST` | `/api/v1/beds/{bed_id}/reserve` | Reserve Bed | Bearer JWT |
| `PUT` | `/api/v1/beds/{bed_id}/status` | Update Bed Status | Bearer JWT |
| `GET` | `/api/v1/bills` | List Bills | Bearer JWT |
| `GET` | `/api/v1/bills/{bill_id}` | Get Bill | Bearer JWT |
| `POST` | `/api/v1/bills/{bill_id}/discounts` | Request Discount | Bearer JWT |
| `POST` | `/api/v1/bills/{bill_id}/invoice` | Generate Invoice | Bearer JWT |
| `POST` | `/api/v1/bills/{bill_id}/items` | Add Bill Item | Bearer JWT |
| `POST` | `/api/v1/bills/{bill_id}/refund` | Create Refund | Bearer JWT |
| `POST` | `/api/v1/consultations` | Create Consultation | Bearer JWT |
| `PUT` | `/api/v1/discounts/{discount_id}/decision` | Decide Discount | Bearer JWT |
| `GET` | `/api/v1/doctors` | List Doctors Public | Bearer JWT |
| `GET` | `/api/v1/doctors/{doctor_id}/covering-suggestion` | Get Covering Suggestions | Bearer JWT |
| `PUT` | `/api/v1/doctors/{doctor_id}/duty-status` | Set Duty Status | Bearer JWT |
| `POST` | `/api/v1/doctors/{doctor_id}/leaves` | Create Leave | Bearer JWT |
| `POST` | `/api/v1/doctors/{doctor_id}/next-patient` | Call Next Patient | Bearer JWT |
| `PUT` | `/api/v1/doctors/{doctor_id}/profile` | Upsert Doctor Profile | Bearer JWT |
| `POST` | `/api/v1/doctors/{doctor_id}/rosters` | Create Roster | Bearer JWT |
| `GET` | `/api/v1/doctors/{doctor_id}/schedule` | Get Doctor Schedule | Bearer JWT |
| `GET` | `/api/v1/doctors/{doctor_id}/slots` | Get Available Slots | Bearer JWT |
| `GET` | `/api/v1/feedback` | List Feedback | Bearer JWT |
| `POST` | `/api/v1/feedback` | Submit Feedback | Bearer JWT |
| `PUT` | `/api/v1/feedback/{feedback_id}/resolve` | Resolve Feedback | Bearer JWT |
| `POST` | `/api/v1/handover` | Create Handover | Bearer JWT |
| `GET` | `/api/v1/handover` | List Handovers | Bearer JWT |
| `POST` | `/api/v1/handover/{handover_id}/ack` | Ack Handover | Bearer JWT |
| `GET` | `/api/v1/health` | Health Check | Public / Signature / Device Key |
| `POST` | `/api/v1/icu/alarms/check-escalations` | Trigger Escalations | Bearer JWT |
| `GET` | `/api/v1/icu/alerts` | List Alerts | Bearer JWT |
| `POST` | `/api/v1/icu/alerts/{alarm_id}/ack` | Ack Alert | Bearer JWT |
| `POST` | `/api/v1/icu/emergency-codes` | Trigger Code | Bearer JWT |
| `POST` | `/api/v1/icu/monitors/check-stale` | Check Stale Monitors | Bearer JWT |
| `POST` | `/api/v1/icu/readings` | Create Reading | Bearer JWT |
| `GET` | `/api/v1/icu/rounds` | Get Rounds | Bearer JWT |
| `GET` | `/api/v1/icu/thresholds` | Get Thresholds | Bearer JWT |
| `PUT` | `/api/v1/icu/thresholds` | Put Thresholds | Bearer JWT |
| `POST` | `/api/v1/inventory/medicines` | Upsert Medicine | Bearer JWT |
| `GET` | `/api/v1/inventory/purchase-orders` | List Pos | Bearer JWT |
| `POST` | `/api/v1/inventory/purchase-orders` | Create Po | Bearer JWT |
| `POST` | `/api/v1/inventory/purchase-orders/{po_id}/receive` | Receive Po | Bearer JWT |
| `POST` | `/api/v1/inventory/returns` | Stock Return | Bearer JWT |
| `GET` | `/api/v1/inventory/stock` | Get Stock | Bearer JWT |
| `POST` | `/api/v1/inventory/write-offs` | Stock Write Off | Bearer JWT |
| `GET` | `/api/v1/invoices/{invoice_id}/pdf` | Download Invoice Pdf | Bearer JWT |
| `GET` | `/api/v1/lab/catalog` | Get Catalog | Bearer JWT |
| `POST` | `/api/v1/lab/catalog` | Upsert Catalog Test | Bearer JWT |
| `POST` | `/api/v1/lab/orders` | Create Order | Bearer JWT |
| `GET` | `/api/v1/lab/orders` | List Orders | Bearer JWT |
| `GET` | `/api/v1/lab/orders/{order_id}/barcode-pdf` | Download Barcode Pdf | Bearer JWT |
| `POST` | `/api/v1/lab/orders/{order_id}/publish` | Publish Report | Bearer JWT |
| `POST` | `/api/v1/lab/orders/{order_id}/results` | Enter Raw Results | Bearer JWT |
| `POST` | `/api/v1/lab/orders/{order_id}/sample` | Collect Sample | Bearer JWT |
| `POST` | `/api/v1/lab/orders/{order_id}/verify` | Verify Results | Bearer JWT |
| `GET` | `/api/v1/notifications` | List Notifications | Bearer JWT |
| `GET` | `/api/v1/notifications/templates` | Get Templates | Bearer JWT |
| `PUT` | `/api/v1/notifications/templates` | Upsert Template | Bearer JWT |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | Mark Read | Bearer JWT |
| `POST` | `/api/v1/notify/email` | Send Email | Bearer JWT |
| `POST` | `/api/v1/notify/whatsapp` | Send Whatsapp | Bearer JWT |
| `POST` | `/api/v1/nursing/reports` | Create Nursing Report | Bearer JWT |
| `GET` | `/api/v1/nursing/reports` | List Nursing Reports | Bearer JWT |
| `POST` | `/api/v1/patients` | Create Patient | Bearer JWT |
| `GET` | `/api/v1/patients` | Search Patients (>=3 char filter for staff, paginated, `X-Total-Count`, role-minimised) | Bearer JWT |
| `POST` | `/api/v1/patients/claim` | Claim Patient Record | Bearer JWT |
| `POST` | `/api/v1/patients/merge` | Merge Temporary Patient | Bearer JWT |
| `GET` | `/api/v1/patients/reported-updates` | List Reported Updates | Bearer JWT |
| `POST` | `/api/v1/patients/reported-updates/{update_id}/decision` | Decide Reported Update | Bearer JWT |
| `POST` | `/api/v1/patients/temporary` | Create Temporary Patient | Bearer JWT |
| `GET` | `/api/v1/patients/{patient_id}` | Get Patient (`PatientRead` for clinical/own; `PatientSummary` for support roles) | Bearer JWT |
| `PATCH` | `/api/v1/patients/{patient_id}` | Update Patient | Bearer JWT |
| `POST` | `/api/v1/patients/{patient_id}/aliases` | Add Patient Alias | Bearer JWT |
| `GET` | `/api/v1/patients/{patient_id}/history` | Get Patient History | Bearer JWT |
| `POST` | `/api/v1/patients/{patient_id}/phone-change/confirm` | Confirm Phone Change | Bearer JWT |
| `POST` | `/api/v1/patients/{patient_id}/phone-change/request` | Request Phone Change | Bearer JWT |
| `POST` | `/api/v1/patients/{patient_id}/renew` | Renew Patient Registration | Bearer JWT |
| `POST` | `/api/v1/payments/cash` | Record Counter Payment | Bearer JWT |
| `POST` | `/api/v1/payments/create-order` | Create Payment Order | Bearer JWT |
| `POST` | `/api/v1/payments/webhook` | Payment Webhook | Public / Signature / Device Key |
| `POST` | `/api/v1/pharmacy/walk-in-sales` | Walk In Sale | Bearer JWT |
| `POST` | `/api/v1/pharmacy/ward-orders` | Create Ward Order | Bearer JWT |
| `POST` | `/api/v1/pharmacy/ward-orders/{order_id}/dose` | Log Ward Dose | Bearer JWT |
| `GET` | `/api/v1/pharmacy/worklist` | Pharmacy Worklist | Bearer JWT |
| `POST` | `/api/v1/prescriptions` | Create Prescription | Bearer JWT |
| `GET` | `/api/v1/prescriptions` | List Prescriptions | Bearer JWT |
| `POST` | `/api/v1/prescriptions/{prescription_id}/dispense` | Dispense Prescription | Bearer JWT |
| `POST` | `/api/v1/prescriptions/{prescription_id}/items/{item_id}/approve-substitute` | Approve Substitute | Bearer JWT |
| `POST` | `/api/v1/prescriptions/{prescription_id}/override-safety` | Override Prescription Safety | Bearer JWT |
| `POST` | `/api/v1/prescriptions/{prescription_id}/revise` | Revise Prescription | Bearer JWT |
| `GET` | `/api/v1/queue` | Get Queue | Bearer JWT |
| `POST` | `/api/v1/queue/{token_id}/return` | Return Wrong Assignment | Bearer JWT |
| `GET` | `/api/v1/radiology/modalities` | Get Modalities | Bearer JWT |
| `POST` | `/api/v1/radiology/modalities` | Upsert Modality | Bearer JWT |
| `POST` | `/api/v1/radiology/orders` | Create Order | Bearer JWT |
| `GET` | `/api/v1/radiology/orders` | List Orders | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/arrival-check` | Arrival Check | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/images` | Upload Image | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/publish` | Publish Report | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/report-draft` | Submit Draft | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/scan` | Mark Scanned | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/schedule` | Schedule Order | Bearer JWT |
| `POST` | `/api/v1/radiology/orders/{order_id}/verify` | Verify Report | Bearer JWT |
| `GET` | `/api/v1/radiology/slots` | Get Modality Slots | Bearer JWT |
| `GET` | `/api/v1/reports/schedule` | Get Scheduled Reports | Bearer JWT |
| `POST` | `/api/v1/reports/schedule` | Schedule Report | Bearer JWT |
| `GET` | `/api/v1/reports/trends` | Get Report Trends | Bearer JWT |
| `POST` | `/api/v1/reports/{report_id}/review` | Review Report | Bearer JWT |
| `GET` | `/api/v1/review-queue` | Get Review Queue | Bearer JWT |
| `GET` | `/api/v1/roles` | List Roles | Bearer JWT |
| `PUT` | `/api/v1/roles/{role_id}/permissions` | Set Role Permissions | Bearer JWT |
| `POST` | `/api/v1/rosters` | Create Roster | Bearer JWT |
| `GET` | `/api/v1/rosters` | Get Rosters | Bearer JWT |
| `GET` | `/api/v1/settings` | Get Settings List | Bearer JWT |
| `PUT` | `/api/v1/settings` | Update Setting | Bearer JWT |
| `GET` | `/api/v1/settings/operational` | Get Operational Settings | Bearer JWT |
| `PUT` | `/api/v1/settings/operational` | Update Operational Settings | Bearer JWT |
| `GET` | `/api/v1/shifts` | List Shifts | Bearer JWT |
| `POST` | `/api/v1/shifts/close` | Close Shift | Bearer JWT |
| `POST` | `/api/v1/shifts/open` | Open Shift | Bearer JWT |
| `GET` | `/api/v1/staff` | List Staff | Bearer JWT |
| `POST` | `/api/v1/staff` | Create Staff | Bearer JWT |
| `POST` | `/api/v1/staff/leaves` | Submit Leave | Bearer JWT |
| `GET` | `/api/v1/staff/leaves` | Get Leaves | Bearer JWT |
| `PUT` | `/api/v1/staff/leaves/{leave_id}/decision` | Decide Leave | Bearer JWT |
| `GET` | `/api/v1/staff/leaves/{leave_id}/substitutes` | Get Leave Substitutes | Bearer JWT |
| `GET` | `/api/v1/staff/{staff_id}` | Get Staff | Bearer JWT |
| `PATCH` | `/api/v1/staff/{staff_id}` | Update Staff | Bearer JWT |
| `DELETE` | `/api/v1/staff/{staff_id}` | Delete Staff | Bearer JWT |
| `GET` | `/api/v1/tariffs` | List Tariffs | Bearer JWT |
| `POST` | `/api/v1/tariffs` | Upsert Tariff (appends `TariffPriceVersion` on change) | Bearer JWT |
| `GET` | `/api/v1/tariffs/bed-rates` | Bed-Type Rates & Open Admissions on Older Snapshot | Bearer JWT |
| `GET` | `/api/v1/tariffs/{tariff_id}/prices` | List Tariff Price History | Bearer JWT |
| `POST` | `/api/v1/tariffs/{tariff_id}/prices` | Append New Tariff Price Version (today/future only) | Bearer JWT |
| `POST` | `/api/v1/tasks` | Create Task | Bearer JWT |
| `GET` | `/api/v1/tasks` | List Tasks | Bearer JWT |
| `PUT` | `/api/v1/tasks/{task_id}/status` | Update Task Status | Bearer JWT |
| `PATCH` | `/api/v1/triage/{triage_id}/override` | Override Or Confirm Triage | Bearer JWT |
| `GET` | `/api/v1/visits` | List Visits (enriched with `appointment_id`, `scheduled_date`, `scheduled_time`, `hold_expires_at`) | Bearer JWT |
| `POST` | `/api/v1/visits/{visit_id}/cancel` | Cancel Visit (atomic cascading cancel, returns `CancellationSummaryResponse`; `409` on repeat) | Bearer JWT |
| `GET` | `/api/v1/visits/{visit_id}/cancellation-preview` | Preview Refund Amount & Eligibility (`CancellationPreviewResponse`) | Bearer JWT |
| `POST` | `/api/v1/visits/{visit_id}/check-in` | Check In Visit | Bearer JWT |
| `POST` | `/api/v1/visits/{visit_id}/refer` | Refer Patient | Bearer JWT |
| `GET` | `/api/v1/visits/{visit_id}/summary` | Get Visit Summary | Bearer JWT |
| `POST` | `/api/v1/visits/{visit_id}/vitals` | Record Vitals | Bearer JWT |
| `GET` | `/api/v1/visits/{visit_id}/vitals` | Get Vitals | Bearer JWT |
