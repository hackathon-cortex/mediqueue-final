# Roshan Multispeciality Hospital — Per-Role Operational User Guides

All portals run at `/en`, `/hi`, or `/gu` with a live language switcher in the header. Every write and clinical read is recorded in `audit_logs`. When real-time WebSocket connectivity drops, a persistent **Real-time connection lost** banner (`wsDisconnectedBanner`) appears at the top of the workspace; if an outage exceeds 2 minutes, switch to the **Hospital Downtime SOP** ([DOWNTIME_PROCEDURE.md](../DOWNTIME_PROCEDURE.md)) and printable forms at `/<locale>/downtime`.

## 1. Front Desk (`front_desk@roshanhospital.in`) — `/reception`, `/kiosk` & `/downtime`
1. **Patient Lookup, Shared Phones & Aliases:** Search by mobile phone (multiple family members may share one phone number), `PAT-YYMMDD-0001`, `REG-YYMMDD-0001`, `TMP-YYMMDD-0001`, old ID / alias, or name. Registering a new patient issues an IST daily `PAT-YYMMDD-0001` ID and a separate 6-month `REG-YYMMDD-0001` registration certificate. Use **Add Old ID Alias** to link legacy hospital numbers or downtime codes (`TMP-DT-*`) without altering medical history.
2. **Registration Renewal & Urgent Profile Updates:** If a patient's 6-month registration is expired (`registrationExpiredBanner`), click **Renew & Reconfirm** (`POST /patients/{id}/renew`) to verify phone, address, allergies, chronic conditions, and current medicines and issue a fresh `REG-` validity window before booking. Use **Urgent Update** for immediate contact/clinical background edits.
3. **Temporary Emergency IDs (`TMP-`) & Merge:** For unidentified/unconscious emergency arrivals, click **Quick Unknown Emergency (TMP)** (`POST /patients/temporary`) to generate `TMP-YYMMDD-0001` immediately. Once identity is verified, click **Merge Temporary Patient** (`POST /patients/merge`), select the target permanent `PAT-` record, and enter a mandatory merge reason.
4. **Symptom Intake, AI Triage & Booking:** Enter symptoms (`en`, `hi`, `gu`), review AI urgency (`routine`, `urgent`, `critical`) and click **Confirm** or **Override** (mandatory reason). Pick doctor and slot (held for `slot_hold_minutes`, default 10 min, synced live over `/ws/slots`), collect counter payment or create online payment order, and check patient in to issue queue token (`VIS-`).
5. **Returned Patients & Reassignment:** When a doctor returns a wrongly assigned patient (`returnedNotice`), click **Reassign Doctor** to route the visit to the correct doctor without charging a second consultation fee (original consultation payment is preserved).
6. **Downtime Mode:** Issue `TMP-DT-YYMMDD-###` offline slips from `/<locale>/downtime` (Form 1) and back-enter chronologically with `DOWNTIME_BACKENTRY` on recovery.

## 2. OPD Nurse (`opdnurse@roshanhospital.in`) — `/nurse`
1. Select checked-in visit from the list.
2. Enter BP, pulse, temperature, SpO2, weight, and nursing notes.
3. Critical vitals immediately flag red, alert the assigned doctor, and bump queue priority to `critical` (`rank 0`) ahead of fresh patients.
4. **Downtime Mode:** Record vitals with exact timestamps on Form 2 at `/<locale>/downtime`; escalate critical vitals verbally to the doctor/ER immediately and back-enter with `DOWNTIME_BACKENTRY` upon recovery.

## 3. Doctor (`doctor@roshanhospital.in`) — `/doctor`
1. Toggle duty status (`on_duty`, `on_call`, `off_duty`).
2. **Live Priority Queue & Starvation Boosts:** View `/ws/queue` (Critical -> Report-Review Returns -> Urgent / Referrals -> Fresh Appointments -> Walk-ins; long-waiting patients show **Wait-Time Boosted** badges per `queue_aging_config`) and click **Call Next Patient**.
3. **Wrong-Assignment Return & Specialist Referral:**
   - **Return (Wrong Assignment):** If a patient was booked to the wrong doctor/specialty (`POST /queue/{token_id}/return`), click **Return (Wrong Assignment)**, enter a mandatory reason, and either pick a target doctor or send the patient back to Reception for reassignment—wait-start time is preserved and no duplicate consultation fee is charged.
   - **Refer to Specialist:** To refer an active visit to another specialist (`POST /visits/{visit_id}/refer`), click **Refer to Specialist**, choose the target doctor, urgency, and clinical reason; the same `visit_id` is preserved and a new specialist token is issued.
