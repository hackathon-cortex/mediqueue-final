# Roshan Multispeciality Hospital — Per-Role Operational User Guides

All portals run at `/en`, `/hi`, or `/gu` with a live language switcher in the header. Every write and clinical read is recorded in `audit_logs`.

## 1. Front Desk (`front_desk@roshanhospital.in`) — `/reception` & `/kiosk`
1. **Patient Lookup / Registration:** Search by phone, `PAT-`, or name. New patients receive sequential `PAT-000001` IDs and automatic family suffixes (`-01`, `-02`) when sharing a phone number. Record allergies, chronic conditions, and current medications.
2. **Symptom Intake & AI Triage:** Enter symptoms (`en`, `hi`, `gu`), age, and red-flag vitals. Review AI urgency (`routine`, `urgent`, `critical`) and click **Confirm** or **Override** (mandatory clinical reason on override).
3. **Booking & Payment:** Pick doctor and available time slot (held for 10 min), trigger online order or counter payment (`/billing`), and check patient in to issue queue token (`VIS-`).

## 2. OPD Nurse (`opdnurse@roshanhospital.in`) — `/nurse`
1. Select checked-in visit from the list.
2. Enter BP, pulse, temperature, SpO2, weight, and nursing notes.
3. Critical vitals immediately flag red, alert the assigned doctor, and bump queue priority to `critical` ahead of fresh patients.

## 3. Doctor (`doctor@roshanhospital.in`) — `/doctor`
1. Toggle duty status (`on_duty`, `on_call`, `off_duty`).
2. View live priority queue (`/ws/queue`: Critical -> Report-Review Returns -> Appointments -> Walk-ins) and click **Call Next Patient**.
3. Review clinical summary & history, write diagnosis/notes, build versioned prescriptions (`RX-` with automatic allergy/interaction/duplicate/dose safety alerts), order Lab (`LAB-`) and Radiology (`RAD-`) tests, and manage the Section 9 **Review Queue** + longitudinal trend comparisons.

## 4. Pharmacist (`pharmacist@roshanhospital.in`) — `/pharmacy`
1. Search prescription worklist by `RX-`, `PAT-`, or QR payload.
2. Dispense using atomic FEFO (First-Expiry-First-Out) batch allocation; safety alerts display automatically.
3. Propose substitutes (requires doctor approval before dispensing), record partial fills / buy-outside flags, manage PO/GRN stock batches, returns, write-offs, and walk-in pharmacy bills.

## 5. Laboratory Staff & Lab Doctor (`labstaff@...`, `labdoctor@...`) — `/lab`
1. **Lab Staff:** Collect sample (`SMP-`), print/download Code128 Barcode PDF, and enter **raw values only** (system rejects derived keys). Click **Run AI Calculation** (`lab-calc-v1`: eGFR, Friedewald LDL, Anion Gap, RBC indices).
2. **Lab Doctor:** Review any **UNVERIFIED** critical banners. Approve, Edit & Approve, or Reject (send back to re-entry or re-collection), then click **Publish Final Report** (unlocks patient view & triggers Section 9 review scheduling).

## 6. Radiology Staff & Radiologist (`radstaff@...`, `radiologist@...`) — `/radiology`
1. **Radiology Staff:** Book modality machine slot (`XRAY`, `USG`, `CT`, `MRI`), complete mandatory Arrival Safety Checklist (identity, contrast allergy check, pregnancy screen), complete scan (`ACC-` Accession ID), optionally upload imaging study (flag-controlled), and save draft + AI quantitative measurement assist (`rad-assist-v1`).
2. **Radiologist:** Verify (Approve, Edit & Approve, Reject) and Publish legal report (`report_published`).

## 7. Bed Manager & Housekeeping (`bedmanager@...`, `housekeeping@...`) — `/beds` & `/housekeeping`
1. View Live Bed Board (`/ws/beds`). Run Best-Fit suggestion by ward type and equipment (`oxygen`, `ventilator`, `monitor`), reserve beds for waiting-list admissions, and check patients in linking bedside Monitor ID.
2. Perform bed transfers (automatic split bed charges + cleaning task creation) and initiate inpatient discharge (requires billing clearance + generates Discharge Summary PDF).
3. **Housekeeping:** Mark bed cleaning / porter transport tasks `done`; a nurse or bed manager must verify before a `cleaning` bed transitions back to `available`.

## 8. ICU Nurse (`icunurse@roshanhospital.in`) — `/icu`
1. Monitor occupied ICU/HDU grid with live NEWS2 scores (`news2-v1`) and alarm stream (`/ws/alarms`).
2. Threshold breaches trigger alarms with live escalation countdowns (default 120s -> L1 on-call doctor -> L2 senior doctor + `CODE BLUE`). Click **Acknowledge Alarm** to halt escalation.
3. Record structured ICU nursing reports/medications and SBAR shift handovers requiring incoming nurse acknowledgement.

## 9. Billing & Cashier (`billing@roshanhospital.in`) — `/billing`
1. Open cashier shift, inspect unified visit bill (`consult`, `pharmacy`, `lab`, `radiology`, `bed`, `procedure`), add charges, request discounts (mandatory reason; medicines/implants excluded by policy).
2. Collect Cash/Card/UPI-QR/Insurance counter payments, advances, part-payments, or issue refunds. Generate sequential immutable invoices (`INV-` PDF; changes require Credit Note), close/reconcile cashier shift, and sync vouchers to Tally/accounting stub.

## 10. Admin Command Centre (`admin@roshanhospital.in`) — `/admin`
- Levels supported: `super_admin`, `medical_director`, `operations_manager`, `finance_head`, `department_head`.
- Live Command Centre (`/admin/overview` + `/ws/admin`), 10 Recharts analytics dashboards (`patient_flow` .. `predictive` via `seasonal-forecast-v1`), PDF & Excel exports, discount approvals, doctor/staff rosters, leave approvals with patient reassignment, biometric attendance overtime reports, configurable thresholds (`REQUIRES CLINICAL SIGN-OFF`), feedback resolution, and Audit Log viewer.

## 11. Patient Portal PWA (`patient@roshanhospital.in`) — `/portal`
- Installable PWA (`manifest.json` + service worker) with OTP login, symptom triage booking, online payment, live OPD queue tracker, verified-only lab/radiology reports, prescriptions, downloadable invoice PDFs, feedback form, and `en`/`hi`/`gu` language switcher.
