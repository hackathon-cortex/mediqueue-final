# Roshan Multispeciality Hospital HMS — Downtime & Recovery Standard Operating Procedure (SOP)

This SOP defines the mandatory clinical, operational, and back-entry procedures when the HMS web application, backend API, PostgreSQL database, Redis pub/sub, or hospital LAN/power is unavailable.

---

## 1. Activation Criteria

Declare **HMS Downtime Mode** immediately when **any** of the following conditions occur for more than **2 minutes** (or immediately for emergency/ICU care):

1. **Power Outage / UPS Switchover Failure:** Server rack, reception terminals, or ward workstations lose power.
2. **Network / LAN / Wi-Fi Outage:** Workstations cannot reach the HMS frontend or backend API (`GET /api/v1/health` unreachable).
3. **Database or Redis Outage:** Backend returns `5xx` errors, timeouts, or fails to persist/retrieve patient, queue, or order records.
4. **Visible WebSocket Disconnection Warning:** A red/amber **Real-time connection lost** banner (`wsDisconnectedBanner`) persists across consoles (especially `/icu`, `/doctor`, `/reception`, `/beds`) and automatic reconnection fails, indicating live queue, bed, or alarm streams are paused.

**Authority to Declare & Stand Down:** Medical Director, Operations Manager, or Duty Admin Officer (or Charge Nurse in ICU/ER immediately for patient safety). Log exact downtime start and end timestamps in the Command Centre Downtime Register.

---

## 2. Printable Forms Access

Maintain redundant access to the 5 standardized paper fallback sheets:

1. **Digital Printable View (when browser/cached PWA or local workstation is up):**
   - Navigate to `/<locale>/downtime`:
     - English: `/en/downtime`
     - Hindi: `/hi/downtime`
     - Gujarati: `/gu/downtime`
   - Click **Print All Downtime Forms** (`printAllBtn`) to print the complete 5-form packet:
     1. **Downtime Registration & Token Slip**
     2. **Downtime OPD Vitals & Consultation Sheet**
     3. **Downtime Pharmacy, Lab & Radiology Orders**
     4. **Downtime ICU 15-Minute Vitals & Escalation Log**
     5. **Downtime Pre-Numbered Cash Receipt**
2. **Physical Pre-Printed Emergency Binder (zero-power/zero-network fallback):**
   - Each department (Reception, OPD Nursing, Doctor Desk, Pharmacy, Lab, Radiology, ICU, Billing/Cashier) maintains a **72-hour pre-printed binder** of the 5 forms above plus **pre-numbered carbon-copy cash receipt books**.
   - Every paper sheet must carry the patient's **Offline Temporary Code** (`TMP-DT-YYMMDD-###`, e.g. `TMP-DT-261221-001`) and **Back-Entry Marker: `DOWNTIME_BACKENTRY`**.

---

## 3. Paper Workflows by Department

### 3.1 Reception & Front Desk
- Issue sequential offline temporary codes formatted as **`TMP-DT-YYMMDD-###`** (reset daily by IST date `YYMMDD`, e.g., `TMP-DT-261221-001`, `002`, ...).
- Complete **Form 1 (Downtime Registration & Token Slip)** for every arriving patient:
  - Record full name, age, gender, mobile number (shared family numbers permitted), address, known allergies, chronic conditions, and current medications.
  - If the patient already has a known `PAT-` or `REG-` card, write both the existing `PAT-` ID and the downtime slip number `TMP-DT-YYMMDD-###` on the form.
  - Assign a handwritten department token number, urgency (`routine` / `urgent` / `emergency_er`), and target doctor/specialty.
  - Hand the tear-off/carbon token slip to the patient and route them to OPD Nursing (or directly to ER for red-flag emergencies).

### 3.2 OPD Nurse & Doctor
- **OPD Nurse:**
  - Record BP (systolic/diastolic), pulse, temperature, SpO2, weight, and nursing notes with exact clock time on **Form 2 (Downtime OPD Vitals & Consultation Sheet)**.
  - **Critical Vitals Protocol:** If SpO2 < 90%, systolic BP < 90 or > 180 mmHg, HR > 130 or < 40 bpm, or acute red-flag symptoms are observed, flag the chart **CRITICAL**, walk/escort the patient immediately to the consulting doctor/ER, and notify verbally.