4. **Consultations, Prescriptions & Safety Overrides:** Review patient summary/history, write diagnosis/notes, issue versioned prescriptions (`RX-` with generic name, daily dose mg, and automatic allergy/interaction/duplicate/dose safety alerts), order Lab (`LAB-`) and Radiology (`RAD-`) tests, and manage the Section 9 **Review Queue** + longitudinal trend comparisons.
   - **Blocking Safety Alert Override:** If a prescription triggers **SEVERE DRUG SAFETY ALERT — Dispensing Blocked**, pharmacy dispensing is blocked until you either revise the prescription or click **Override Safety Alert (Doctor)** (`POST /prescriptions/{id}/override-safety`) with a mandatory clinical justification.

## 4. Pharmacist (`pharmacist@roshanhospital.in`) — `/pharmacy`
1. Search prescription worklist by `RX-`, `PAT-`, or QR payload.
2. **Safety Alert Enforcement & FEFO Dispensing:** Dispense using atomic FEFO (First-Expiry-First-Out) batch allocation. If a prescription carries a blocking severe safety alert without a doctor override (`dispenseBlockedHint`), dispensing is blocked until the prescribing doctor records a clinical override (**Doctor Overridden** badge) or revises the prescription.
3. Propose substitutes (requires doctor approval before dispensing), record partial fills / buy-outside flags, manage PO/GRN stock batches, returns, write-offs, and walk-in pharmacy bills.
4. **Downtime Mode:** Log manual FEFO batch/expiry dispensing on paper against signed Form 3 orders; hold any severe allergy/dose conflict until doctor co-signs an override.

## 5. Laboratory Staff & Lab Doctor (`labstaff@...`, `labdoctor@...`) — `/lab`
1. **Lab Staff:** Collect sample (`SMP-`), print/download Code128 Barcode PDF, and enter **raw values only** (system rejects derived keys). Click **Run AI Calculation** (`lab-calc-v1`: eGFR, Friedewald LDL, Anion Gap, RBC indices).
2. **Lab Doctor:** Review any **UNVERIFIED** critical banners. Approve, Edit & Approve, or Reject (send back to re-entry or re-collection), then click **Publish Final Report** (unlocks patient view & triggers Section 9 review scheduling).
3. **Downtime Mode:** Label specimens with Name + `TMP-DT-YYMMDD-###` / `PAT-` ID and verbally telephone critical values immediately with read-back logging.

## 6. Radiology Staff & Radiologist (`radstaff@...`, `radiologist@...`) — `/radiology`
1. **Radiology Staff:** Book modality machine slot (`XRAY`, `USG`, `CT`, `MRI`), complete mandatory Arrival Safety Checklist (identity, contrast allergy check, pregnancy screen), complete scan (`ACC-` Accession ID), optionally upload imaging study (flag-controlled), and save draft + AI quantitative measurement assist (`rad-assist-v1`).
2. **Radiologist:** Verify (Approve, Edit & Approve, Reject) and Publish legal report (`report_published`).
3. **Downtime Mode:** Complete paper Arrival Safety Checklist prior to imaging and escalate urgent critical findings verbally to the ordering doctor.

## 7. Bed Manager & Housekeeping (`bedmanager@...`, `housekeeping@...`) — `/beds` & `/housekeeping`
1. View Live Bed Board (`/ws/beds`). Run Best-Fit suggestion by ward type and equipment (`oxygen`, `ventilator`, `monitor`), reserve beds for waiting-list admissions, and check patients in linking bedside Monitor ID.
2. Perform bed transfers (automatic split bed charges + cleaning task creation) and initiate inpatient discharge (requires billing clearance + generates Discharge Summary PDF).
3. **Housekeeping:** Mark bed cleaning / porter transport tasks `done`; a nurse or bed manager must verify before a `cleaning` bed transitions back to `available`.

