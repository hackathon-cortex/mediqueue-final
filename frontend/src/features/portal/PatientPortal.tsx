"use client";

import { AlertTriangle, FileDown, RefreshCw, Smartphone, UserCheck, XCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { Alert } from "@/components/Alert";
import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Card, CardTitle } from "@/components/Card";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { Spinner } from "@/components/Spinner";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, downloadApiBlob, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type PatientRead = components["schemas"]["PatientRead"];
type StaffRead = components["schemas"]["StaffRead"];
type SlotRead = components["schemas"]["SlotRead"];
type VisitRead = components["schemas"]["VisitRead"];
type LabOrderRead = components["schemas"]["LabOrderRead"];
type RadiologyOrderRead = components["schemas"]["RadiologyOrderRead"];
type PrescriptionRead = components["schemas"]["PrescriptionRead"];
type BillRead = components["schemas"]["BillRead"];
type BillDetailResponse = components["schemas"]["BillDetailResponse"];
type QueueTokenRead = components["schemas"]["QueueTokenRead"];
type PatientReportedUpdateRead = components["schemas"]["PatientReportedUpdateRead"];

type PatientExtended = PatientRead & {
  registration_number?: string | null;
  registration_expires_at?: string | null;
  registration_status?: string | null;
  is_temporary?: boolean;
  preferred_language?: string | null;
};

type VisitExtended = VisitRead & {
  appointment_id?: string | null;
  scheduled_date?: string | null;
  scheduled_time?: string | null;
  hold_expires_at?: string | null;
};

type PaymentOrderInfo = components["schemas"]["PaymentOrderCreateResponse"] & {
  visit_code?: string;
};

const DEFAULT_CANCEL_REASON = "Patient requested cancellation";