- **Doctor:**
  - Document chief complaint, physical findings, SOAP notes, diagnosis, and disposition on **Form 2**.
  - Write prescriptions, lab tests, and radiology studies on **Form 3 (Downtime Pharmacy, Lab & Radiology Orders)** with date, time, doctor signature, and stamp.
  - **Mandatory Manual Allergy & Safety Check:** Before signing any prescription, verbally verify patient allergies and current medications against Form 1/Form 2 and perform manual high-alert dose/interaction verification. Document any deliberate high-risk clinical justification directly on Form 3.

### 3.3 Pharmacy & Medical Store
- Dispense only against signed **Form 3** orders carrying a valid `TMP-DT-YYMMDD-###` (or verified `PAT-`) identifier.
- **Manual Batch & FEFO Log:** Record medicine generic/brand name, batch number, expiry date, quantity dispensed, and unit price on the **Pharmacy Downtime Dispensing Register** following First-Expiry-First-Out (FEFO) shelf order.
- **Severe Safety Alert Double-Check:** Pharmacist must manually verify allergies, duplicate therapies, and pediatric/max daily doses (`daily_dose_mg`). For any severe allergy, major drug interaction, or excessive dose, **hold dispensing** until the prescribing doctor co-signs an explicit written clinical override on Form 3.

### 3.4 Laboratory & Radiology
- **Laboratory:**
  - Label every specimen tube/container with **two patient identifiers** (Full Name + `TMP-DT-YYMMDD-###` / `PAT-` ID), collection timestamp, and sample type.
  - Log specimen receipt and raw analyzer/manual values in the Lab Downtime Logbook.
  - **Urgent Verbal Escalation:** Any critical or panic lab value must be **verbally telephoned** immediately to the ordering doctor/ICU nurse (record caller, recipient, and read-back confirmation time).
- **Radiology:**
  - Complete the paper **Arrival & Safety Checklist** (identity verification, contrast allergy screening, pregnancy screening for applicable patients) before contrast/radiation exposure.
  - Record Accession/Log number and preliminary/final findings on paper. Urgent critical imaging findings require immediate **direct verbal escalation** to the treating doctor.

### 3.5 ICU & Bed Management
- **Manual 15-Minute Vitals Chart:** Whenever `/ws/alarms` is disconnected or bedside telemetry is offline, ICU nurses must chart HR, BP, SpO2, RR, temperature, consciousness (AVPU), supplemental O2, and calculated NEWS2 score **at least every 15 minutes** on **Form 4 (Downtime ICU 15-Minute Vitals & Escalation Log)** (and continuously/every 5 min for unstable patients).
- **Manual Escalation Timer & Phone Tree:**
  - On any physiological threshold breach (e.g., SpO2 < 90%, BP Sys < 90 or > 180, HR < 50 or > 120, RR < 10 or > 28, Temp > 39.0°C, or acute deterioration — *REQUIRES CLINICAL SIGN-OFF*), start a physical/wall stopwatch:
    - **0–120s (L0):** Bedside nurse intervention & bedside assessment.
    - **120s (L1):** Call **On-Call ICU Doctor** via hospital phone tree / intercom.
    - **240s (L2):** Call **Senior ICU Consultant** + announce **CODE BLUE** via overhead PA / dedicated emergency bell if unacknowledged.
    - **Repeat every 120s** until a doctor physically arrives or verbally acknowledges and signs Form 4.
- **Bed Board & Ward Doses:** Maintain the manual ward whiteboard for bed status (`occupied`, `cleaning`, `available`) and log every ward medication dose with two-staff/wristband verification.

### 3.6 Billing & Cashier
- Issue **pre-numbered carbon-copy paper cash receipts** (**Form 5 — Downtime Pre-Numbered Cash Receipt**) for every consultation, pharmacy, diagnostic, or advance payment collected.
- Record receipt serial number, `TMP-DT-YYMMDD-###` (or `PAT-`), patient name, service breakdown, payment mode (`Cash`, `Card Terminal`, `UPI QR` offline static/terminal slip), amount collected (`INR`), and cashier signature.
- Do not discard voided receipts—mark **VOID** across all copies and retain in the receipt book for shift reconciliation.

