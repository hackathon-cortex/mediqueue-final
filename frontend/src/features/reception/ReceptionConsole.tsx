"use client";

import { Printer, RefreshCw, Search, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { DataTable, type ColumnDef } from "@/components/DataTable";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useWebSocket } from "@/lib/ws";

type PatientRead = components["schemas"]["PatientRead"];
type StaffRead = components["schemas"]["StaffRead"];
type SlotRead = components["schemas"]["SlotRead"];
type PatientHistoryResponse = components["schemas"]["PatientHistoryResponse"];
type AppointmentBookingResponse = components["schemas"]["AppointmentBookingResponse"];
type QueueTokenRead = components["schemas"]["QueueTokenRead"];
type TriageAssessmentRead = components["schemas"]["TriageAssessmentRead"];

const SYMPTOM_KEYS = [
  "fever",
  "cough",
  "chest_pain",
  "breathlessness",
  "headache",
  "abdominal_pain",
  "injury",
  "dizziness"
] as const;

function statusTone(status: string): StatusTone {
  if (status === "critical" || status === "emergency_er" || status === "blocked") {
    return "danger";
  }
  if (status === "urgent" || status === "held" || status === "hold") {
    return "warning";
  }
  if (
    status === "confirmed" ||
    status === "checked_in" ||
    status === "free" ||
    status === "ready" ||
    status === "called"
  ) {
    return "success";
  }
  return "info";
}