function formatDateDDMMYYYY(value?: string | null): string {
  if (!value) return "—";
  const dateOnlyMatch = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (dateOnlyMatch) {
    return `${dateOnlyMatch[3]}/${dateOnlyMatch[2]}/${dateOnlyMatch[1]}`;
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  const day = String(parsed.getDate()).padStart(2, "0");
  const month = String(parsed.getMonth() + 1).padStart(2, "0");
  const year = parsed.getFullYear();
  return `${day}/${month}/${year}`;
}

function isHoldExpired(visit: VisitExtended): boolean {
  if (visit.status !== "hold" || !visit.hold_expires_at) return false;
  const expiresAt = new Date(visit.hold_expires_at).getTime();
  return Number.isFinite(expiresAt) && expiresAt <= Date.now();
}

function getPortalRegStatus(
  patient: PatientExtended
): "active" | "expired" | "temporary" {
  if (patient.registration_status === "expired") return "expired";
  if (
    patient.is_temporary ||
    patient.registration_status === "temporary" ||
    patient.patient_code.startsWith("TMP-")
  ) {
    return "temporary";
  }
  return "active";
}

function portalRegTone(status: "active" | "expired" | "temporary"): StatusTone {
  if (status === "expired") return "danger";
  if (status === "temporary") return "warning";
  return "success";
}

function visitStatusTone(status: string): StatusTone {
  if (status === "cancelled" || status === "expired") return "danger";
  if (status === "hold") return "warning";
  if (status === "confirmed" || status === "checked_in" || status === "completed") {
    return "success";
  }
  return "info";
}

export function PatientPortal() {
  const t = useTranslations("portal");
  const tAuth = useTranslations("auth");
  const tMod = useTranslations("modules.portal");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [patientProfile, setPatientProfile] = useState<PatientExtended | null>(null);

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [doctorId, setDoctorId] = useState("");
  const [slotDate, setSlotDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slots, setSlots] = useState<SlotRead[]>([]);
  const [slotId, setSlotId] = useState("");
  const [symptoms, setSymptoms] = useState("");
  const [triageSummary, setTriageSummary] = useState<string | null>(null);

  const [visits, setVisits] = useState<VisitExtended[]>([]);
  const [labReports, setLabReports] = useState<LabOrderRead[]>([]);
  const [radReports, setRadReports] = useState<RadiologyOrderRead[]>([]);
  const [prescriptions, setPrescriptions] = useState<PrescriptionRead[]>([]);
  const [bills, setBills] = useState<BillRead[]>([]);
  const [billDetails, setBillDetails] = useState<Record<string, BillDetailResponse>>({});
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);

  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [editAddress, setEditAddress] = useState("");
  const [editEmergencyContact, setEditEmergencyContact] = useState("");
  const [editBloodGroup, setEditBloodGroup] = useState("");
  const [editLanguage, setEditLanguage] = useState<"en" | "hi" | "gu">("en");
  const [newPhoneInput, setNewPhoneInput] = useState("");
  const [phoneChangeOtp, setPhoneChangeOtp] = useState("");
  const [phoneChangeOtpSent, setPhoneChangeOtpSent] = useState(false);
  const [reportedAllergy, setReportedAllergy] = useState("");
  const [reportedConditions, setReportedConditions] = useState("");
  const [reportedMedName, setReportedMedName] = useState("");
  const [reportedUpdates, setReportedUpdates] = useState<PatientReportedUpdateRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<VisitExtended | null>(null);
  const [cancelReason, setCancelReason] = useState(DEFAULT_CANCEL_REASON);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [paymentOrderModal, setPaymentOrderModal] = useState<PaymentOrderInfo | null>(null);
  const cancelInFlightRef = useRef(false);
  const payInFlightRef = useRef(false);

  const doctorById = useMemo(() => {
    const map = new Map<string, StaffRead>();
    for (const d of doctors) {
      map.set(d.id, d);
    }
    return map;
  }, [doctors]);

  const formatVisitSummary = useCallback(
    (visit: VisitExtended) => {
      const doc = visit.doctor_id ? doctorById.get(visit.doctor_id) : undefined;
      const doctorLabel = doc
        ? `${doc.full_name}${doc.specialization || doc.department ? ` (${doc.specialization ?? doc.department})` : ""}`
        : visit.visit_type;
      const dateLabel = visit.scheduled_date
        ? formatDateDDMMYYYY(visit.scheduled_date)
        : formatDateDDMMYYYY(visit.created_at);
      const timeLabel = visit.scheduled_time ? visit.scheduled_time.slice(0, 5) : "";
      return {
        doctorLabel,
        dateLabel,
        timeLabel,
        slotLabel: timeLabel ? `${dateLabel} · ${timeLabel}` : dateLabel
      };
    },
    [doctorById]
  );

  useEffect(() => {
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }
  }, [doctorId]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [dRes, vRes, lRes, rRes, rxRes, bRes, ptRes] = await Promise.all([
        apiClient.GET("/api/v1/doctors"),
        apiClient.GET("/api/v1/visits"),
        apiClient.GET("/api/v1/lab/orders"),
        apiClient.GET("/api/v1/radiology/orders"),
        apiClient.GET("/api/v1/prescriptions"),
        apiClient.GET("/api/v1/bills"),
        user?.patient_id
          ? apiClient.GET("/api/v1/patients/{patient_id}", {
              params: { path: { patient_id: user.patient_id } }
            })
          : Promise.resolve({ data: undefined, error: undefined })
      ]);

      const firstError =
        dRes.error ??
        vRes.error ??
        lRes.error ??
        rRes.error ??
        rxRes.error ??
        bRes.error ??
        ptRes.error;
      if (firstError) {
        pushToast({
          title: extractApiError(firstError, tCommon("errorGeneric")),
          variant: "error"
        });
      }

      if (ptRes.data) {
        const pt = ptRes.data as PatientExtended;
        setPatientProfile(pt);
        setEditAddress(pt.address ?? "");
        setEditEmergencyContact(pt.emergency_contact ?? "");
        setEditBloodGroup(pt.blood_group ?? "");
        const lang = pt.preferred_language;
        setEditLanguage(lang === "hi" || lang === "gu" ? lang : "en");
      }
      if (user?.patient_id) {
        const updRes = await apiClient.GET("/api/v1/patients/reported-updates", {
          params: { query: { patient_id: user.patient_id } }
        });
        if (!updRes.error && updRes.data) {
          setReportedUpdates(updRes.data);
        }
      }
      const docList = dRes.data ?? [];
      setDoctors(docList);
      const activeDocId = doctorId || vRes.data?.[0]?.doctor_id || docList[0]?.id || "";
      if (docList.length > 0) {
        setDoctorId((prev) => prev || docList[0].id);
      }
      setVisits((vRes.data ?? []) as VisitExtended[]);
      setLabReports(lRes.data ?? []);
      setRadReports(rRes.data ?? []);
      setPrescriptions(rxRes.data ?? []);
      const billList = bRes.data ?? [];
      setBills(billList);

      if (activeDocId) {
        const qRes = await apiClient.GET("/api/v1/queue", {
          params: { query: { doctor: activeDocId } }
        });
        if (qRes.error) {
          pushToast({
            title: extractApiError(qRes.error, tCommon("errorGeneric")),
            variant: "error"
          });
        } else {
          setQueueItems(qRes.data?.items ?? []);
        }
      }

      const detailMap: Record<string, BillDetailResponse> = {};
      for (const b of billList.slice(0, 5)) {
        const det = await apiClient.GET("/api/v1/bills/{bill_id}", {
          params: { path: { bill_id: b.id } }
        });
        if (det.data) {
          detailMap[b.id] = det.data;
        }
      }
      setBillDetails(detailMap);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setLoading(false);
    }
  }, [doctorId, pushToast, tCommon, user?.patient_id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const loadSlots = useCallback(async () => {
    if (!doctorId) return;
    try {
      const { data, error } = await apiClient.GET("/api/v1/doctors/{doctor_id}/slots", {
        params: { path: { doctor_id: doctorId }, query: { date: slotDate } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      const free = (data ?? []).filter((s) => s.state === "free");
      setSlots(free);
      setSlotId((prev) =>
        prev && free.some((s) => s.id === prev) ? prev : free[0]?.id ?? ""
      );
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    }
  }, [doctorId, pushToast, slotDate, tCommon]);

  useEffect(() => {
    void loadSlots();
  }, [loadSlots]);

  const { status: wsStatus } = useWebSocket<{
    doctor_id?: string;
    items?: QueueTokenRead[];
  }>("/ws/queue", {
    onMessage: (msg) => {
      if (!Array.isArray(msg?.items)) return;
      const incoming = msg.items;
      const scopedDoctorId = msg.doctor_id ?? incoming[0]?.doctor_id;
      if (incoming.length === 0 && !scopedDoctorId) {
        return;
      }
      setQueueItems((prev) => {
        if (scopedDoctorId) {
          const retained = prev.filter((item) => item.doctor_id !== scopedDoctorId);
          return [...retained, ...incoming];
        }
        const byId = new Map(prev.map((item) => [item.id, item]));
        for (const item of incoming) {
          byId.set(item.id, item);
        }
        return Array.from(byId.values());
      });
    },
    onReconnect: () => {
      void loadAll();
    }
  });

  useWebSocket<{
    event?: string;
    doctor_id?: string;
    slot_date?: string;
    date?: string;
  }>("/ws/slots", {
    enabled: Boolean(doctorId),
    onMessage: (msg) => {
      if (!msg) return;
      const msgDoc = msg.doctor_id;
      const msgDate = msg.slot_date ?? msg.date;
      if (msgDoc && msgDoc !== doctorId) return;
      if (msgDate && msgDate !== slotDate) return;
      void loadSlots();
    },
    onReconnect: () => {
      void loadSlots();
    }
  });

  const handleBook = async (e: FormEvent) => {
    e.preventDefault();
    if (!user?.patient_id || !doctorId) return;

    setBusyKey("book");
    try {
      const symArr = symptoms
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      let urgency: "routine" | "urgent" | "critical" = "routine";
      if (symArr.length > 0) {
        const triRes = await apiClient.POST("/api/v1/ai/triage", {
          body: {
            patient_id: user.patient_id,
            symptoms: symArr,
            age: patientProfile?.age ?? 35
          }
        });
        if (triRes.error) {
          pushToast({
            title: extractApiError(triRes.error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        if (triRes.data) {
          urgency = triRes.data.suggested_urgency as typeof urgency;
          setTriageSummary(
            `${triRes.data.suggested_urgency.toUpperCase()} (${triRes.data.suggested_specialty})`
          );
        }
      }

      const { data, error } = await apiClient.POST("/api/v1/appointments", {
        body: {
          patient_id: user.patient_id,
          doctor_id: doctorId,
          slot_id: slotId || undefined,
          scheduled_date: slotDate,
          booking_mode: "online",
          urgency,
          queue_type: "fresh",
          symptoms: symArr
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("bookedMsg"), variant: "success" });
      setSymptoms("");
      await loadAll();
      await loadSlots();
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handlePayOnline = async (visit: VisitExtended) => {
    if (payInFlightRef.current || isHoldExpired(visit)) return;
    payInFlightRef.current = true;
    setBusyKey(`pay-${visit.id}`);
    try {
      const { data, error } = await apiClient.POST("/api/v1/payments/create-order", {
        body: { visit_id: visit.id, payment_mode: "upi", is_advance: false }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setPaymentOrderModal({ ...data, visit_code: visit.visit_code });
      pushToast({
        title: t("paymentCreated"),
        description: `${data.gateway_order_id} (INR ${(data.amount_paise / 100).toFixed(2)})`,
        variant: "success"
      });
      await loadAll();
      await loadSlots();
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      payInFlightRef.current = false;
      setBusyKey(null);
    }
  };

  const openCancelModal = (visit: VisitExtended) => {
    setCancelReason(DEFAULT_CANCEL_REASON);
    setCancelError(null);
    setCancelTarget(visit);
  };

  const closeCancelModal = () => {
    if (cancelInFlightRef.current || busyKey?.startsWith("cancel-")) return;
    setCancelTarget(null);
    setCancelError(null);
  };

  const handleConfirmCancelAppointment = async () => {
    if (!cancelTarget || cancelInFlightRef.current) return;
    const trimmedReason = cancelReason.trim() || DEFAULT_CANCEL_REASON;
    if (trimmedReason.length < 2) {
      setCancelError(t("cancelReasonValidation"));
      return;
    }

    cancelInFlightRef.current = true;
    setCancelError(null);
    setBusyKey(`cancel-${cancelTarget.id}`);
    try {
      const { error } = await apiClient.POST("/api/v1/visits/{visit_id}/cancel", {
        params: { path: { visit_id: cancelTarget.id } },
        body: { reason: trimmedReason }
      });
      if (error) {
        const msg = extractApiError(error, tCommon("errorGeneric"));
        setCancelError(msg);
        pushToast({ title: msg, variant: "error" });
        return;
      }
      pushToast({
        title: t("apptCancelledToast"),
        description: cancelTarget.visit_code,
        variant: "success"
      });
      setCancelTarget(null);
      setCancelError(null);
      await loadAll();
      await loadSlots();
    } catch (err) {
      const msg = extractApiError(err, tCommon("errorGeneric"));
      setCancelError(msg);
      pushToast({ title: msg, variant: "error" });
    } finally {
      cancelInFlightRef.current = false;
      setBusyKey(null);
    }
  };

  const handleDownloadInvoice = async (invoiceId: string) => {
    setBusyKey(`invoice-${invoiceId}`);
    try {
      const blob = await downloadApiBlob(`/api/v1/invoices/${invoiceId}/pdf`);
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener,noreferrer");
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleSubmitFeedback = async (e: FormEvent) => {
    e.preventDefault();
    if (!comment.trim()) return;
    setBusyKey("feedback");
    try {
      const { error } = await apiClient.POST("/api/v1/feedback", {
        body: {
          category: "feedback",
          rating: Number(rating),
          department: "OPD",
          comment: comment.trim()
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setComment("");
      pushToast({ title: t("feedbackSent"), variant: "success" });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!patientProfile) return;
    setBusyKey("save-profile");
    try {
      const { data, error } = await apiClient.PATCH("/api/v1/patients/{patient_id}", {
        params: { path: { patient_id: patientProfile.id } },
        body: {
          address: editAddress.trim() || null,
          emergency_contact: editEmergencyContact.trim() || null,
          blood_group: editBloodGroup.trim() || null,
          preferred_language: editLanguage
        }
      });
      if (error || !data) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
      setPatientProfile(data as PatientExtended);
      pushToast({ title: t("profileSavedToast"), variant: "success" });
    } catch (err) {
      pushToast({ title: extractApiError(err, tCommon("errorGeneric")), variant: "error" });
    } finally {
      setBusyKey(null);
    }
  };

  const handleRequestPhoneChangeOtp = async () => {
    if (!patientProfile || !newPhoneInput.trim()) return;
    setBusyKey("req-phone-otp");
    try {
      const { error } = await apiClient.POST("/api/v1/patients/{patient_id}/phone-change/request", {
        params: { path: { patient_id: patientProfile.id } },
        body: { new_phone: newPhoneInput.trim() }
      });
      if (error) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
      setPhoneChangeOtpSent(true);
      pushToast({ title: tAuth("otpSentMessage"), variant: "info" });
    } catch (err) {
      pushToast({ title: extractApiError(err, tCommon("errorGeneric")), variant: "error" });
    } finally {
      setBusyKey(null);
    }
  };

  const handleConfirmPhoneChange = async (e: FormEvent) => {
    e.preventDefault();
    if (!patientProfile || !newPhoneInput.trim() || !phoneChangeOtp.trim()) return;
    setBusyKey("confirm-phone");
    try {
      const { data, error } = await apiClient.POST("/api/v1/patients/{patient_id}/phone-change/confirm", {
        params: { path: { patient_id: patientProfile.id } },
        body: { new_phone: newPhoneInput.trim(), otp: phoneChangeOtp.trim() }
      });
      if (error || !data) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
      setPatientProfile(data as PatientExtended);
      setNewPhoneInput("");
      setPhoneChangeOtp("");
      setPhoneChangeOtpSent(false);
      pushToast({ title: t("phoneChangedToast"), variant: "success" });
    } catch (err) {
      pushToast({ title: extractApiError(err, tCommon("errorGeneric")), variant: "error" });
    } finally {
      setBusyKey(null);
    }
  };

  const handleSubmitClinicalReport = async (e: FormEvent) => {
    e.preventDefault();
    if (!patientProfile) return;
    const body: components["schemas"]["PatientUpdate"] = {};
    if (reportedAllergy.trim()) {
      body.allergies = [{ substance: reportedAllergy.trim(), severity: "moderate" }];
    }
    if (reportedConditions.trim()) {
      body.chronic_conditions = reportedConditions
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    }
    if (reportedMedName.trim()) {
      body.current_medicines = [{ name: reportedMedName.trim() }];
    }
    if (
      body.allergies === undefined &&
      body.chronic_conditions === undefined &&
      body.current_medicines === undefined
    ) {
      return;
    }
    setBusyKey("clinical-report");
    try {
      const { error } = await apiClient.PATCH("/api/v1/patients/{patient_id}", {
        params: { path: { patient_id: patientProfile.id } },
        body
      });
      if (error) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
      setReportedAllergy("");
      setReportedConditions("");
      setReportedMedName("");
      pushToast({ title: t("clinicalReportSubmittedToast"), variant: "success" });
      await loadAll();
    } catch (err) {
      pushToast({ title: extractApiError(err, tCommon("errorGeneric")), variant: "error" });
    } finally {
      setBusyKey(null);
    }
  };

  const myVisitIds = new Set(visits.map((v) => v.id));
  const myTokens = queueItems.filter((q) => myVisitIds.has(q.visit_id));
  const hasPatientProfile = Boolean(user?.patient_id);

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="info" dot>
              <Smartphone className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{t("pwaReady")}</span>
            </Badge>
            <Button
              type="button"
              variant="outline"
              size="sm"
              loading={loading}
              leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              onClick={() => void loadAll()}
            >
              {tCommon("refresh")}
            </Button>
          </div>
        }
      />

      <WsStatusBanner status={wsStatus} />

      {!hasPatientProfile && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-status-warning-border bg-status-warning-bg p-4 text-sm text-status-warning-fg shadow-subtle"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{t("noPatientProfileHint")}</span>
        </div>
      )}

      {patientProfile && (
        <Card glass className="p-5">
          {(() => {
            const regStatus = getPortalRegStatus(patientProfile);
            return (
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-teal-500 to-emerald-500 text-white shadow-sm">
                    <UserCheck className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-text-tertiary">{t("identityTitle")}</p>
                    <p className="truncate font-display text-base font-bold text-text-primary">
                      {patientProfile.full_name}{" "}
                      <span className="font-sans text-sm font-normal text-text-tertiary">
                        · {patientProfile.phone}
                      </span>
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-5 text-xs">
                  <div>
                    <span className="block text-text-tertiary">{t("patientCode")}</span>
                    <span className="font-mono font-bold text-teal-700">
                      {patientProfile.patient_code}
                    </span>
                  </div>
                  <div>
                    <span className="block text-text-tertiary">{t("registrationNumber")}</span>
                    <span className="font-mono font-semibold text-text-primary">
                      {patientProfile.registration_number ?? "—"}
                    </span>
                  </div>
                  <div>
                    <span className="block text-text-tertiary">{t("registrationExpires")}</span>
                    <span className="font-mono font-medium text-text-primary">
                      {formatDateDDMMYYYY(patientProfile.registration_expires_at)}
                    </span>
                  </div>
                  <div>
                    <span className="block text-text-tertiary">{t("registrationStatus")}</span>
                    <StatusBadge
                      label={tStatus(regStatus)}
                      tone={portalRegTone(regStatus)}
                    />
                  </div>
                </div>
              </div>
            );
          })()}
        </Card>
      )}

      {patientProfile && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="space-y-4 p-5">
            <CardTitle className="text-base">{t("selfServiceTitle")}</CardTitle>
            <form onSubmit={(e) => void handleSaveProfile(e)} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField id="pt-addr" label={t("addressLabel")} className="sm:col-span-2">
                <Input
                  id="pt-addr"
                  value={editAddress}
                  onChange={(e) => setEditAddress(e.target.value)}
                />
              </FormField>
              <FormField id="pt-emerg" label={t("emergencyContactLabel")}>
                <Input
                  id="pt-emerg"
                  value={editEmergencyContact}
                  onChange={(e) => setEditEmergencyContact(e.target.value)}
                />
              </FormField>
              <FormField id="pt-bg" label={t("bloodGroupLabel")}>
                <Input
                  id="pt-bg"
                  value={editBloodGroup}
                  onChange={(e) => setEditBloodGroup(e.target.value)}
                />
              </FormField>
              <FormField id="pt-lang" label={t("preferredLanguageLabel")}>
                <Select
                  id="pt-lang"
                  value={editLanguage}
                  onChange={(e) => setEditLanguage(e.target.value as "en" | "hi" | "gu")}
                >
                  <option value="en">English</option>
                  <option value="hi">हिन्दी</option>
                  <option value="gu">ગુજરાતી</option>
                </Select>
              </FormField>
              <div className="flex items-end">
                <Button type="submit" fullWidth loading={busyKey === "save-profile"}>
                  {t("saveProfileBtn")}
                </Button>
              </div>
            </form>

            <form
              onSubmit={(e) => void handleConfirmPhoneChange(e)}
              className="space-y-2 border-t border-border pt-3"
            >
              <p className="text-xs font-semibold text-foreground">{t("phoneChangeTitle")}</p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  value={newPhoneInput}
                  onChange={(e) => setNewPhoneInput(e.target.value)}
                  placeholder={t("newPhoneLabel")}
                  className="min-w-0 flex-1"
                />
                <Button
                  type="button"
                  variant="secondary"
                  loading={busyKey === "req-phone-otp"}
                  disabled={!newPhoneInput.trim()}
                  onClick={() => void handleRequestPhoneChangeOtp()}
                >
                  {t("requestPhoneOtpBtn")}
                </Button>
              </div>
              {phoneChangeOtpSent && (
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Input
                    value={phoneChangeOtp}
                    onChange={(e) => setPhoneChangeOtp(e.target.value)}
                    placeholder="OTP"
                    className="min-w-0 flex-1"
                  />
                  <Button type="submit" loading={busyKey === "confirm-phone"}>
                    {t("confirmPhoneBtn")}
                  </Button>
                </div>
              )}
            </form>
          </Card>

          <Card className="space-y-4 p-5">
            <div>
              <CardTitle className="text-base">{t("reportedUpdatesTitle")}</CardTitle>
              <p className="text-xs text-muted-foreground">{t("reportedUpdatesHint")}</p>
            </div>
            <form onSubmit={(e) => void handleSubmitClinicalReport(e)} className="space-y-3">
              <FormField id="pt-rep-allergy" label={t("reportedAllergySubstance")}>
                <Input
                  id="pt-rep-allergy"
                  value={reportedAllergy}
                  onChange={(e) => setReportedAllergy(e.target.value)}
                />
              </FormField>
              <FormField id="pt-rep-cond" label={t("reportedConditionsLabel")}>
                <Input
                  id="pt-rep-cond"
                  value={reportedConditions}
                  onChange={(e) => setReportedConditions(e.target.value)}
                />
              </FormField>
              <FormField id="pt-rep-med" label={t("reportedMedName")}>
                <Input
                  id="pt-rep-med"
                  value={reportedMedName}
                  onChange={(e) => setReportedMedName(e.target.value)}
                />
              </FormField>
              <Button type="submit" variant="secondary" loading={busyKey === "clinical-report"}>
                {t("submitClinicalReportBtn")}
              </Button>
            </form>
            {reportedUpdates.length > 0 && (
              <div className="space-y-1.5 border-t border-border pt-2">
                {reportedUpdates.slice(0, 4).map((u) => (
                  <div
                    key={u.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface-subtle px-2.5 py-1.5 text-xs"
                  >
                    <span className="truncate font-mono text-[11px] text-foreground">
                      {JSON.stringify(u.payload_json)}
                    </span>
                    <StatusBadge
                      label={
                        u.status === "accepted"
                          ? t("statusAccepted")
                          : u.status === "rejected"
                            ? t("statusRejected")
                            : t("statusPending")
                      }
                      tone={
                        u.status === "accepted"
                          ? "success"
                          : u.status === "rejected"
                            ? "danger"
                            : "warning"
                      }
                    />
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={(e) => void handleBook(e)}
          className="page-card min-w-0 space-y-4 lg:col-span-5"
        >
          <CardTitle className="text-base">{t("bookTitle")}</CardTitle>
          {!hasPatientProfile && (
            <Alert type="warning" message={t("noPatientProfileHint")} />
          )}
          <FormField id="pt-sym" label={t("symptomsLabel")}>
            <Textarea
              id="pt-sym"
              rows={2}
              value={symptoms}
              onChange={(e) => setSymptoms(e.target.value)}
            />
          </FormField>
          {triageSummary ? (
            <Alert type="info" message={triageSummary} />
          ) : null}
          <FormField id="pt-doc" label={t("doctorSelect")}>
            <Select
              id="pt-doc"
              value={doctorId}
              onChange={(e) => setDoctorId(e.target.value)}
            >
              {doctors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.department})
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="min-w-0">
              <Input
                type="date"
                aria-label={t("slotSelect")}
                value={slotDate}
                onChange={(e) => setSlotDate(e.target.value)}
              />
            </div>
            <div className="min-w-0">
              <Select
                aria-label={t("slotSelect")}
                value={slotId}
                onChange={(e) => setSlotId(e.target.value)}
              >
                {slots.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.start_time.slice(0, 5)}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <Button
            type="submit"
            variant="primary"
            fullWidth
            loading={busyKey === "book"}
            disabled={!hasPatientProfile || !doctorId}
          >
            {t("bookBtn")}
          </Button>
        </form>

        <div className="min-w-0 space-y-5 lg:col-span-7">
          <Card className="p-5">
            <CardTitle className="mb-3 text-base">{t("liveQueueTitle")}</CardTitle>
            {myTokens.length === 0 ? (
              <EmptyState title={tCommon("noData")} />
            ) : (
              <div className="flex flex-wrap gap-3">
                {myTokens.map((tok) => (
                  <div
                    key={tok.id}
                    className="pulse-ring rounded-xl border border-teal-200 bg-teal-50 p-3.5 text-xs text-teal-900"
                  >
                    <span className="font-mono text-lg font-bold text-teal-700">
                      {tok.token_display}
                    </span>
                    <p className="mt-0.5">
                      #{tok.position ?? 1} · ~{tok.estimated_wait_minutes} min · {tStatus(tok.status)}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <CardTitle className="mb-3 text-base">{t("visitsTitle")}</CardTitle>
            {loading ? (
              <div className="flex items-center gap-2 py-4 text-sm text-text-tertiary">
                <Spinner size="sm" />
                <span>{tCommon("loading")}</span>
              </div>
            ) : visits.length === 0 ? (
              <EmptyState title={tCommon("noData")} />
            ) : (
              <ul className="space-y-2.5 text-xs">
                {visits.slice(0, 5).map((v) => {
                  const holdExpired = isHoldExpired(v);
                  const canCancelVisit =
                    (v.status === "hold" || v.status === "confirmed") && !holdExpired;
                  const summary = formatVisitSummary(v);
                  return (
                    <li
                      key={v.id}
                      className="queue-row flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border-muted bg-surface-subtle p-3.5 transition-colors hover:border-teal-200"
                    >
                      <div className="min-w-0 space-y-0.5 text-text-primary">
                        <div className="text-sm">
                          <strong className="font-mono font-semibold text-teal-700">
                            {v.visit_code}
                          </strong>{" "}
                          · <span className="font-medium">{summary.doctorLabel}</span>
                        </div>
                        <p className="font-mono text-xs text-text-tertiary">{summary.slotLabel}</p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge
                          label={holdExpired ? t("holdExpired") : tStatus(v.status)}
                          tone={holdExpired ? "danger" : visitStatusTone(v.status)}
                        />
                        {v.status === "hold" ? (
                          <Button
                            type="button"
                            size="sm"
                            variant="primary"
                            disabled={holdExpired}
                            loading={busyKey === `pay-${v.id}`}
                            onClick={() => void handlePayOnline(v)}
                          >
                            {t("payNowBtn")}
                          </Button>
                        ) : null}
                        {v.status === "hold" || v.status === "confirmed" ? (
                          <Button
                            type="button"
                            size="sm"
                            variant="danger"
                            disabled={!canCancelVisit}
                            leftIcon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}
                            loading={busyKey === `cancel-${v.id}`}
                            onClick={() => openCancelModal(v)}
                          >
                            {t("cancelApptBtn")}
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
        <Card hover className="min-w-0 p-5">
          <CardTitle className="mb-3 text-base">{t("reportsTitle")}</CardTitle>
          {labReports.length === 0 && radReports.length === 0 ? (
            <EmptyState title={tCommon("noData")} />
          ) : (
            <ul className="space-y-2 text-xs">
              {labReports.map((l) => (
                <li
                  key={l.id}
                  className="rounded-xl border border-border-muted bg-surface-subtle p-2.5 text-text-primary"
                >
                  <strong className="font-mono text-teal-700">{l.order_code}</strong> (LAB) · {tStatus(l.status)}
                </li>
              ))}
              {radReports.map((r) => (
                <li
                  key={r.id}
                  className="rounded-xl border border-border-muted bg-surface-subtle p-2.5 text-text-primary"
                >
                  <strong className="font-mono text-teal-700">{r.order_code}</strong> ({r.modality_code}) ·{" "}
                  {r.study_name}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card hover className="min-w-0 p-5">
          <CardTitle className="mb-3 text-base">{t("prescriptionsTitle")}</CardTitle>
          {prescriptions.length === 0 ? (
            <EmptyState title={tCommon("noData")} />
          ) : (
            <ul className="space-y-2 text-xs">
              {prescriptions.slice(0, 5).map((rx) => (
                <li
                  key={rx.id}
                  className="rounded-xl border border-border-muted bg-surface-subtle p-2.5 text-text-primary"
                >
                  <strong className="font-mono text-teal-700">{rx.prescription_code}</strong> v{rx.version} ·{" "}
                  {(rx.items ?? []).map((i) => i.medicine_name).join(", ")}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card hover className="min-w-0 p-5">
          <CardTitle className="mb-3 text-base">{t("billsTitle")}</CardTitle>
          {bills.length === 0 ? (
            <EmptyState title={tCommon("noData")} />
          ) : (
            <ul className="space-y-2 text-xs">
              {bills.slice(0, 5).map((b) => (
                <li
                  key={b.id}
                  className="space-y-2 rounded-xl border border-border-muted bg-surface-subtle p-2.5 text-text-primary"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="font-mono text-teal-700">{b.bill_code}</strong>
                    <span className="font-mono font-semibold">INR {b.net_total}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(billDetails[b.id]?.invoices ?? []).map((inv) => (
                      <Button
                        key={inv.id}
                        type="button"
                        size="sm"
                        variant="outline"
                        loading={busyKey === `invoice-${inv.id}`}
                        leftIcon={<FileDown className="h-3.5 w-3.5" aria-hidden="true" />}
                        onClick={() => void handleDownloadInvoice(inv.id)}
                      >
                        {inv.invoice_number}
                      </Button>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <form
        onSubmit={(e) => void handleSubmitFeedback(e)}
        className="page-card space-y-4 p-5"
      >
        <CardTitle className="text-base">{t("feedbackTitle")}</CardTitle>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <FormField id="pt-rate" label={t("rating")} className="min-w-0">
            <Select
              id="pt-rate"
              value={rating}
              onChange={(e) => setRating(Number(e.target.value))}
            >
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={n}>
                  {n} / 5
                </option>
              ))}
            </Select>
          </FormField>
          <div className="min-w-0 md:col-span-3">
            <FormField id="pt-comm" label={t("comment")}>
              <Input
                id="pt-comm"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                required
              />
            </FormField>
          </div>
        </div>
        <Button
          type="submit"
          variant="primary"
          loading={busyKey === "feedback"}
        >
          {t("submitFeedbackBtn")}
        </Button>
      </form>

      <Modal
        open={Boolean(cancelTarget)}
        onClose={closeCancelModal}
        closeOnBackdrop={!busyKey?.startsWith("cancel-")}
        title={t("cancelModalTitle")}
        description={t("cancelModalDesc")}
        size="sm"
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              onClick={closeCancelModal}
              disabled={Boolean(busyKey?.startsWith("cancel-"))}
            >
              {t("keepApptBtn")}
            </Button>
            <Button
              type="button"
              variant="danger"
              loading={Boolean(cancelTarget && busyKey === `cancel-${cancelTarget.id}`)}
              disabled={Boolean(cancelTarget && busyKey === `cancel-${cancelTarget.id}`)}
              onClick={() => void handleConfirmCancelAppointment()}
            >
              {t("confirmCancelBtn")}
            </Button>
          </>
        }
      >
        {cancelTarget ? (() => {
          const summary = formatVisitSummary(cancelTarget);
          return (
            <div className="space-y-4">
              <div className="space-y-1 rounded-md border border-border bg-surface-subtle p-3 text-sm">
                <p className="font-mono text-xs text-muted-foreground">{cancelTarget.visit_code}</p>
                <p className="font-medium text-foreground">{summary.doctorLabel}</p>
                <p className="text-xs text-muted-foreground">{summary.slotLabel}</p>
              </div>
              <FormField id="pt-cancel-reason" label={t("cancelReasonLabel")}>
                <Textarea
                  id="pt-cancel-reason"
                  rows={2}
                  maxLength={255}
                  value={cancelReason}
                  onChange={(e) => {
                    setCancelReason(e.target.value);
                    if (cancelError) setCancelError(null);
                  }}
                  placeholder={t("cancelReasonPlaceholder")}
                />
              </FormField>
              {cancelError ? (
                <div
                  role="alert"
                  className="rounded-md border border-status-danger-border bg-status-danger-bg p-3 text-xs text-status-danger-fg"
                >
                  {cancelError}
                </div>
              ) : null}
            </div>
          );
        })() : null}
      </Modal>

      <Modal
        open={Boolean(paymentOrderModal)}
        onClose={() => setPaymentOrderModal(null)}
        title={t("paymentModalTitle")}
        description={t("paymentModalDesc")}
        size="sm"
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              onClick={() => setPaymentOrderModal(null)}
            >
              {tCommon("close")}
            </Button>
            <Button
              type="button"
              variant="primary"
              loading={loading}
              onClick={() => {
                void loadAll();
                void loadSlots();
                setPaymentOrderModal(null);
              }}
            >
              {t("paymentRefreshBtn")}
            </Button>
          </>
        }
      >
        {paymentOrderModal ? (
          <div className="space-y-2 rounded-md border border-border bg-surface-subtle p-3 text-sm">
            <div className="flex justify-between gap-2">
              <span className="text-muted-foreground">{t("paymentOrderId")}</span>
              <span className="font-mono text-xs font-medium text-foreground">
                {paymentOrderModal.gateway_order_id}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-muted-foreground">{t("paymentProvider")}</span>
              <span className="font-medium uppercase text-foreground">
                {paymentOrderModal.provider}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-muted-foreground">{t("paymentAmount")}</span>
              <span className="font-semibold text-foreground">
                {paymentOrderModal.currency} {(paymentOrderModal.amount_paise / 100).toFixed(2)}
              </span>
            </div>
            {paymentOrderModal.visit_code ? (
              <div className="flex justify-between gap-2">
                <span className="text-muted-foreground">{t("paymentVisitCode")}</span>
                <span className="font-mono text-xs font-medium text-foreground">
                  {paymentOrderModal.visit_code}
                </span>
              </div>
            ) : null}
            <p className="pt-2 text-xs text-muted-foreground">{t("paymentMockHint")}</p>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