## 8. ICU Nurse (`icunurse@roshanhospital.in`) — `/icu`
1. **Monitor Grid & Disconnected Warnings:** Monitor occupied ICU/HDU grid with live NEWS2 scores (`news2-v1`) and alarm stream (`/ws/alarms`, which automatically restores active/escalated alarms on reconnect). If the **Real-time connection lost** banner appears, switch immediately to manual 15-minute charting (Form 4 at `/<locale>/downtime`).
2. **Physiological Alarms, Monitor-Offline Watchdog & Repeating Escalations:**
   - Threshold breaches trigger alarms with live countdowns (default `120s` -> L1 on-call doctor -> L2 senior doctor + `CODE BLUE`).
   - If a monitored ICU/HDU bed receives no telemetry/reading past `monitor_stale_seconds` (default `180s`), a critical **Monitor Offline / Stale** alarm is raised (`POST /icu/monitors/check-stale`).
   - Unacknowledged L2 alarms emit repeating escalations every `escalation_repeat_seconds` (default `120s`, showing `Escalation Repeats` count) and dispatch **Fallback SMS/Call** alerts (`Fallback SMS/Call Dispatched`) after `fallback_after_escalations` (default `2`) repeats until **Acknowledge Alarm** is clicked.
3. **Ward-Dose Scan Verification:** Use the **Ward-Dose Scan Verification** panel (`POST /pharmacy/ward-orders/{order_id}/dose`) to scan the patient wristband/ID, scan the medicine barcode/name, enter dose quantity, and deduct FEFO stock directly onto the inpatient bill.
4. Record structured ICU nursing reports and SBAR shift handovers requiring incoming nurse acknowledgement.

## 9. Billing & Cashier (`billing@roshanhospital.in`) — `/billing`
1. Open cashier shift, inspect unified visit bill (`consult`, `pharmacy`, `lab`, `radiology`, `bed`, `procedure`), add charges, request discounts (mandatory reason; medicines/implants excluded by policy).
2. **Rebooked / Returned / Refund Indicators:** Watch for `Already paid on original booking` hints on reassigned/returned visits (prevents duplicate consultation charging), `Rebooked / Reassigned` badges, and `Refund / Credit Adjustment Required` badges on cancelled/adjusted visits.
3. Collect Cash/Card/UPI-QR/Insurance counter payments, advances, part-payments, or issue refunds. Generate sequential immutable invoices (`INV-` PDF; changes require Credit Note), close/reconcile cashier shift, and sync vouchers to Tally/accounting stub.
4. **Downtime Mode:** Issue pre-numbered paper cash receipts (Form 5 at `/<locale>/downtime`) and reconcile receipt serial numbers against shift cash/card/UPI totals during recovery.

## 10. Admin Command Centre (`admin@roshanhospital.in`) — `/admin`
- Levels supported: `super_admin`, `medical_director`, `operations_manager`, `finance_head`, `department_head`.
- Live Command Centre (`/admin/overview` + `/ws/admin`), 10 Recharts analytics dashboards (`patient_flow` .. `predictive` via `seasonal-forecast-v1`), PDF & Excel exports, discount approvals, doctor/staff rosters, leave approvals with patient reassignment, and biometric attendance overtime reports.
- **Operational & Clinical-Timing Limits (`GET/PUT /settings/operational`):** Configure `registration_validity_months` (default `6`), `slot_hold_minutes` (default `10`), `queue_aging_config` (`aging_step_minutes = 20`, `max_boost = 2`, `avg_consult_minutes = 12`), and `icu_timing_config` (`escalation_seconds = 120`, `escalation_repeat_seconds = 120`, `monitor_stale_seconds = 180`, `fallback_after_escalations = 2`) alongside physiological ICU thresholds (`REQUIRES CLINICAL SIGN-OFF`).
- Feedback resolution, Audit Log viewer, and **Downtime SOP & Forms** link (`/<locale>/downtime`).

## 11. Patient Portal PWA (`patient@roshanhospital.in`) — `/portal`
- Installable PWA (`manifest.json` + service worker) with OTP login, symptom triage booking, online payment, live OPD queue tracker (`/ws/queue` scoped strictly to own active tokens), `PAT-`/`REG-` registration identity & expiry view, verified-only lab/radiology reports, prescriptions, downloadable invoice PDFs, feedback form, and `en`/`hi`/`gu` language switcher.
