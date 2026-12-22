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
  XCircle,
  Zap
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { DataTable, type ColumnDef } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { ReportedUpdatesPanel } from "@/features/patients/ReportedUpdatesPanel";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { useWebSocket } from "@/lib/ws";

type PatientRead = components["schemas"]["PatientRead"];
type StaffRead = components["schemas"]["StaffRead"];
type SlotRead = components["schemas"]["SlotRead"];
type PatientHistoryResponse = components["schemas"]["PatientHistoryResponse"];
type AppointmentBookingResponse = components["schemas"]["AppointmentBookingResponse"];
type QueueTokenRead = components["schemas"]["QueueTokenRead"];
type TriageAssessmentRead = components["schemas"]["TriageAssessmentRead"];

type RegistrationStatus = "active" | "expired" | "temporary";

interface CancelTarget {
  appointmentId: string;
  visitId: string;
  visitCode: string;
}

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
  if (status === "critical" || status === "emergency_er" || status === "blocked" || status === "cancelled") {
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
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWritePatients = hasPermission("patients:write");
  const canMergePatients = hasPermission("patients:merge");
  const canWriteAppointments = hasPermission("appointments:write");
  const canOverrideAi = hasPermission("ai:override");
  const canWriteBilling = hasPermission("billing:write");
  const canManageQueue = hasPermission("queue:manage");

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
  const [appointmentIdByVisit, setAppointmentIdByVisit] = useState<Record<string, string>>({});
  const [triage, setTriage] = useState<TriageAssessmentRead | null>(null);
  const [triageReason, setTriageReason] = useState("");
  const [triageBusy, setTriageBusy] = useState(false);

  // Cancel appointment modal state
  const [cancelTarget, setCancelTarget] = useState<CancelTarget | null>(null);
  const [cancelReason, setCancelReason] = useState("");

  // Per-action busy tracking
  const [busyKey, setBusyKey] = useState<string | null>(null);

  // Live queue
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);

  const loadDoctors = useCallback(async () => {
    try {
      const { data, error } = await apiClient.GET("/api/v1/staff", {
        params: { query: { role: "doctor" } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      if (data && data.length > 0) {
        setDoctors(data);
        setSelectedDoctorId((prev) => prev || data[0].id);
      }
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    }
  }, [pushToast, tCommon]);

  const loadSlots = useCallback(
    async (doctorId: string, dateStr: string) => {
      if (!doctorId) return;
      setSlotsLoading(true);
      try {
        const { data, error } = await apiClient.GET("/api/v1/doctors/{doctor_id}/slots", {
          params: { path: { doctor_id: doctorId }, query: { date: dateStr } }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        setSlots(data ?? []);
        setSelectedSlotId("");
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      } finally {
        setSlotsLoading(false);
      }
    },
    [pushToast, tCommon]
  );

  const loadQueue = useCallback(
    async (doctorId: string, dateStr: string) => {
      if (!doctorId) return;
      setQueueLoading(true);
      try {
        const { data, error } = await apiClient.GET("/api/v1/queue", {
          params: { query: { doctor: doctorId, date: dateStr } }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        setQueueItems(data?.items ?? []);
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      } finally {
        setQueueLoading(false);
      }
    },
    [pushToast, tCommon]
  );

  const loadHistory = useCallback(
    async (patientId: string) => {
      setHistoryLoading(true);
      try {
        const { data, error } = await apiClient.GET("/api/v1/patients/{patient_id}/history", {
          params: { path: { patient_id: patientId } }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        setHistory(data ?? null);
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      } finally {
        setHistoryLoading(false);
      }
    },
    [pushToast, tCommon]
  );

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
    },
    onReconnect: () => {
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
    },
    onReconnect: () => {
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

  const handleSearch = useCallback(
    async (e?: FormEvent) => {
      e?.preventDefault();
      const trimmed = searchQuery.trim();
      if (trimmed.length < 3) {
        setSearchError(t("searchMinCharsError"));
        return;
      }
      setSearching(true);
      setSearchError(null);
      try {
        const { data, error } = await apiClient.GET("/api/v1/patients", {
          params: { query: { q: trimmed } }
        });
        if (error) {
          const msg = extractApiError(error, tCommon("errorGeneric"));
          setSearchError(msg);
          pushToast({ title: msg, variant: "error" });
        } else {
          setPatients((data ?? []) as PatientRead[]);
        }
      } catch (err) {
        const msg = extractApiError(err, tCommon("errorGeneric"));
        setSearchError(msg);
        pushToast({ title: msg, variant: "error" });
      } finally {
        setSearching(false);
      }
    },
    [pushToast, searchQuery, t, tCommon]
  );

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWritePatients) return;
    setRegistering(true);
    try {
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
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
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
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setRegistering(false);
    }
  };

  const handleCreateTemporary = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWritePatients) return;
    setCreatingTemp(true);
    try {
      const notesText = tmpNotes.trim();
      const { data, error } = await apiClient.POST("/api/v1/patients/temporary", {
        body: {
          full_name: "Unknown Emergency Patient",
          age: tmpAge ? Number(tmpAge) : null,
          gender: tmpGender || "other",
          background_notes: notesText || null
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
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
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCreatingTemp(false);
    }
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
    if (!selectedPatient || editPanelMode === "none" || !canWritePatients) return;
    setSavingEdit(true);
    try {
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
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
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
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingEdit(false);
    }
  };

  const handleAddAlias = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient || !aliasInput.trim() || !canWritePatients) return;
    setAddingAlias(true);
    try {
      const trimmed = aliasInput.trim();
      const { data, error } = await apiClient.POST("/api/v1/patients/{patient_id}/aliases", {
        params: { path: { patient_id: selectedPatient.id } },
        body: { alias_code: trimmed, alias_type: "legacy_pat" }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      upsertPatientInList(data);
      setAliasInput("");
      pushToast({ title: t("aliasAddedToast"), description: trimmed, variant: "success" });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setAddingAlias(false);
    }
  };

  const loadMergeCandidates = useCallback(
    async (queryText: string) => {
      const trimmed = queryText.trim();
      if (trimmed.length < 3) {
        setMergeCandidates([]);
        setMergeTargetId("");
        return;
      }
      setBusyKey("merge-search");
      try {
        const { data, error } = await apiClient.GET("/api/v1/patients", {
          params: { query: { q: trimmed } }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        const list = ((data ?? []) as PatientRead[]).filter(
          (p) => p.id !== selectedPatient?.id && !isTemporaryPatient(p)
        );
        setMergeCandidates(list);
        setMergeTargetId((prev) =>
          list.some((item) => item.id === prev) ? prev : (list[0]?.id ?? "")
        );
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      } finally {
        setBusyKey(null);
      }
    },
    [pushToast, selectedPatient?.id, tCommon]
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
    if (!selectedPatient || !mergeTargetId || !mergeReason.trim() || !canMergePatients) return;
    setMerging(true);
    try {
      const { data, error } = await apiClient.POST("/api/v1/patients/merge", {
        body: {
          source_patient_id: selectedPatient.id,
          target_patient_id: mergeTargetId,
          reason: mergeReason.trim()
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }

      let targetPatient: PatientRead | null = null;
      const fetched = await apiClient.GET("/api/v1/patients/{patient_id}", {
        params: { path: { patient_id: data.target_patient_id || mergeTargetId } }
      });
      if (fetched.error) {
        pushToast({
          title: extractApiError(fetched.error, tCommon("errorGeneric")),
          variant: "error"
        });
      } else if (fetched.data) {
        targetPatient = fetched.data as PatientRead;
      }

      setShowMergePanel(false);
      setMergeReason("");
      pushToast({ title: t("mergeSuccessToast"), variant: "success" });
      if (targetPatient) {
        selectPatient(targetPatient);
      }
      void handleSearch();
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setMerging(false);
    }
  };

  const handleCheckIn = async (visitId: string) => {
    if (!canWriteAppointments) return;
    setBusyKey(`checkin-${visitId}`);
    try {
      const { error } = await apiClient.POST("/api/v1/visits/{visit_id}/check-in", {
        params: { path: { visit_id: visitId } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("checkedInToast"), variant: "success" });
      if (selectedPatient) void loadHistory(selectedPatient.id);
      if (selectedDoctorId) void loadQueue(selectedDoctorId, slotDate);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const openCancelModal = (target: CancelTarget) => {
    setCancelTarget(target);
    setCancelReason("");
  };

  const handleConfirmCancelAppointment = async (e: FormEvent) => {
    e.preventDefault();
    if (!cancelTarget || !canWriteAppointments || cancelReason.trim().length < 2) return;
    setBusyKey("cancel-appt");
    try {
      const { data, error } = await apiClient.POST(
        "/api/v1/appointments/{appointment_id}/cancel",
        {
          params: { path: { appointment_id: cancelTarget.appointmentId } },
          body: { reason: cancelReason.trim() }
        }
      );
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({
        title: t("apptCancelledToast"),
        description: cancelTarget.visitCode,
        variant: "success"
      });
      if (lastBooking && lastBooking.appointment.id === data.appointment_id) {
        setLastBooking((prev) =>
          prev
            ? {
                ...prev,
                appointment: {
                  ...prev.appointment,
                  status: data.appointment_status
                },
                visit: { ...prev.visit, status: "cancelled" }
              }
            : null
        );
      }
      setCancelTarget(null);
      setCancelReason("");
      if (selectedPatient) void loadHistory(selectedPatient.id);
      if (selectedDoctorId) {
        void loadSlots(selectedDoctorId, slotDate);
        void loadQueue(selectedDoctorId, slotDate);
      }
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleBook = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPatient || !canWriteAppointments) return;
    setBooking(true);
    try {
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
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setLastBooking(data);
      setAppointmentIdByVisit((prev) => ({
        ...prev,
        [data.visit.id]: data.appointment.id
      }));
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
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBooking(false);
    }
  };

  const handleRunAiTriage = async () => {
    if (!selectedPatient) return;
    setTriageBusy(true);
    try {
      const { data, error } = await apiClient.POST("/api/v1/ai/triage", {
        body: {
          patient_id: selectedPatient.id,
          symptoms: selectedSymptoms,
          free_text: chiefComplaint.trim() || null,
          age: selectedPatient.age ?? null
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setTriage(data);
      setUrgency(data.suggested_urgency as "routine" | "urgent" | "critical");
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setTriageBusy(false);
    }
  };

  const handleAiConfirm = async () => {
    if (!triage || !canOverrideAi) return;
    setBusyKey("ai-confirm");
    try {
      const { data, error } = await apiClient.PATCH("/api/v1/triage/{triage_id}/override", {
        params: { path: { triage_id: triage.id } },
        body: {
          action: "confirm",
          trigger_emergency: triage.suggested_urgency === "critical",
          doctor_id: selectedDoctorId || null
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setTriage(data);
      if (data.final_urgency === "critical") {
        setBookingMode("emergency");
      }
      pushToast({ title: t("aiConfirmedToast"), variant: "success" });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleAiOverride = async () => {
    if (!triage || !canOverrideAi) return;
    setBusyKey("ai-override");
    try {
      const { data, error } = await apiClient.PATCH("/api/v1/triage/{triage_id}/override", {
        params: { path: { triage_id: triage.id } },
        body: {
          action: "override",
          final_urgency: urgency,
          reason: triageReason.trim(),
          trigger_emergency: urgency === "critical",
          doctor_id: selectedDoctorId || null
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setTriage(data);
      pushToast({ title: t("aiOverriddenToast"), variant: "info" });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleCounterPay = async () => {
    if (!lastBooking || !canWriteBilling) return;
    setBusyKey("counter-pay");
    try {
      const { error } = await apiClient.POST("/api/v1/payments/cash", {
        body: {
          visit_id: lastBooking.visit.id,
          amount: "500.00",
          payment_mode: "cash",
          is_advance: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("paymentCollected"), variant: "success" });
      if (selectedPatient) void loadHistory(selectedPatient.id);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleCreateOnlineOrder = async () => {
    if (!lastBooking || !canWriteBilling) return;
    setBusyKey("online-order");
    try {
      const { data, error } = await apiClient.POST("/api/v1/payments/create-order", {
        body: { visit_id: lastBooking.visit.id, payment_mode: "upi", is_advance: false }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({
        title: t("orderCreated"),
        description: data.gateway_order_id,
        variant: "info"
      });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleCallNext = async () => {
    if (!selectedDoctorId || !canManageQueue) return;
    setBusyKey("call-next");
    try {
      const { data, error, response } = await apiClient.POST(
        "/api/v1/doctors/{doctor_id}/next-patient",
        {
          params: { path: { doctor_id: selectedDoctorId }, query: { date: slotDate } }
        }
      );
      if (error || !data) {
        if (response.status === 404) {
          pushToast({ title: t("noQueue"), variant: "info" });
        } else {
          pushToast({
            title: extractApiError(error, t("noQueue")),
            variant: "error"
          });
        }
        return;
      }
      pushToast({
        title: t("calledNextToast"),
        description: data.token_display,
        variant: "success"
      });
      void loadQueue(selectedDoctorId, slotDate);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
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
            <p className="text-[11px] font-medium text-status-warning-fg">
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
      <section className="rounded-lg border border-border bg-card p-4 shadow-subtle sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-foreground">{t("searchTitle")}</h2>
          {canWritePatients && (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="warning"
                leftIcon={<Zap className="h-4 w-4" aria-hidden="true" />}
                onClick={() => {
                  setShowTempForm((v) => !v);
                  setShowRegister(false);
                }}
              >
                {t("quickTempBtn")}
              </Button>
              <Button
                type="button"
                variant="primary"
                leftIcon={<UserPlus className="h-4 w-4" aria-hidden="true" />}
                onClick={() => {
                  setShowRegister((v) => !v);
                  setShowTempForm(false);
                }}
              >
                {t("newPatientBtn")}
              </Button>
            </div>
          )}
        </div>

        {canWritePatients && showTempForm && (
          <form
            onSubmit={handleCreateTemporary}
            className="mt-4 grid grid-cols-1 gap-3 rounded-lg border border-status-warning-border bg-status-warning-bg/50 p-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            <h3 className="text-sm font-semibold text-status-warning-fg sm:col-span-2 lg:col-span-4">
              {t("tempPanelTitle")}
            </h3>
            <FormField id="tmpAge" label={t("ageLabel")} className="min-w-0">
              <Input
                id="tmpAge"
                type="number"
                min={0}
                max={130}
                value={tmpAge}
                onChange={(e) => setTmpAge(e.target.value)}
              />
            </FormField>
            <FormField id="tmpGender" label={t("genderLabel")} className="min-w-0">
              <Select
                id="tmpGender"
                value={tmpGender}
                onChange={(e) => setTmpGender(e.target.value)}
              >
                <option value="other">{t("genderOther")}</option>
                <option value="male">{t("genderMale")}</option>
                <option value="female">{t("genderFemale")}</option>
              </Select>
            </FormField>
            <div className="min-w-0 sm:col-span-2">
              <FormField id="tmpNotes" label={t("tempNotesLabel")}>
                <Input
                  id="tmpNotes"
                  value={tmpNotes}
                  onChange={(e) => setTmpNotes(e.target.value)}
                  placeholder={t("tempNotesPlaceholder")}
                />
              </FormField>
            </div>
            <div className="flex flex-wrap items-center gap-2 sm:col-span-2 lg:col-span-4">
              <Button type="submit" variant="warning" loading={creatingTemp}>
                {t("tempSubmitBtn")}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => setShowTempForm(false)}
              >
                {tCommon("cancel")}
              </Button>
            </div>
          </form>
        )}

        <form onSubmit={handleSearch} className="mt-4 flex flex-wrap gap-2">
          <div className="relative min-w-[200px] flex-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t("searchPlaceholder")}
              className="pl-9"
            />
          </div>
          <Button type="submit" variant="secondary" loading={searching}>
            {t("searchBtn")}
          </Button>
        </form>

        {searchError && (
          <p className="mt-3 text-sm text-destructive">{searchError}</p>
        )}

        {searching ? (
          <p className="mt-4 text-sm text-muted-foreground">{tCommon("loading")}</p>
        ) : patients.length === 0 ? (
          <EmptyState title={tCommon("noData")} className="mt-4" />
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {patients.map((pt) => {
              const selected = selectedPatient?.id === pt.id;
              const regStatus = getRegistrationStatus(pt);
              const aliases = extractAliasStrings(pt.aliases);
              return (
                <Button
                  key={pt.id}
                  type="button"
                  variant="outline"
                  onClick={() => selectPatient(pt)}
                  className={cn(
                    "h-auto min-w-0 flex-col items-stretch justify-start gap-1.5 p-3 text-left font-normal",
                    selected
                      ? "border-primary bg-primary/5 ring-2 ring-primary/20"
                      : "border-border hover:bg-surface-subtle"
                  )}
                >
                  <div className="flex w-full flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-primary">
                      {pt.patient_code}
                    </span>
                    <StatusBadge
                      label={tStatus(regStatus)}
                      tone={registrationStatusTone(regStatus)}
                    />
                  </div>
                  <p className="truncate font-semibold text-foreground">{pt.full_name}</p>
                  <div className="flex w-full flex-wrap items-center justify-between gap-1 text-xs text-muted-foreground">
                    <span>{pt.phone}</span>
                    <span>
                      {pt.age ?? "-"} / {genderLabel(pt.gender)}
                    </span>
                  </div>
                  {pt.registration_number && (
                    <p className="truncate font-mono text-[11px] text-muted-foreground">
                      {t("registrationNumber")}: {pt.registration_number}
                    </p>
                  )}
                  {aliases.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {aliases.map((alias) => (
                        <Badge key={alias} tone="neutral" className="font-mono text-[10px]">
                          {alias}
                        </Badge>
                      ))}
                    </div>
                  )}
                </Button>
              );
            })}
          </div>
        )}

        {canWritePatients && showRegister && (
          <form
            onSubmit={handleRegister}
            className="mt-5 grid grid-cols-1 gap-4 rounded-lg border border-border bg-surface-subtle p-4 sm:grid-cols-2 lg:grid-cols-3"
          >
            <h3 className="text-sm font-semibold text-foreground sm:col-span-2 lg:col-span-3">
              {t("registerTitle")}
            </h3>
            <FormField
              id="regPhone"
              label={t("phoneLabel")}
              hint={t("phoneSharedHint")}
              required
              className="min-w-0"
            >
              <Input
                id="regPhone"
                required
                value={regPhone}
                onChange={(e) => setRegPhone(e.target.value)}
              />
            </FormField>
            <FormField id="regName" label={t("fullNameLabel")} required className="min-w-0">
              <Input
                id="regName"
                required
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
              />
            </FormField>
            <FormField id="regAge" label={t("ageLabel")} className="min-w-0">
              <Input
                id="regAge"
                type="number"
                min={0}
                max={130}
                value={regAge}
                onChange={(e) => setRegAge(e.target.value)}
              />
            </FormField>
            <FormField id="regGender" label={t("genderLabel")} className="min-w-0">
              <Select
                id="regGender"
                value={regGender}
                onChange={(e) => setRegGender(e.target.value)}
              >
                <option value="male">{t("genderMale")}</option>
                <option value="female">{t("genderFemale")}</option>
                <option value="other">{t("genderOther")}</option>
              </Select>
            </FormField>
            <FormField id="regBloodGroup" label={t("bloodGroupLabel")} className="min-w-0">
              <Input
                id="regBloodGroup"
                value={regBloodGroup}
                onChange={(e) => setRegBloodGroup(e.target.value)}
              />
            </FormField>
            <FormField id="regAddress" label={t("addressLabel")} className="min-w-0">
              <Input
                id="regAddress"
                value={regAddress}
                onChange={(e) => setRegAddress(e.target.value)}
              />
            </FormField>
            <FormField id="regAllergies" label={t("allergiesLabel")} className="min-w-0">
              <Input
                id="regAllergies"
                value={regAllergies}
                onChange={(e) => setRegAllergies(e.target.value)}
              />
            </FormField>
            <FormField id="regConditions" label={t("conditionsLabel")} className="min-w-0">
              <Input
                id="regConditions"
                value={regConditions}
                onChange={(e) => setRegConditions(e.target.value)}
              />
            </FormField>
            <FormField id="regMedicines" label={t("medicinesLabel")} className="min-w-0">
              <Input
                id="regMedicines"
                value={regMedicines}
                onChange={(e) => setRegMedicines(e.target.value)}
              />
            </FormField>
            <div className="flex flex-wrap items-center gap-2 sm:col-span-2 lg:col-span-3">
              <Button type="submit" variant="primary" loading={registering}>
                {t("registerSubmit")}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => setShowRegister(false)}
              >
                {tCommon("cancel")}
              </Button>
            </div>
          </form>
        )}
      </section>

      {/* Selected Patient History & Check-In + Booking */}
      {selectedPatient && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* History, Identity Actions & Check-In */}
          <section className="min-w-0 space-y-4 rounded-lg border border-border bg-card p-4 shadow-subtle sm:p-5">
            {(() => {
              const regStatus = getRegistrationStatus(selectedPatient);
              const aliases = extractAliasStrings(selectedPatient.aliases);
              const isTemp = isTemporaryPatient(selectedPatient);
              const isExpired = regStatus === "expired";

              return (
                <>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h2 className="text-base font-semibold text-foreground">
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
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-status-danger-border bg-status-danger-bg p-3 text-xs text-status-danger-fg">
                      <span className="inline-flex items-center gap-1.5 font-medium">
                        <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                        {t("registrationExpiredBanner")}
                      </span>
                      {canWritePatients && (
                        <Button
                          type="button"
                          variant="danger"
                          size="sm"
                          onClick={() => openEditPanel("renew", selectedPatient)}
                        >
                          {t("renewBtn")}
                        </Button>
                      )}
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
                  {(canWritePatients || (isTemp && canMergePatients)) && (
                    <div className="flex flex-wrap gap-2">
                      {canWritePatients && (
                        <>
                          <Button
                            type="button"
                            size="sm"
                            variant={isExpired ? "warning" : "secondary"}
                            leftIcon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
                            onClick={() =>
                              editPanelMode === "renew"
                                ? setEditPanelMode("none")
                                : openEditPanel("renew", selectedPatient)
                            }
                          >
                            {t("renewBtn")}
                          </Button>

                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            leftIcon={<Pencil className="h-3.5 w-3.5" aria-hidden="true" />}
                            onClick={() =>
                              editPanelMode === "urgent"
                                ? setEditPanelMode("none")
                                : openEditPanel("urgent", selectedPatient)
                            }
                          >
                            {t("urgentUpdateBtn")}
                          </Button>
                        </>
                      )}

                      {isTemp && canMergePatients && (
                        <Button
                          type="button"
                          size="sm"
                          variant="warning"
                          leftIcon={<GitMerge className="h-3.5 w-3.5" aria-hidden="true" />}
                          onClick={handleOpenMerge}
                        >
                          {t("mergeBtn")}
                        </Button>
                      )}
                    </div>
                  )}

                  {/* Inline Renew / Urgent Update Form */}
                  {canWritePatients && editPanelMode !== "none" && (
                    <form
                      onSubmit={handleSavePatientEdit}
                      className="grid grid-cols-1 gap-3 rounded-lg border border-border bg-surface-subtle p-3 sm:grid-cols-2"
                    >
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground sm:col-span-2">
                        {editPanelMode === "renew"
                          ? t("renewPanelTitle")
                          : t("urgentPanelTitle")}
                      </h3>
                      <FormField id="editPhone" label={t("phoneLabel")} required className="min-w-0">
                        <Input
                          id="editPhone"
                          required
                          value={editPhone}
                          onChange={(e) => setEditPhone(e.target.value)}
                        />
                      </FormField>
                      <FormField id="editAddress" label={t("addressLabel")} className="min-w-0">
                        <Input
                          id="editAddress"
                          value={editAddress}
                          onChange={(e) => setEditAddress(e.target.value)}
                        />
                      </FormField>
                      <FormField id="editAllergies" label={t("allergiesLabel")} className="min-w-0">
                        <Input
                          id="editAllergies"
                          value={editAllergies}
                          onChange={(e) => setEditAllergies(e.target.value)}
                        />
                      </FormField>
                      <FormField id="editConditions" label={t("conditionsLabel")} className="min-w-0">
                        <Input
                          id="editConditions"
                          value={editConditions}
                          onChange={(e) => setEditConditions(e.target.value)}
                        />
                      </FormField>
                      <div className="min-w-0 sm:col-span-2">
                        <FormField id="editMedicines" label={t("medicinesLabel")}>
                          <Input
                            id="editMedicines"
                            value={editMedicines}
                            onChange={(e) => setEditMedicines(e.target.value)}
                          />
                        </FormField>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
                        <Button type="submit" size="sm" variant="primary" loading={savingEdit}>
                          {editPanelMode === "renew"
                            ? t("renewSubmitBtn")
                            : t("urgentSubmitBtn")}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setEditPanelMode("none")}
                        >
                          {tCommon("cancel")}
                        </Button>
                      </div>
                    </form>
                  )}

                  {/* Inline Merge Temporary Patient Panel */}
                  {isTemp && canMergePatients && showMergePanel && (
                    <form
                      onSubmit={handleMergeSubmit}
                      className="space-y-3 rounded-lg border border-status-warning-border bg-status-warning-bg/50 p-3"
                    >
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-status-warning-fg">
                        {t("mergePanelTitle")}
                      </h3>
                      <div className="flex flex-wrap gap-2">
                        <Input
                          type="search"
                          value={mergeSearch}
                          onChange={(e) => setMergeSearch(e.target.value)}
                          placeholder={t("mergeSearchPlaceholder")}
                          className="min-w-[160px] flex-1"
                        />
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          loading={busyKey === "merge-search"}
                          onClick={() => void loadMergeCandidates(mergeSearch)}
                        >
                          {t("searchBtn")}
                        </Button>
                      </div>
                      <FormField id="mergeTarget" label={t("mergeTargetLabel")} required>
                        <Select
                          id="mergeTarget"
                          required
                          value={mergeTargetId}
                          onChange={(e) => setMergeTargetId(e.target.value)}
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
                        </Select>
                      </FormField>
                      <FormField id="mergeReason" label={t("mergeReasonLabel")} required>
                        <Input
                          id="mergeReason"
                          required
                          value={mergeReason}
                          onChange={(e) => setMergeReason(e.target.value)}
                          placeholder={t("mergeReasonPlaceholder")}
                        />
                      </FormField>
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="submit"
                          size="sm"
                          variant="warning"
                          loading={merging}
                          disabled={!mergeTargetId}
                        >
                          {t("mergeSubmitBtn")}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setShowMergePanel(false)}
                        >
                          {tCommon("cancel")}
                        </Button>
                      </div>
                    </form>
                  )}

                  {/* Old IDs / Aliases */}
                  <div className="rounded-md border border-border bg-surface-subtle p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
                        <Link2 className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                        {t("aliasesLabel")}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {aliases.length === 0 ? (
                          <span className="text-xs text-muted-foreground">
                            {t("noAliases")}
                          </span>
                        ) : (
                          aliases.map((alias) => (
                            <Badge key={alias} tone="neutral" className="font-mono text-[11px]">
                              {alias}
                            </Badge>
                          ))
                        )}
                      </div>
                    </div>
                    {canWritePatients && (
                      <form onSubmit={handleAddAlias} className="mt-2.5 flex flex-wrap gap-2">
                        <Input
                          value={aliasInput}
                          onChange={(e) => setAliasInput(e.target.value)}
                          placeholder={t("addAliasPlaceholder")}
                          className="min-w-[160px] flex-1"
                        />
                        <Button
                          type="submit"
                          size="sm"
                          variant="secondary"
                          loading={addingAlias}
                          disabled={!aliasInput.trim()}
                        >
                          {t("addAliasBtn")}
                        </Button>
                      </form>
                    )}
                  </div>
                </>
              );
            })()}

            <div>
              <h3 className="text-sm font-semibold text-foreground">{t("historyTitle")}</h3>
              {historyLoading ? (
                <p className="mt-2 text-xs text-muted-foreground">{tCommon("loading")}</p>
              ) : !history || (history.visits ?? []).length === 0 ? (
                <EmptyState title={t("noVisits")} className="mt-2" />
              ) : (
                <div className="mt-2 space-y-2">
                  {(history.visits ?? []).map((v, idx) => {
                    const vid = String(v.id ?? "");
                    const vcode = String(v.visit_code ?? "");
                    const vstatus = String(v.status ?? "");
                    const apptIdFromVisit =
                      typeof v.appointment_id === "string" ? v.appointment_id : "";
                    const resolvedApptId =
                      apptIdFromVisit || appointmentIdByVisit[vid] || vid;
                    const canCheckInRow = vstatus === "hold" || vstatus === "confirmed";
                    const canCancelRow =
                      vstatus === "hold" ||
                      vstatus === "confirmed" ||
                      vstatus === "checked_in";

                    return (
                      <div
                        key={vid || idx}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle p-3 text-sm"
                      >
                        <div className="min-w-0 space-y-1">
                          <p className="font-mono font-semibold text-foreground">{vcode}</p>
                          <StatusBadge
                            label={tStatus(vstatus)}
                            tone={statusTone(vstatus)}
                          />
                        </div>
                        {canWriteAppointments && (canCheckInRow || canCancelRow) && (
                          <div className="flex flex-wrap items-center gap-2">
                            {canCheckInRow && (
                              <Button
                                type="button"
                                size="sm"
                                variant="primary"
                                loading={busyKey === `checkin-${vid}`}
                                onClick={() => void handleCheckIn(vid)}
                              >
                                {t("checkInBtn")}
                              </Button>
                            )}
                            {canCancelRow && (
                              <Button
                                type="button"
                                size="sm"
                                variant="danger"
                                leftIcon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}
                                loading={
                                  busyKey === "cancel-appt" &&
                                  cancelTarget?.visitId === vid
                                }
                                onClick={() =>
                                  openCancelModal({
                                    appointmentId: resolvedApptId,
                                    visitId: vid,
                                    visitCode: vcode
                                  })
                                }
                              >
                                {t("cancelApptBtn")}
                              </Button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          {/* Booking Flow */}
          <section className="min-w-0 rounded-lg border border-border bg-card p-4 shadow-subtle sm:p-5">
            <h2 className="text-base font-semibold text-foreground">{t("bookingTitle")}</h2>
            <form onSubmit={handleBook} className="mt-4 space-y-4">
              <div>
                <p className="mb-2 text-sm font-medium text-foreground">
                  {t("symptomsChecklist")}
                </p>
                <div className="flex flex-wrap gap-2">
                  {SYMPTOM_KEYS.map((key) => {
                    const active = selectedSymptoms.includes(key);
                    return (
                      <Button
                        key={key}
                        type="button"
                        size="sm"
                        variant={active ? "primary" : "outline"}
                        className="rounded-full"
                        onClick={() =>
                          setSelectedSymptoms((prev) =>
                            prev.includes(key)
                              ? prev.filter((item) => item !== key)
                              : [...prev, key]
                          )
                        }
                      >
                        {t(`symptoms.${key}`)}
                      </Button>
                    );
                  })}
                </div>
              </div>

              <FormField id="chiefComplaint" label={t("chiefComplaint")}>
                <Input
                  id="chiefComplaint"
                  value={chiefComplaint}
                  onChange={(e) => setChiefComplaint(e.target.value)}
                />
              </FormField>

              <div className="space-y-3 rounded-lg border border-border bg-surface-subtle p-3">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  loading={triageBusy}
                  onClick={() => void handleRunAiTriage()}
                  className="border-primary/40 text-primary hover:bg-primary/5"
                >
                  {t("runAiTriage")}
                </Button>

                {triage && (
                  <div className="space-y-2 rounded-md border border-border bg-card p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">
                        {t("aiSuggestionTitle")}
                      </span>
                      <StatusBadge
                        label={tStatus(triage.final_urgency)}
                        tone={statusTone(triage.final_urgency)}
                      />
                    </div>
                    <p className="text-foreground">
                      {t("aiSpecialty")}: <strong>{triage.final_specialty}</strong> ·{" "}
                      {t("aiModel")}: <code>{triage.model_version}</code>
                    </p>
                    {canOverrideAi && (
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="primary"
                          loading={busyKey === "ai-confirm"}
                          onClick={() => void handleAiConfirm()}
                        >
                          {t("aiConfirm")}
                        </Button>
                        <Input
                          value={triageReason}
                          onChange={(e) => setTriageReason(e.target.value)}
                          placeholder={t("aiOverrideReason")}
                          className="min-w-[160px] flex-1"
                        />
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          loading={busyKey === "ai-override"}
                          onClick={() => void handleAiOverride()}
                        >
                          {t("aiOverride")}
                        </Button>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <FormField id="bookingMode" label={t("bookingMode")} className="min-w-0">
                  <Select
                    id="bookingMode"
                    value={bookingMode}
                    onChange={(e) =>
                      setBookingMode(e.target.value as "online" | "walk_in" | "emergency")
                    }
                  >
                    <option value="online">{t("modeOnline")}</option>
                    <option value="walk_in">{t("modeWalkIn")}</option>
                    <option value="emergency">{t("modeEmergency")}</option>
                  </Select>
                </FormField>

                <FormField id="queueType" label={t("queueType")} className="min-w-0">
                  <Select
                    id="queueType"
                    value={queueType}
                    onChange={(e) =>
                      setQueueType(e.target.value as "fresh" | "report_review")
                    }
                  >
                    <option value="fresh">{t("queueFresh")}</option>
                    <option value="report_review">{t("queueReview")}</option>
                  </Select>
                </FormField>

                <FormField id="urgency" label={t("urgencyLabel")} className="min-w-0">
                  <Select
                    id="urgency"
                    value={urgency}
                    onChange={(e) =>
                      setUrgency(e.target.value as "routine" | "urgent" | "critical")
                    }
                  >
                    <option value="routine">{tStatus("routine")}</option>
                    <option value="urgent">{tStatus("urgent")}</option>
                    <option value="critical">{tStatus("critical")}</option>
                  </Select>
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField id="doctorSelect" label={t("doctorLabel")} className="min-w-0">
                  <Select
                    id="doctorSelect"
                    value={selectedDoctorId}
                    onChange={(e) => setSelectedDoctorId(e.target.value)}
                  >
                    {doctors.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.specialization ?? d.department})
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField id="slotDate" label={t("dateLabel")} className="min-w-0">
                  <Input
                    id="slotDate"
                    type="date"
                    value={slotDate}
                    onChange={(e) => setSlotDate(e.target.value)}
                  />
                </FormField>
              </div>

              {bookingMode === "online" && (
                <div>
                  <p className="mb-2 text-sm font-medium text-foreground">
                    {t("slotsTitle")}
                  </p>
                  {slotsLoading ? (
                    <p className="text-xs text-muted-foreground">{tCommon("loading")}</p>
                  ) : slots.length === 0 ? (
                    <EmptyState title={t("noSlots")} />
                  ) : (
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {slots.map((slot) => {
                        const isFree = slot.state === "free";
                        const isPicked = selectedSlotId === slot.id;
                        return (
                          <Button
                            key={slot.id}
                            type="button"
                            size="sm"
                            variant={isPicked ? "primary" : "outline"}
                            disabled={!isFree}
                            onClick={() => setSelectedSlotId(slot.id)}
                            className="min-w-0 px-2 text-xs"
                          >
                            <span className="truncate">
                              {slot.start_time.slice(0, 5)} ({tStatus(slot.state)})
                            </span>
                          </Button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              <div className="rounded-md border border-dashed border-border bg-surface-subtle p-3 text-xs text-muted-foreground">
                <p className="font-semibold text-foreground">{t("paymentStepTitle")}</p>
                <p className="mt-1">{t("paymentStepNote")}</p>
              </div>

              {canWriteAppointments && (
                <Button
                  type="submit"
                  variant="primary"
                  fullWidth
                  loading={booking}
                >
                  {t("bookSubmit")}
                </Button>
              )}
            </form>
          </section>
        </div>
      )}

      {/* Token Confirmation & Payment Step */}
      {lastBooking && (
        <section className="rounded-lg border-2 border-primary/30 bg-card p-4 shadow-subtle sm:p-5 print:border-foreground">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-primary">{t("tokenPrintTitle")}</h2>
            <div className="flex flex-wrap gap-2 print:hidden">
              {canWriteBilling && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    loading={busyKey === "counter-pay"}
                    onClick={() => void handleCounterPay()}
                  >
                    {t("collectCounterPay")}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    loading={busyKey === "online-order"}
                    onClick={() => void handleCreateOnlineOrder()}
                  >
                    {t("createOnlineOrder")}
                  </Button>
                </>
              )}
              {canWriteAppointments &&
                lastBooking.appointment.status !== "cancelled" &&
                lastBooking.appointment.status !== "completed" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="danger"
                    leftIcon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}
                    loading={
                      busyKey === "cancel-appt" &&
                      cancelTarget?.appointmentId === lastBooking.appointment.id
                    }
                    onClick={() =>
                      openCancelModal({
                        appointmentId: lastBooking.appointment.id,
                        visitId: lastBooking.visit.id,
                        visitCode: lastBooking.visit.visit_code
                      })
                    }
                  >
                    {t("cancelApptBtn")}
                  </Button>
                )}
              <Button
                type="button"
                size="sm"
                variant="outline"
                leftIcon={<Printer className="h-4 w-4" aria-hidden="true" />}
                onClick={() => window.print()}
              >
                {t("printToken")}
              </Button>
            </div>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">{t("visitCode")}</p>
              <p className="font-mono font-bold text-foreground">
                {lastBooking.visit.visit_code}
              </p>
            </div>
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">{t("tokenNumber")}</p>
              <p className="font-mono text-lg font-bold text-foreground">
                {lastBooking.token?.token_display ?? "-"}
              </p>
            </div>
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">{t("urgencyLabel")}</p>
              <StatusBadge
                label={tStatus(lastBooking.visit.urgency)}
                tone={statusTone(lastBooking.visit.urgency)}
              />
            </div>
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">{t("holdUntil")}</p>
              <p className="text-xs text-foreground">
                {lastBooking.appointment.hold_expires_at
                  ? new Date(lastBooking.appointment.hold_expires_at).toLocaleTimeString()
                  : tStatus(lastBooking.appointment.status)}
              </p>
            </div>
          </div>
        </section>
      )}

      {selectedPatient && (
        <ReportedUpdatesPanel canDecide={false} patientId={selectedPatient.id} />
      )}

      {/* Live Doctor Queue Board */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-foreground">{t("queueBoardTitle")}</h2>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              loading={queueLoading}
              leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => void loadQueue(selectedDoctorId, slotDate)}
            >
              {tCommon("refresh")}
            </Button>
            {canManageQueue && (
              <Button
                type="button"
                size="sm"
                variant="primary"
                loading={busyKey === "call-next"}
                onClick={() => void handleCallNext()}
              >
                {t("callNext")}
              </Button>
            )}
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

      {/* Cancel Appointment Modal */}
      <Modal
        open={Boolean(cancelTarget)}
        onClose={() => {
          if (busyKey !== "cancel-appt") {
            setCancelTarget(null);
            setCancelReason("");
          }
        }}
        closeOnBackdrop={busyKey !== "cancel-appt"}
        title={t("cancelApptBtn")}
        description={cancelTarget?.visitCode}
        size="sm"
      >
        <form onSubmit={handleConfirmCancelAppointment} className="space-y-4">
          <FormField id="cancelApptReason" label={t("cancelReasonPrompt")} required>
            <Input
              id="cancelApptReason"
              required
              minLength={2}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </FormField>
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={busyKey === "cancel-appt"}
              onClick={() => {
                setCancelTarget(null);
                setCancelReason("");
              }}
            >
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              variant="danger"
              loading={busyKey === "cancel-appt"}
              disabled={cancelReason.trim().length < 2}
            >
              {t("cancelApptBtn")}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