---

## 4. Recovery & Chronological Back-Entry SOP

Once power, network, PostgreSQL, Redis, and the HMS application are restored:

1. **Verify Stack Health:**
   - Confirm `GET /api/v1/health` returns healthy and check the live WebSocket indicator (`wsConnected` / `Live`) across `/reception`, `/doctor`, `/beds`, `/icu`, and `/admin`.
   - Trigger `POST /api/v1/icu/monitors/check-stale` and `POST /api/v1/icu/alarms/check-escalations` (or wait for the background monitor check) to clear/reconcile active ICU alarm state.
2. **Resolve Patient Identities (`TMP-DT-*` Registration & Merge):**
   - For **new unknown/emergency or unregistered downtime patients**, create a temporary or permanent record:
     - If identity is still unverified, create via `POST /api/v1/patients/temporary` (issues `TMP-YYMMDD-0001`).
     - If patient identity is confirmed and they are **new**, register via `POST /api/v1/patients` (issues `PAT-YYMMDD-0001` and `REG-YYMMDD-0001`) and attach the paper code `TMP-DT-YYMMDD-###` via `POST /api/v1/patients/{patient_id}/aliases`.
     - If the patient already exists in HMS (or was created as `TMP-` and later matched to an existing `PAT-` record), attach `TMP-DT-YYMMDD-###` via `POST /api/v1/patients/{patient_id}/aliases` **or** merge the temporary record via `POST /api/v1/patients/merge` (with mandatory `reason`).
3. **Chronological Back-Entry with `DOWNTIME_BACKENTRY` Marker:**
   - Enter all downtime paper records **strictly in chronological order** (by original paper event timestamp) so queue history, vitals trends, FEFO stock deductions, and billing ledgers remain consistent:
     1. **Reception:** Create visits/walk-ins/check-ins (`POST /api/v1/appointments`, `POST /api/v1/visits/{visit_id}/check-in`) and record `DOWNTIME_BACKENTRY` + original timestamp in notes.
     2. **OPD Nurse & ICU:** Enter recorded vitals (`POST /api/v1/visits/{visit_id}/vitals`, `POST /api/v1/icu/readings` with original `recorded_at`), nursing reports, and SBAR handovers with `"DOWNTIME_BACKENTRY"` in notes.
     3. **Doctor:** Enter consultations (`POST /api/v1/consultations`), prescriptions (`POST /api/v1/prescriptions`, including any written safety overrides via `POST /api/v1/prescriptions/{id}/override-safety`), and lab/radiology orders with `"DOWNTIME_BACKENTRY"` clinical notes.
     4. **Pharmacy:** Reconcile dispensed batches via `POST /api/v1/prescriptions/{id}/dispense` (or ward dose logs / walk-in sales) matching the exact physical batch numbers used during downtime.
     5. **Lab & Radiology:** Enter raw lab results, verify/publish reports, and log radiology arrival checklists/scans/reports with `"DOWNTIME_BACKENTRY"` remarks.
     6. **Beds & Housekeeping:** Apply bed admissions, transfers, discharges, and cleaning verifications in sequence.
4. **Cashier Receipt & Shift Reconciliation:**
   - Record all pre-numbered paper cash/card/UPI receipts (`POST /api/v1/payments/cash`) referencing the paper receipt serial number and `"DOWNTIME_BACKENTRY"` in `reference_number` / notes, and issue sequential digital invoices (`POST /api/v1/bills/{bill_id}/invoice`).
   - Reconcile total pre-numbered paper receipts (including voided slips) against physical cash drawer, card terminal batch totals, and UPI settlement logs when closing the cashier shift (`POST /api/v1/shifts/close`).
5. **Audit Sign-Off:**
   - Verify all back-entries appear in `/admin` **Audit Logs** (`GET /api/v1/audit-logs`).
   - Department heads (Reception, Nursing/ICU, Pharmacy, Lab/Radiology, Billing) and Operations Manager co-sign the **Downtime Recovery & Reconciliation Log** confirming zero missing `TMP-DT-YYMMDD-###` sheets and zero cash variance before archiving the paper binder.