export function ReceptionConsole() {
  const t = useTranslations("reception");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const tMod = useTranslations("modules.reception");
  const { pushToast } = useToast();

  // Patient search & registration
  const [searchQuery, setSearchQuery] = useState("");
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [showRegister, setShowRegister] = useState(false);
  const [selectedPatient, setSelectedPatient] = useState<PatientRead | null>(null);
  const [history, setHistory] = useState<PatientHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Registration form fields
  const [regPhone, setRegPhone] = useState("");
  const [regSuffix, setRegSuffix] = useState("");
  const [regName, setRegName] = useState("");
  const [regAge, setRegAge] = useState("");
  const [regGender, setRegGender] = useState("male");
  const [regAddress, setRegAddress] = useState("");
  const [regBloodGroup, setRegBloodGroup] = useState("");
  const [regAllergies, setRegAllergies] = useState("");
  const [regConditions, setRegConditions] = useState("");
  const [regMedicines, setRegMedicines] = useState("");
  const [registering, setRegistering] = useState(false);

  // Doctors, slots & booking
  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [slotDate, setSlotDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slots, setSlots] = useState<SlotRead[]>([]);
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [selectedSlotId, setSelectedSlotId] = useState("");
  const [selectedSymptoms, setSelectedSymptoms] = useState<string[]>([]);
  const [chiefComplaint, setChiefComplaint] = useState("");
  const [bookingMode, setBookingMode] = useState<"online" | "walk_in" | "emergency">("online");
  const [queueType, setQueueType] = useState<"fresh" | "report_review">("fresh");
  const [urgency, setUrgency] = useState<"routine" | "urgent" | "critical">("routine");
  const [booking, setBooking] = useState(false);
  const [lastBooking, setLastBooking] = useState<AppointmentBookingResponse | null>(null);
  const [triage, setTriage] = useState<TriageAssessmentRead | null>(null);
  const [triageReason, setTriageReason] = useState("");
  const [triageBusy, setTriageBusy] = useState(false);

  // Live queue
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);

  const loadDoctors = useCallback(async () => {
    const { data } = await apiClient.GET("/api/v1/staff", {
      params: { query: { role: "doctor" } }
    });
    if (data && data.length > 0) {
      setDoctors(data);
      setSelectedDoctorId((prev) => prev || data[0].id);
    }
  }, []);

  const loadSlots = useCallback(async (doctorId: string, dateStr: string) => {
    if (!doctorId) return;
    setSlotsLoading(true);
    const { data } = await apiClient.GET("/api/v1/doctors/{doctor_id}/slots", {
      params: { path: { doctor_id: doctorId }, query: { date: dateStr } }
    });
    setSlots(data ?? []);
    setSelectedSlotId("");
    setSlotsLoading(false);
  }, []);

  const loadQueue = useCallback(async (doctorId: string, dateStr: string) => {
    if (!doctorId) return;
    setQueueLoading(true);
    const { data } = await apiClient.GET("/api/v1/queue", {
      params: { query: { doctor: doctorId, date: dateStr } }
    });
    setQueueItems(data?.items ?? []);
    setQueueLoading(false);
  }, []);

  const loadHistory = useCallback(async (patientId: string) => {
    setHistoryLoading(true);
    const { data } = await apiClient.GET("/api/v1/patients/{patient_id}/history", {
      params: { path: { patient_id: patientId } }
    });
    setHistory(data ?? null);
    setHistoryLoading(false);
  }, []);

  useEffect(() => {
    void loadDoctors();
  }, [loadDoctors]);

  useEffect(() => {
    if (selectedDoctorId) {
      void loadSlots(selectedDoctorId, slotDate);
      void loadQueue(selectedDoctorId, slotDate);
    }
  }, [selectedDoctorId, slotDate, loadSlots, loadQueue]);

  const { status: wsStatus } = useWebSocket("/ws/queue", {
    enabled: Boolean(selectedDoctorId),
    onMessage: () => {
      if (selectedDoctorId) {
        void loadQueue(selectedDoctorId, slotDate);
      }
    }
  });

  const handleSearch = async (e?: FormEvent) => {
    e?.preventDefault();
    setSearching(true);
    setSearchError(null);
    const { data, error } = await apiClient.GET("/api/v1/patients", {
      params: { query: searchQuery.trim() ? { q: searchQuery.trim() } : {} }
    });
    if (error) {
      setSearchError(tCommon("errorGeneric"));
    } else {
      setPatients(data ?? []);
    }
    setSearching(false);
  };

  useEffect(() => {
    void handleSearch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setRegistering(true);
    const allergies = regAllergies
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((substance) => ({ substance, severity: "moderate" as const }));
    const chronicConditions = regConditions
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const currentMedicines = regMedicines
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((name) => ({ name }));

    const { data, error } = await apiClient.POST("/api/v1/patients", {
      body: {
        phone: regPhone.trim(),
        family_suffix: regSuffix.trim() || null,
        full_name: regName.trim(),
        age: regAge ? Number(regAge) : null,
        gender: regGender,
        address: regAddress.trim() || null,
        blood_group: regBloodGroup.trim() || null,
        allergies,
        chronic_conditions: chronicConditions,
        current_medicines: currentMedicines
      }
    });
    setRegistering(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({
      title: t("patientRegistered"),
      description: `${data.patient_code} (${data.family_code})`,
      variant: "success"
    });
    setSelectedPatient(data);
    setShowRegister(false);
    setRegPhone("");
    setRegSuffix("");
    setRegName("");
    setRegAge("");
    setRegAllergies("");
    setRegConditions("");
    setRegMedicines("");
    void handleSearch();
    void loadHistory(data.id);
  };

  const handleCheckIn = async (visitId: string) => {
    const { error } = await apiClient.POST("/api/v1/visits/{visit_id}/check-in", {
      params: { path: { visit_id: visitId } }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("checkedInToast"), variant: "success" });
    if (selectedPatient) void loadHistory(selectedPatient.id);
    if (selectedDoctorId) void loadQueue(selectedDoctorId, slotDate);
  };

  const handleBook = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient) return;
    setBooking(true);
    const { data, error } = await apiClient.POST("/api/v1/appointments", {
      body: {
        patient_id: selectedPatient.id,
        doctor_id: selectedDoctorId || null,
        slot_id: bookingMode === "online" && selectedSlotId ? selectedSlotId : null,
        scheduled_date: slotDate,
        booking_mode: bookingMode,
        queue_type: bookingMode === "emergency" ? "emergency" : queueType,
        urgency: bookingMode === "emergency" ? "critical" : urgency,
        symptoms: selectedSymptoms,
        chief_complaint: chiefComplaint.trim() || null
      }
    });
    setBooking(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setLastBooking(data);
    pushToast({
      title: t("bookingSuccess"),
      description: data.visit.visit_code,
      variant: "success"
    });
    if (selectedDoctorId) {
      void loadSlots(selectedDoctorId, slotDate);
      void loadQueue(selectedDoctorId, slotDate);
    }
    void loadHistory(selectedPatient.id);
  };

  const handleCallNext = async () => {
    if (!selectedDoctorId) return;
    const { data, error } = await apiClient.POST(
      "/api/v1/doctors/{doctor_id}/next-patient",
      {
        params: { path: { doctor_id: selectedDoctorId }, query: { date: slotDate } }
      }
    );
    if (error || !data) {
      pushToast({ title: t("noQueue"), variant: "info" });
      return;
    }
    pushToast({
      title: t("calledNextToast"),
      description: data.token_display,
      variant: "success"
    });
    void loadQueue(selectedDoctorId, slotDate);
  };

  const queueCols: ColumnDef<QueueTokenRead>[] = [
    {
      key: "position",
      header: t("position"),
      render: (r) => <span className="font-semibold">#{r.position}</span>
    },
    {
      key: "token",
      header: t("tokenNumber"),
      render: (r) => <span className="font-mono font-bold">{r.token_display}</span>
    },
    {
      key: "urgency",
      header: t("urgencyLabel"),
      render: (r) => (
        <StatusBadge label={tStatus(r.urgency)} tone={statusTone(r.urgency)} />
      )
    },
    {
      key: "type",
      header: t("queueType"),
      render: (r) => <span className="text-xs uppercase">{r.queue_type}</span>
    },
    {
      key: "status",
      header: tCommon("actions"),
      render: (r) => (
        <StatusBadge label={tStatus(r.status)} tone={statusTone(r.status)} />
      )
    },
    {
      key: "wait",
      header: t("waitEst"),
      render: (r) => <span>{r.estimated_wait_minutes}</span>
    }
  ];

  const wsBadgeTone: StatusTone =
    wsStatus === "open" ? "success" : wsStatus === "connecting" ? "warning" : "neutral";
  const wsBadgeLabel =
    wsStatus === "open"
      ? tCommon("wsConnected")
      : wsStatus === "connecting"
        ? tCommon("wsConnecting")
        : tCommon("wsOffline");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        badge={<StatusBadge label={wsBadgeLabel} tone={wsBadgeTone} />}
      />

      {/* 1. Patient Lookup & Registration */}
      <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold">{t("searchTitle")}</h2>
          <button
            type="button"
            onClick={() => setShowRegister((v) => !v)}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground hover:bg-primary/90"
          >
            <UserPlus className="h-4 w-4" />
            <span>{t("newPatientBtn")}</span>
          </button>
        </div>

        <form onSubmit={handleSearch} className="mt-4 flex flex-wrap gap-2">
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t("searchPlaceholder")}
              className="min-h-[44px] w-full rounded-lg border border-input bg-background pl-9 pr-3 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={searching}
            className="min-h-[44px] rounded-lg border border-border bg-secondary px-4 text-sm font-medium hover:bg-secondary/80"
          >
            {t("searchBtn")}
          </button>
        </form>

        {searchError && (
          <p className="mt-3 text-sm text-destructive">{searchError}</p>
        )}

        {searching ? (
          <p className="mt-4 text-sm text-muted-foreground">{tCommon("loading")}</p>
        ) : patients.length === 0 ? (
          <p className="mt-4 text-sm text-muted-foreground">{tCommon("noData")}</p>
        ) : (
          <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {patients.map((pt) => {
              const selected = selectedPatient?.id === pt.id;
              return (
                <button
                  key={pt.id}
                  type="button"
                  onClick={() => {
                    setSelectedPatient(pt);
                    void loadHistory(pt.id);
                  }}
                  className={`rounded-xl border p-3 text-left transition ${
                    selected
                      ? "border-primary bg-primary/5 ring-2 ring-primary/20"
                      : "border-border hover:bg-muted/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-primary">
                      {pt.patient_code}
                    </span>
                    <span className="font-mono text-xs text-muted-foreground">
                      {pt.family_code}
                    </span>
                  </div>
                  <p className="mt-1 font-semibold text-foreground">{pt.full_name}</p>
                  <p className="text-xs text-muted-foreground">
                    {pt.age ?? "-"} / {pt.gender}
                  </p>
                </button>
              );
            })}
          </div>
        )}

        {showRegister && (
          <form
            onSubmit={handleRegister}
            className="mt-5 grid gap-4 rounded-xl border border-border bg-muted/30 p-4 sm:grid-cols-2 lg:grid-cols-3"
          >
            <h3 className="sm:col-span-2 lg:col-span-3 text-sm font-semibold">
              {t("registerTitle")}
            </h3>
            <FormField id="regPhone" label={t("phoneLabel")} required>
              <input
                id="regPhone"
                required
                value={regPhone}
                onChange={(e) => setRegPhone(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField
              id="regSuffix"
              label={t("familySuffixLabel")}
              hint={t("familySuffixHint")}
            >
              <input
                id="regSuffix"
                value={regSuffix}
                onChange={(e) => setRegSuffix(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regName" label={t("fullNameLabel")} required>
              <input
                id="regName"
                required
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regAge" label={t("ageLabel")}>
              <input
                id="regAge"
                type="number"
                min={0}
                max={130}
                value={regAge}
                onChange={(e) => setRegAge(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regGender" label={t("genderLabel")}>
              <select
                id="regGender"
                value={regGender}
                onChange={(e) => setRegGender(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              >
                <option value="male">{t("genderMale")}</option>
                <option value="female">{t("genderFemale")}</option>
                <option value="other">{t("genderOther")}</option>
              </select>
            </FormField>
            <FormField id="regBloodGroup" label={t("bloodGroupLabel")}>
              <input
                id="regBloodGroup"
                value={regBloodGroup}
                onChange={(e) => setRegBloodGroup(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regAddress" label={t("addressLabel")}>
              <input
                id="regAddress"
                value={regAddress}
                onChange={(e) => setRegAddress(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regAllergies" label={t("allergiesLabel")}>
              <input
                id="regAllergies"
                value={regAllergies}
                onChange={(e) => setRegAllergies(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regConditions" label={t("conditionsLabel")}>
              <input
                id="regConditions"
                value={regConditions}
                onChange={(e) => setRegConditions(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="regMedicines" label={t("medicinesLabel")}>
              <input
                id="regMedicines"
                value={regMedicines}
                onChange={(e) => setRegMedicines(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-3">
              <button
                type="submit"
                disabled={registering}
                className="min-h-[44px] rounded-lg bg-primary px-5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
              >
                {t("registerSubmit")}
              </button>
              <button
                type="button"
                onClick={() => setShowRegister(false)}
                className="min-h-[44px] rounded-lg border border-border px-4 text-sm font-medium"
              >
                {tCommon("cancel")}
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Selected Patient History & Check-In + Booking */}
      {selectedPatient && (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* History & Check-In */}
          <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
            <h2 className="text-base font-semibold">
              {t("selectedPatient")}: {selectedPatient.full_name} (
              {selectedPatient.patient_code})
            </h2>
            <div className="mt-3 flex flex-wrap gap-2 text-xs">
              {selectedPatient.allergies.map((a, idx) => (
                <StatusBadge
                  key={idx}
                  label={String(a.substance ?? "")}
                  tone="danger"
                />
              ))}
              {selectedPatient.chronic_conditions.map((c, idx) => (
                <StatusBadge key={idx} label={c} tone="warning" />
              ))}
            </div>

            <h3 className="mt-5 text-sm font-semibold">{t("historyTitle")}</h3>
            {historyLoading ? (
              <p className="mt-2 text-xs text-muted-foreground">{tCommon("loading")}</p>
            ) : !history || (history.visits ?? []).length === 0 ? (
              <p className="mt-2 text-xs text-muted-foreground">{t("noVisits")}</p>
            ) : (
              <div className="mt-2 space-y-2">
                {(history.visits ?? []).map((v, idx) => {
                  const vid = String(v.id ?? "");
                  const vcode = String(v.visit_code ?? "");
                  const vstatus = String(v.status ?? "");
                  return (
                    <div
                      key={vid || idx}
                      className="flex items-center justify-between rounded-lg border border-border p-3 text-sm"
                    >
                      <div>
                        <p className="font-mono font-semibold">{vcode}</p>
                        <StatusBadge
                          label={tStatus(vstatus)}
                          tone={statusTone(vstatus)}
                        />
                      </div>
                      {(vstatus === "hold" || vstatus === "confirmed") && (
                        <button
                          type="button"
                          onClick={() => void handleCheckIn(vid)}
                          className="min-h-[40px] rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground"
                        >
                          {t("checkInBtn")}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Booking Flow */}
          <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
            <h2 className="text-base font-semibold">{t("bookingTitle")}</h2>
            <form onSubmit={handleBook} className="mt-4 space-y-4">
              <div>
                <p className="mb-2 text-sm font-medium">{t("symptomsChecklist")}</p>
                <div className="flex flex-wrap gap-2">
                  {SYMPTOM_KEYS.map((key) => {
                    const active = selectedSymptoms.includes(key);
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() =>
                          setSelectedSymptoms((prev) =>
                            prev.includes(key)
                              ? prev.filter((item) => item !== key)
                              : [...prev, key]
                          )
                        }
                        className={`min-h-[38px] rounded-full border px-3 text-xs font-medium transition ${
                          active
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-background hover:bg-muted"
                        }`}
                      >
                        {t(`symptoms.${key}`)}
                      </button>
                    );
                  })}
                </div>
              </div>

              <FormField id="chiefComplaint" label={t("chiefComplaint")}>
                <input
                  id="chiefComplaint"
                  value={chiefComplaint}
                  onChange={(e) => setChiefComplaint(e.target.value)}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>

              <div className="space-y-3 rounded-xl border border-border bg-muted/30 p-3">
                <button
                  type="button"
                  disabled={triageBusy}
                  onClick={async () => {
                    setTriageBusy(true);
                    const { data, error } = await apiClient.POST("/api/v1/ai/triage", {
                      body: {
                        patient_id: selectedPatient.id,
                        symptoms: selectedSymptoms,
                        free_text: chiefComplaint.trim() || null,
                        age: selectedPatient.age ?? null
                      }
                    });
                    setTriageBusy(false);
                    if (error || !data) {
                      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
                      return;
                    }
                    setTriage(data);
                    setUrgency(data.suggested_urgency as "routine" | "urgent" | "critical");
                  }}
                  className="min-h-[40px] rounded-lg border border-primary/40 bg-card px-3 text-xs font-semibold text-primary hover:bg-primary/5"
                >
                  {t("runAiTriage")}
                </button>

                {triage && (
                  <div className="space-y-2 rounded-lg border border-border bg-card p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">{t("aiSuggestionTitle")}</span>
                      <StatusBadge
                        label={tStatus(triage.final_urgency)}
                        tone={statusTone(triage.final_urgency)}
                      />
                    </div>
                    <p>
                      {t("aiSpecialty")}: <strong>{triage.final_specialty}</strong> · {t("aiModel")}:{" "}
                      <code>{triage.model_version}</code>
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={async () => {
                          const { data, error } = await apiClient.PATCH(
                            "/api/v1/triage/{triage_id}/override",
                            {
                              params: { path: { triage_id: triage.id } },
                              body: {
                                action: "confirm",
                                trigger_emergency: triage.suggested_urgency === "critical",
                                doctor_id: selectedDoctorId || null
                              }
                            }
                          );
                          if (error || !data) {
                            pushToast({ title: tCommon("errorGeneric"), variant: "error" });
                            return;
                          }
                          setTriage(data);
                          if (data.final_urgency === "critical") {
                            setBookingMode("emergency");
                          }
                          pushToast({ title: t("aiConfirmedToast"), variant: "success" });
                        }}
                        className="min-h-[36px] rounded-lg bg-primary px-3 font-semibold text-primary-foreground"
                      >
                        {t("aiConfirm")}
                      </button>
                      <input
                        value={triageReason}
                        onChange={(e) => setTriageReason(e.target.value)}
                        placeholder={t("aiOverrideReason")}
                        className="min-h-[36px] flex-1 rounded-lg border border-input bg-background px-2"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const { data, error } = await apiClient.PATCH(
                            "/api/v1/triage/{triage_id}/override",
                            {
                              params: { path: { triage_id: triage.id } },
                              body: {
                                action: "override",
                                final_urgency: urgency,
                                reason: triageReason.trim(),
                                trigger_emergency: urgency === "critical",
                                doctor_id: selectedDoctorId || null
                              }
                            }
                          );
                          if (error || !data) {
                            pushToast({ title: tCommon("errorGeneric"), variant: "error" });
                            return;
                          }
                          setTriage(data);
                          pushToast({ title: t("aiOverriddenToast"), variant: "info" });
                        }}
                        className="min-h-[36px] rounded-lg border border-border bg-secondary px-3 font-semibold"
                      >
                        {t("aiOverride")}
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <FormField id="bookingMode" label={t("bookingMode")}>
                  <select
                    id="bookingMode"
                    value={bookingMode}
                    onChange={(e) =>
                      setBookingMode(e.target.value as "online" | "walk_in" | "emergency")
                    }
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    <option value="online">{t("modeOnline")}</option>
                    <option value="walk_in">{t("modeWalkIn")}</option>
                    <option value="emergency">{t("modeEmergency")}</option>
                  </select>
                </FormField>

                <FormField id="queueType" label={t("queueType")}>
                  <select
                    id="queueType"
                    value={queueType}
                    onChange={(e) =>
                      setQueueType(e.target.value as "fresh" | "report_review")
                    }
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    <option value="fresh">{t("queueFresh")}</option>
                    <option value="report_review">{t("queueReview")}</option>
                  </select>
                </FormField>

                <FormField id="urgency" label={t("urgencyLabel")}>
                  <select
                    id="urgency"
                    value={urgency}
                    onChange={(e) =>
                      setUrgency(e.target.value as "routine" | "urgent" | "critical")
                    }
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    <option value="routine">{tStatus("routine")}</option>
                    <option value="urgent">{tStatus("urgent")}</option>
                    <option value="critical">{tStatus("critical")}</option>
                  </select>
                </FormField>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField id="doctorSelect" label={t("doctorLabel")}>
                  <select
                    id="doctorSelect"
                    value={selectedDoctorId}
                    onChange={(e) => setSelectedDoctorId(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    {doctors.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.specialization ?? d.department})
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField id="slotDate" label={t("dateLabel")}>
                  <input
                    id="slotDate"
                    type="date"
                    value={slotDate}
                    onChange={(e) => setSlotDate(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
              </div>

              {bookingMode === "online" && (
                <div>
                  <p className="mb-2 text-sm font-medium">{t("slotsTitle")}</p>
                  {slotsLoading ? (
                    <p className="text-xs text-muted-foreground">{tCommon("loading")}</p>
                  ) : slots.length === 0 ? (
                    <p className="text-xs text-muted-foreground">{t("noSlots")}</p>
                  ) : (
                    <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
                      {slots.map((slot) => {
                        const isFree = slot.state === "free";
                        const isPicked = selectedSlotId === slot.id;
                        return (
                          <button
                            key={slot.id}
                            type="button"
                            disabled={!isFree}
                            onClick={() => setSelectedSlotId(slot.id)}
                            className={`min-h-[42px] rounded-lg border px-2 text-xs font-medium ${
                              isPicked
                                ? "border-primary bg-primary text-primary-foreground"
                                : isFree
                                  ? "border-border bg-background hover:bg-muted"
                                  : "cursor-not-allowed border-border bg-muted/60 text-muted-foreground opacity-60"
                            }`}
                          >
                            {slot.start_time.slice(0, 5)} ({tStatus(slot.state)})
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              <div className="rounded-lg border border-dashed border-border bg-muted/30 p-3 text-xs text-muted-foreground">
                <p className="font-semibold text-foreground">{t("paymentStepTitle")}</p>
                <p className="mt-1">{t("paymentStepNote")}</p>
              </div>

              <button
                type="submit"
                disabled={booking}
                className="min-h-[44px] w-full rounded-lg bg-primary px-5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
              >
                {t("bookSubmit")}
              </button>
            </form>
          </section>
        </div>
      )}

      {/* Token Confirmation & Payment Step */}
      {lastBooking && (
        <section className="rounded-xl border-2 border-primary/30 bg-card p-5 shadow-sm print:border-black">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-primary">{t("tokenPrintTitle")}</h2>
            <div className="flex flex-wrap gap-2 print:hidden">
              <button
                type="button"
                onClick={async () => {
                  const { error } = await apiClient.POST("/api/v1/payments/cash", {
                    body: {
                      visit_id: lastBooking.visit.id,
                      amount: "500.00",
                      payment_mode: "cash",
                      is_advance: false
                    }
                  });
                  if (error) {
                    pushToast({ title: tCommon("errorGeneric"), variant: "error" });
                    return;
                  }
                  pushToast({ title: t("paymentCollected"), variant: "success" });
                  if (selectedPatient) void loadHistory(selectedPatient.id);
                }}
                className="min-h-[40px] rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground"
              >
                {t("collectCounterPay")}
              </button>
              <button
                type="button"
                onClick={async () => {
                  const { data, error } = await apiClient.POST("/api/v1/payments/create-order", {
                    body: { visit_id: lastBooking.visit.id, payment_mode: "upi", is_advance: false }
                  });
                  if (error || !data) {
                    pushToast({ title: tCommon("errorGeneric"), variant: "error" });
                    return;
                  }
                  pushToast({
                    title: t("orderCreated"),
                    description: data.gateway_order_id,
                    variant: "info"
                  });
                }}
                className="min-h-[40px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold"
              >
                {t("createOnlineOrder")}
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex min-h-[40px] items-center gap-2 rounded-lg border border-border px-3 text-xs font-semibold"
              >
                <Printer className="h-4 w-4" />
                <span>{t("printToken")}</span>
              </button>
            </div>
          </div>
          <div className="mt-3 grid gap-3 text-sm sm:grid-cols-4">
            <div>
              <p className="text-xs text-muted-foreground">{t("visitCode")}</p>
              <p className="font-mono font-bold">{lastBooking.visit.visit_code}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("tokenNumber")}</p>
              <p className="font-mono text-lg font-bold">
                {lastBooking.token?.token_display ?? "-"}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("urgencyLabel")}</p>
              <StatusBadge
                label={tStatus(lastBooking.visit.urgency)}
                tone={statusTone(lastBooking.visit.urgency)}
              />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("holdUntil")}</p>
              <p className="text-xs">
                {lastBooking.appointment.hold_expires_at
                  ? new Date(lastBooking.appointment.hold_expires_at).toLocaleTimeString()
                  : tStatus(lastBooking.appointment.status)}
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Live Doctor Queue Board */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">{t("queueBoardTitle")}</h2>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void loadQueue(selectedDoctorId, slotDate)}
              className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium hover:bg-muted"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>{tCommon("refresh")}</span>
            </button>
            <button
              type="button"
              onClick={() => void handleCallNext()}
              className="min-h-[40px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground hover:bg-primary/90"
            >
              {t("callNext")}
            </button>
          </div>
        </div>

        {queueLoading ? (
          <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
        ) : (
          <DataTable
            rows={queueItems}
            columns={queueCols}
            rowKey={(r) => r.id}
          />
        )}
      </section>
    </div>
  );
}
