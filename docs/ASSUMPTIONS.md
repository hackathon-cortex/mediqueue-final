# Assumptions & Open Decision Defaults

This file records the simplest compliant defaults chosen where `HMS_Workflow_and_Architecture.pdf` leaves options open (Section 21 and implementation details).

1. **Specification File Location:** Kept original `HMS_Workflow_and_Architecture.pdf` at repo root and copied to `docs/HMS_Workflow_and_Architecture.pdf` so `docs/` references remain valid.
2. **Phone-Based Patient ID & Family Suffix:** Patients receive a unique sequential `patient_code` (`PAT-000001` via Postgres sequence) *and* a phone-based `family_code` (`+91XXXXXXXXXX-01`, `-02`, etc.) so both unique ID backbone and family-member lookup by phone number work seamlessly.
3. **Insurance / TPA Billing (Spec 13.4 & 21):** Treated as a future phase per Section 13.4; `insurance` is supported as a recorded payment/coverage reference mode on bills without full TPA claim adjudication workflows.
4. **Radiology Image Storage (Spec 21):** Implemented via the `StorageService` interface storing report metadata and image object references (local filesystem by default in dev, S3/MinIO toggled via `STORAGE_BACKEND=s3`).
5. **Lab & Radiology Device Integration (Spec 21):** Manual entry for raw lab values and radiology observations in v1, with deterministic AI calculation/measurement interfaces ready for future analyzer/PACS feeds.
6. **Biometric Attendance & Login:** Abstracted behind device API key authentication (`POST /attendance/biometric`) and a biometric token verification stub on `POST /auth/login`.
7. **Patient OTP in Development:** OTP codes are generated securely, stored hashed/expiring in Redis (or DB fallback in unit tests), and logged to backend console in `development` mode.
8. **Payment & Messaging Providers:** Razorpay + Mock gateway behind `PaymentGateway` interface; WhatsApp & Email behind provider interfaces with working mock implementations logged to DB/console.
9. **Test Execution:** Supports running against PostgreSQL (via Docker Compose or local Postgres) as well as isolated async test fixtures configurable via `TEST_DATABASE_URL`.
10. **Doctor Identifier Alignment (M4/M5):** Scheduling and appointment endpoints (`GET /doctors/{id}/slots`, `PUT /doctors/{id}/duty-status`, `GET /queue?doctor=`, `POST /doctors/{id}/next-patient`) consistently use the doctor's `Staff.id` UUID as `doctor_id`, auto-initializing a `DoctorProfile` on demand with a default `15`-minute slot duration and `09:00–13:00` OPD window if no custom roster is configured yet.
11. **Queue Priority Ordering (M5):** Consultation queue sorts strictly by `(priority_rank ASC, token_number ASC)` where `critical / emergency = 0`, `report_review = 1`, `urgent = 2`, and `fresh / walk_in = 3`.
12. **WebSocket Fan-Out (M5):** `/ws/queue` subscribes to Redis pub/sub channel `ws:queue` when Redis is reachable and falls back to `LocalWebSocketHub` in single-node/dev/test runs without Redis.
