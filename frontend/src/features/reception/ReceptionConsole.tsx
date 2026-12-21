"use client";

import {
  AlertTriangle,
  GitMerge,
  Link2,
  Pencil,
  Printer,
  RefreshCw,
  RotateCcw,
  Search,
  UserPlus,
  Zap
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { DataTable, type ColumnDef } from "@/components/DataTable";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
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

type RegistrationStatus = "active" | "expired" | "temporary";

function isTemporaryPatient(patient: PatientRead): boolean {
  return Boolean(
    patient.is_temporary ||
      patient.registration_status === "temporary" ||
      patient.patient_code.startsWith("TMP-")
  );
}

function getRegistrationStatus(patient: PatientRead): RegistrationStatus {
  if (patient.registration_status === "expired") return "expired";
  if (isTemporaryPatient(patient)) return "temporary";
  return "active";
}

function registrationStatusTone(status: RegistrationStatus): StatusTone {
  if (status === "expired") return "danger";
  if (status === "temporary") return "warning";
  return "success";
}

function extractAliasStrings(aliases?: string[]): string[] {
  if (!aliases || aliases.length === 0) return [];
  return aliases.map((val) => val.trim()).filter(Boolean);
}

function allergiesToInput(allergies: { [key: string]: unknown }[]): string {
  return allergies
    .map((a) => String(a.substance ?? "").trim())
    .filter(Boolean)
    .join(", ");
}

function medicinesToInput(medicines: { [key: string]: unknown }[]): string {
  return medicines
    .map((m) => String(m.name ?? "").trim())
    .filter(Boolean)
    .join(", ");
}

function parseAllergiesInput(
  raw: string,
  existing: { [key: string]: unknown }[] = []
): Array<{ substance: string; reaction?: string | null; severity: "mild" | "moderate" | "severe" }> {
  const existingMap = new Map(
    existing.map((item) => [String(item.substance ?? "").trim().toLowerCase(), item])
  );
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .map((substance) => {
      const prev = existingMap.get(substance.toLowerCase());
      const prevSeverity = String(prev?.severity ?? "moderate");
      const severity =
        prevSeverity === "mild" || prevSeverity === "severe" ? prevSeverity : "moderate";
      return {
        substance,
        ...(prev?.reaction ? { reaction: String(prev.reaction) } : {}),
        severity
      };
    });
}

function parseMedicinesInput(
  raw: string,
  existing: { [key: string]: unknown }[] = []
): Array<{ name: string; dose?: string | null; frequency?: string | null }> {
  const existingMap = new Map(
    existing.map((item) => [String(item.name ?? "").trim().toLowerCase(), item])
  );
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .map((name) => {
      const prev = existingMap.get(name.toLowerCase());
      return {
        name,
        ...(prev?.dose ? { dose: String(prev.dose) } : {}),
        ...(prev?.frequency ? { frequency: String(prev.frequency) } : {})
      };
    });
}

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
  const [showTempForm, setShowTempForm] = useState(false);
  const [selectedPatient, setSelectedPatient] = useState<PatientRead | null>(null);
  const [history, setHistory] = useState<PatientHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Registration form fields
  const [regPhone, setRegPhone] = useState("");
  const [regName, setRegName] = useState("");
  const [regAge, setRegAge] = useState("");
  const [regGender, setRegGender] = useState("male");
  const [regAddress, setRegAddress] = useState("");
  const [regBloodGroup, setRegBloodGroup] = useState("");
  const [regAllergies, setRegAllergies] = useState("");
  const [regConditions, setRegConditions] = useState("");
  const [regMedicines, setRegMedicines] = useState("");
  const [registering, setRegistering] = useState(false);

  // Quick temporary emergency patient fields
  const [tmpAge, setTmpAge] = useState("");
  const [tmpGender, setTmpGender] = useState("other");
  const [tmpNotes, setTmpNotes] = useState("");
  const [creatingTemp, setCreatingTemp] = useState(false);

  // Renew & Urgent Update inline form state
  const [editPanelMode, setEditPanelMode] = useState<"none" | "renew" | "urgent">("none");
  const [editPhone, setEditPhone] = useState("");
  const [editAddress, setEditAddress] = useState("");
  const [editAllergies, setEditAllergies] = useState("");
  const [editConditions, setEditConditions] = useState("");
  const [editMedicines, setEditMedicines] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Alias & Merge state
  const [aliasInput, setAliasInput] = useState("");
  const [addingAlias, setAddingAlias] = useState(false);
  const [showMergePanel, setShowMergePanel] = useState(false);
  const [mergeSearch, setMergeSearch] = useState("");
  const [mergeCandidates, setMergeCandidates] = useState<PatientRead[]>([]);
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [mergeReason, setMergeReason] = useState("");
  const [merging, setMerging] = useState(false);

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

  useWebSocket("/ws/slots", {
    enabled: Boolean(selectedDoctorId),
    onMessage: () => {
      if (selectedDoctorId) {
        void loadSlots(selectedDoctorId, slotDate);
      }
    }
  });

  const selectPatient = useCallback(
    (pt: PatientRead) => {
      setSelectedPatient(pt);
      setEditPanelMode("none");
      setShowMergePanel(false);
      setAliasInput("");
      setMergeReason("");
      void loadHistory(pt.id);
    },
    [loadHistory]
  );

  const upsertPatientInList = useCallback((updated: PatientRead) => {
    setSelectedPatient(updated);
    setPatients((prev) => {
      const exists = prev.some((p) => p.id === updated.id);
      if (!exists) return [updated, ...prev];
      return prev.map((p) => (p.id === updated.id ? updated : p));
    });
  }, []);

  const genderLabel = useCallback(
    (gender: string) => {
      if (gender === "male") return t("genderMale");
      if (gender === "female") return t("genderFemale");
      return t("genderOther");
    },
    [t]
  );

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
    const allergies = parseAllergiesInput(regAllergies);
    const chronicConditions = regConditions
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const currentMedicines = parseMedicinesInput(regMedicines);

    const { data, error } = await apiClient.POST("/api/v1/patients", {
      body: {
        phone: regPhone.trim(),
        is_temporary: false,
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
      description: data.registration_number
        ? `${data.patient_code} · ${data.registration_number}`
        : data.patient_code,
      variant: "success"
    });
    upsertPatientInList(data);
    selectPatient(data);
    setShowRegister(false);
    setRegPhone("");
    setRegName("");
    setRegAge("");
    setRegAddress("");
    setRegBloodGroup("");
    setRegAllergies("");
    setRegConditions("");
    setRegMedicines("");
    void handleSearch();
  };

  const handleCreateTemporary = async (e: FormEvent) => {
    e.preventDefault();
    setCreatingTemp(true);
    const notesText = tmpNotes.trim();
    const { data, error } = await apiClient.POST("/api/v1/patients/temporary", {
      body: {
        full_name: "Unknown Emergency Patient",
        age: tmpAge ? Number(tmpAge) : null,
        gender: tmpGender || "other",
        background_notes: notesText || null
      }
    });
    setCreatingTemp(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({
      title: t("tempCreatedToast"),
      description: data.patient_code,
      variant: "success"
    });
    upsertPatientInList(data);
    selectPatient(data);
    setShowTempForm(false);
    setTmpAge("");
    setTmpGender("other");
    setTmpNotes("");
  };

  const openEditPanel = (mode: "renew" | "urgent", pt: PatientRead) => {
    setEditPanelMode(mode);
    setShowMergePanel(false);
    setEditPhone(pt.phone ?? "");
    setEditAddress(pt.address ?? "");
    setEditAllergies(allergiesToInput(pt.allergies));
    setEditConditions((pt.chronic_conditions ?? []).join(", "));
    setEditMedicines(medicinesToInput(pt.current_medicines));
  };

  const handleSavePatientEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient || editPanelMode === "none") return;
    setSavingEdit(true);

    const payload = {
      phone: editPhone.trim(),
      address: editAddress.trim() || null,
      allergies: parseAllergiesInput(editAllergies, selectedPatient.allergies),
      chronic_conditions: editConditions
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      current_medicines: parseMedicinesInput(
        editMedicines,
        selectedPatient.current_medicines
      )
    };

    const { data, error } =
      editPanelMode === "renew"
        ? await apiClient.POST("/api/v1/patients/{patient_id}/renew", {
            params: { path: { patient_id: selectedPatient.id } },
            body: payload
          })
        : await apiClient.PATCH("/api/v1/patients/{patient_id}", {
            params: { path: { patient_id: selectedPatient.id } },
            body: payload
          });
    setSavingEdit(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    upsertPatientInList(data);
    setEditPanelMode("none");
    pushToast({
      title:
        editPanelMode === "renew" ? t("renewSuccessToast") : t("urgentSuccessToast"),
      description: data.registration_number ?? data.patient_code,
      variant: "success"
    });
    void loadHistory(data.id);
  };

  const handleAddAlias = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient || !aliasInput.trim()) return;
    setAddingAlias(true);
    const trimmed = aliasInput.trim();
    const { data, error } = await apiClient.POST("/api/v1/patients/{patient_id}/aliases", {
      params: { path: { patient_id: selectedPatient.id } },
      body: { alias_code: trimmed, alias_type: "legacy_pat" }
    });
    setAddingAlias(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    upsertPatientInList(data);
    setAliasInput("");
    pushToast({ title: t("aliasAddedToast"), description: trimmed, variant: "success" });
  };

  const loadMergeCandidates = useCallback(
    async (queryText: string) => {
      const { data } = await apiClient.GET("/api/v1/patients", {
        params: { query: queryText.trim() ? { q: queryText.trim() } : {} }
      });
      const list = (data ?? []).filter(
        (p) => p.id !== selectedPatient?.id && !isTemporaryPatient(p)
      );
      setMergeCandidates(list);
      setMergeTargetId((prev) =>
        list.some((item) => item.id === prev) ? prev : (list[0]?.id ?? "")
      );
    },
    [selectedPatient?.id]
  );

  const handleOpenMerge = () => {
    setShowMergePanel((prev) => {
      const next = !prev;
      if (next) {
        setEditPanelMode("none");
        void loadMergeCandidates(mergeSearch);
      }
      return next;
    });
  };

  const handleMergeSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient || !mergeTargetId || !mergeReason.trim()) return;
    setMerging(true);
    const { data, error } = await apiClient.POST("/api/v1/patients/merge", {
      body: {
        source_patient_id: selectedPatient.id,
        target_patient_id: mergeTargetId,
        reason: mergeReason.trim()
      }
    });
    if (error || !data) {
      setMerging(false);
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }

    let targetPatient: PatientRead | null = null;
    const fetched = await apiClient.GET("/api/v1/patients/{patient_id}", {
      params: { path: { patient_id: data.target_patient_id || mergeTargetId } }
    });
    if (fetched.data) {
      targetPatient = fetched.data;
    }

    setMerging(false);
    setShowMergePanel(false);
    setMergeReason("");
    pushToast({ title: t("mergeSuccessToast"), variant: "success" });
    if (targetPatient) {
      selectPatient(targetPatient);
    }
    void handleSearch();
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
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono font-bold">{r.token_display}</span>
          {r.starvation_boosted && (
            <StatusBadge label={t("starvationBoosted")} tone="warning" />
          )}
        </div>
      )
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
        <div className="space-y-1">
          <StatusBadge label={tStatus(r.status)} tone={statusTone(r.status)} />
          {r.returned_reason && (
            <p className="text-[11px] font-medium text-amber-800">
              {t("returnedNotice")}: {r.returned_reason}
            </p>
          )}
        </div>
      )
    },
    {
      key: "wait_minutes",
      header: t("waitMinutesLabel"),
      render: (r) => <span className="font-mono">{r.wait_minutes}</span>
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

      <WsStatusBanner status={wsStatus} />

      {/* 1. Patient Lookup & Registration */}
      <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold">{t("searchTitle")}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setShowTempForm((v) => !v);
                setShowRegister(false);
              }}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 text-sm font-semibold text-amber-900 hover:bg-amber-100"
            >
              <Zap className="h-4 w-4" />
              <span>{t("quickTempBtn")}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setShowRegister((v) => !v);
                setShowTempForm(false);
              }}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground hover:bg-primary/90"
            >
              <UserPlus className="h-4 w-4" />
              <span>{t("newPatientBtn")}</span>
            </button>
          </div>
        </div>

        {showTempForm && (
          <form
            onSubmit={handleCreateTemporary}
            className="mt-4 grid gap-3 rounded-xl border border-amber-300 bg-amber-50/60 p-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            <h3 className="sm:col-span-2 lg:col-span-4 text-sm font-semibold text-amber-950">
              {t("tempPanelTitle")}
            </h3>
            <FormField id="tmpAge" label={t("ageLabel")}>
              <input
                id="tmpAge"
                type="number"
                min={0}
                max={130}
                value={tmpAge}
                onChange={(e) => setTmpAge(e.target.value)}
                className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="tmpGender" label={t("genderLabel")}>
              <select
                id="tmpGender"
                value={tmpGender}
                onChange={(e) => setTmpGender(e.target.value)}
                className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              >
                <option value="other">{t("genderOther")}</option>
                <option value="male">{t("genderMale")}</option>
                <option value="female">{t("genderFemale")}</option>
              </select>
            </FormField>
            <div className="sm:col-span-2">
              <FormField id="tmpNotes" label={t("tempNotesLabel")}>
                <input
                  id="tmpNotes"
                  value={tmpNotes}
                  onChange={(e) => setTmpNotes(e.target.value)}
                  placeholder={t("tempNotesPlaceholder")}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
            </div>
            <div className="flex items-center gap-2 sm:col-span-2 lg:col-span-4">
              <button
                type="submit"
                disabled={creatingTemp}
                className="min-h-[42px] rounded-lg bg-amber-600 px-4 text-sm font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
              >
                {t("tempSubmitBtn")}
              </button>
              <button
                type="button"
                onClick={() => setShowTempForm(false)}
                className="min-h-[42px] rounded-lg border border-border bg-background px-4 text-sm font-medium"
              >
                {tCommon("cancel")}
              </button>
            </div>
          </form>
        )}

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
              const regStatus = getRegistrationStatus(pt);
              const aliases = extractAliasStrings(pt.aliases);
              return (
                <button
                  key={pt.id}
                  type="button"
                  onClick={() => selectPatient(pt)}
                  className={`rounded-xl border p-3 text-left transition ${
                    selected
                      ? "border-primary bg-primary/5 ring-2 ring-primary/20"
                      : "border-border hover:bg-muted/40"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-primary">
                      {pt.patient_code}
                    </span>
                    <StatusBadge
                      label={tStatus(regStatus)}
                      tone={registrationStatusTone(regStatus)}
                    />
                  </div>
                  <p className="mt-1 font-semibold text-foreground">{pt.full_name}</p>
                  <div className="mt-0.5 flex flex-wrap items-center justify-between gap-1 text-xs text-muted-foreground">
                    <span>{pt.phone}</span>
                    <span>
                      {pt.age ?? "-"} / {genderLabel(pt.gender)}
                    </span>
                  </div>
                  {pt.registration_number && (
                    <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                      {t("registrationNumber")}: {pt.registration_number}
                    </p>
                  )}
                  {aliases.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {aliases.map((alias) => (
                        <span
                          key={alias}
                          className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                        >
                          {alias}
                        </span>
                      ))}
                    </div>
                  )}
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
            <FormField
              id="regPhone"
              label={t("phoneLabel")}
              hint={t("phoneSharedHint")}
              required
            >
              <input
                id="regPhone"
                required
                value={regPhone}
                onChange={(e) => setRegPhone(e.target.value)}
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
          {/* History, Identity Actions & Check-In */}
          <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm">
            {(() => {
              const regStatus = getRegistrationStatus(selectedPatient);
              const aliases = extractAliasStrings(selectedPatient.aliases);
              const isTemp = isTemporaryPatient(selectedPatient);
              const isExpired = regStatus === "expired";

              return (
                <>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="text-base font-semibold">
                        {t("selectedPatient")}: {selectedPatient.full_name}
                      </h2>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span className="font-mono font-bold text-primary">
                          {selectedPatient.patient_code}
                        </span>
                        {selectedPatient.registration_number && (
                          <span className="font-mono">
                            · {t("registrationNumber")}:{" "}
                            {selectedPatient.registration_number}
                          </span>
                        )}
                        <span>· {selectedPatient.phone}</span>
                        {selectedPatient.registration_expires_at && (
                          <span>
                            · {t("registrationExpires")}:{" "}
                            {new Date(
                              selectedPatient.registration_expires_at
                            ).toLocaleDateString()}
                          </span>
                        )}
                      </div>
                    </div>
                    <StatusBadge
                      label={tStatus(regStatus)}
                      tone={registrationStatusTone(regStatus)}
                    />
                  </div>

                  {isExpired && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                      <span className="inline-flex items-center gap-1.5 font-medium">
                        <AlertTriangle className="h-4 w-4 shrink-0" />
                        {t("registrationExpiredBanner")}
                      </span>
                      <button
                        type="button"
                        onClick={() => openEditPanel("renew", selectedPatient)}
                        className="rounded-md bg-red-700 px-3 py-1.5 font-semibold text-white hover:bg-red-800"
                      >
                        {t("renewBtn")}
                      </button>
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2 text-xs">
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

                  {/* Quick Identity & Profile Action Buttons */}
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        editPanelMode === "renew"
                          ? setEditPanelMode("none")
                          : openEditPanel("renew", selectedPatient)
                      }
                      className={`inline-flex min-h-[38px] items-center gap-1.5 rounded-lg px-3 text-xs font-semibold ${
                        isExpired
                          ? "bg-amber-600 text-white hover:bg-amber-700"
                          : "border border-border bg-secondary text-secondary-foreground hover:bg-secondary/80"
                      }`}
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      <span>{t("renewBtn")}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() =>
                        editPanelMode === "urgent"
                          ? setEditPanelMode("none")
                          : openEditPanel("urgent", selectedPatient)
                      }
                      className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold hover:bg-muted"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                      <span>{t("urgentUpdateBtn")}</span>
                    </button>

                    {isTemp && (
                      <button
                        type="button"
                        onClick={handleOpenMerge}
                        className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                      >
                        <GitMerge className="h-3.5 w-3.5" />
                        <span>{t("mergeBtn")}</span>
                      </button>
                    )}
                  </div>

                  {/* Inline Renew / Urgent Update Form */}
                  {editPanelMode !== "none" && (
                    <form
                      onSubmit={handleSavePatientEdit}
                      className="grid gap-3 rounded-xl border border-border bg-muted/30 p-3 sm:grid-cols-2"
                    >
                      <h3 className="sm:col-span-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        {editPanelMode === "renew"
                          ? t("renewPanelTitle")
                          : t("urgentPanelTitle")}
                      </h3>
                      <FormField id="editPhone" label={t("phoneLabel")} required>
                        <input
                          id="editPhone"
                          required
                          value={editPhone}
                          onChange={(e) => setEditPhone(e.target.value)}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        />
                      </FormField>
                      <FormField id="editAddress" label={t("addressLabel")}>
                        <input
                          id="editAddress"
                          value={editAddress}
                          onChange={(e) => setEditAddress(e.target.value)}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        />
                      </FormField>
                      <FormField id="editAllergies" label={t("allergiesLabel")}>
                        <input
                          id="editAllergies"
                          value={editAllergies}
                          onChange={(e) => setEditAllergies(e.target.value)}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        />
                      </FormField>
                      <FormField id="editConditions" label={t("conditionsLabel")}>
                        <input
                          id="editConditions"
                          value={editConditions}
                          onChange={(e) => setEditConditions(e.target.value)}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        />
                      </FormField>
                      <div className="sm:col-span-2">
                        <FormField id="editMedicines" label={t("medicinesLabel")}>
                          <input
                            id="editMedicines"
                            value={editMedicines}
                            onChange={(e) => setEditMedicines(e.target.value)}
                            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                          />
                        </FormField>
                      </div>
                      <div className="flex items-center gap-2 sm:col-span-2">
                        <button
                          type="submit"
                          disabled={savingEdit}
                          className="min-h-[38px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
                        >
                          {editPanelMode === "renew"
                            ? t("renewSubmitBtn")
                            : t("urgentSubmitBtn")}
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditPanelMode("none")}
                          className="min-h-[38px] rounded-lg border border-border bg-background px-3 text-xs font-medium"
                        >
                          {tCommon("cancel")}
                        </button>
                      </div>
                    </form>
                  )}

                  {/* Inline Merge Temporary Patient Panel */}
                  {isTemp && showMergePanel && (
                    <form
                      onSubmit={handleMergeSubmit}
                      className="space-y-3 rounded-xl border border-amber-300 bg-amber-50/50 p-3"
                    >
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-amber-950">
                        {t("mergePanelTitle")}
                      </h3>
                      <div className="flex gap-2">
                        <input
                          type="search"
                          value={mergeSearch}
                          onChange={(e) => setMergeSearch(e.target.value)}
                          placeholder={t("mergeSearchPlaceholder")}
                          className="min-h-[38px] flex-1 rounded-lg border border-input bg-background px-3 text-xs"
                        />
                        <button
                          type="button"
                          onClick={() => void loadMergeCandidates(mergeSearch)}
                          className="min-h-[38px] rounded-lg border border-border bg-background px-3 text-xs font-medium"
                        >
                          {t("searchBtn")}
                        </button>
                      </div>
                      <FormField id="mergeTarget" label={t("mergeTargetLabel")} required>
                        <select
                          id="mergeTarget"
                          required
                          value={mergeTargetId}
                          onChange={(e) => setMergeTargetId(e.target.value)}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        >
                          {mergeCandidates.length === 0 ? (
                            <option value="">{t("noPermanentPatients")}</option>
                          ) : (
                            mergeCandidates.map((cand) => (
                              <option key={cand.id} value={cand.id}>
                                {cand.patient_code} · {cand.full_name} ({cand.phone})
                              </option>
                            ))
                          )}
                        </select>
                      </FormField>
                      <FormField id="mergeReason" label={t("mergeReasonLabel")} required>
                        <input
                          id="mergeReason"
                          required
                          value={mergeReason}
                          onChange={(e) => setMergeReason(e.target.value)}
                          placeholder={t("mergeReasonPlaceholder")}
                          className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                        />
                      </FormField>
                      <div className="flex items-center gap-2">
                        <button
                          type="submit"
                          disabled={merging || !mergeTargetId}
                          className="min-h-[38px] rounded-lg bg-amber-600 px-4 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
                        >
                          {t("mergeSubmitBtn")}
                        </button>
                        <button
                          type="button"
                          onClick={() => setShowMergePanel(false)}
                          className="min-h-[38px] rounded-lg border border-border bg-background px-3 text-xs font-medium"
                        >
                          {tCommon("cancel")}
                        </button>
                      </div>
                    </form>
                  )}

                  {/* Old IDs / Aliases */}
                  <div className="rounded-lg border border-border bg-muted/20 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                        <Link2 className="h-3.5 w-3.5 text-muted-foreground" />
                        {t("aliasesLabel")}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {aliases.length === 0 ? (
                          <span className="text-xs text-muted-foreground">
                            {t("noAliases")}
                          </span>
                        ) : (
                          aliases.map((alias) => (
                            <span
                              key={alias}
                              className="rounded border border-border bg-background px-2 py-0.5 font-mono text-[11px]"
                            >
                              {alias}
                            </span>
                          ))
                        )}
                      </div>
                    </div>
                    <form onSubmit={handleAddAlias} className="mt-2.5 flex gap-2">
                      <input
                        value={aliasInput}
                        onChange={(e) => setAliasInput(e.target.value)}
                        placeholder={t("addAliasPlaceholder")}
                        className="min-h-[38px] flex-1 rounded-lg border border-input bg-background px-3 text-xs"
                      />
                      <button
                        type="submit"
                        disabled={addingAlias || !aliasInput.trim()}
                        className="min-h-[38px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold hover:bg-secondary/80 disabled:opacity-50"
                      >
                        {t("addAliasBtn")}
                      </button>
                    </form>
                  </div>
                </>
              );
            })()}

            <div>
              <h3 className="text-sm font-semibold">{t("historyTitle")}</h3>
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
            </div>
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
