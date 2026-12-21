"use client";

import {
  AlertTriangle,
  CheckSquare,
  ImagePlus,
  Plus,
  RefreshCw,
  ScanLine,
  Square,
  Upload
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent
} from "react";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

type ModalityRead = components["schemas"]["ModalityRead"];
type ModalitySlotRead = components["schemas"]["ModalitySlotRead"];
type RadiologyOrderRead = components["schemas"]["RadiologyOrderRead"];

const RADIOLOGY_STATUS_OPTIONS = [
  "ordered",
  "scheduled",
  "arrived",
  "scanned",
  "drafted",
  "verified",
  "published"
] as const;

function statusTone(st: string): StatusTone {
  switch (st) {
    case "published":
    case "verified":
      return "success";
    case "drafted":
    case "scanned":
      return "warning";
    case "STAT":
    case "urgent":
      return "danger";
    default:
      return "info";
  }
}

export function RadiologyConsole() {
  const t = useTranslations("radiology");
  const tMod = useTranslations("modules.radiology");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWrite = hasPermission("radiology:write");
  const canVerify = hasPermission("radiology:verify");
  const canManageModalities =
    hasPermission("radiology:verify") || hasPermission("admin:settings");

  const [modalities, setModalities] = useState<ModalityRead[]>([]);
  const [orders, setOrders] = useState<RadiologyOrderRead[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [slots, setSlots] = useState<ModalitySlotRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Order creation form
  const [visitId, setVisitId] = useState("");
  const [modCode, setModCode] = useState("XRAY");
  const [studyName, setStudyName] = useState("Chest PA View");
  const [priority, setPriority] = useState<"routine" | "urgent" | "STAT">("routine");
  const [creatingOrder, setCreatingOrder] = useState(false);

  // Scheduling & Arrival
  const [slotDate, setSlotDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slotTime, setSlotTime] = useState("09:00");
  const [bookingSlot, setBookingSlot] = useState(false);

  const [identityOk, setIdentityOk] = useState(true);
  const [contrastReq, setContrastReq] = useState(false);
  const [allergyOk, setAllergyOk] = useState(true);
  const [hasAllergy, setHasAllergy] = useState(false);
  const [pregnancyOk, setPregnancyOk] = useState(true);
  const [savingArrival, setSavingArrival] = useState(false);

  const [scanningOrderId, setScanningOrderId] = useState<string | null>(null);

  // Image upload
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [imageNotes, setImageNotes] = useState("");
  const [uploadingImage, setUploadingImage] = useState(false);

  // Draft & Verify
  const [draftText, setDraftText] = useState("");
  const [urgentFinding, setUrgentFinding] = useState(false);
  const [urgentNotes, setUrgentNotes] = useState("");
  const [savingDraft, setSavingDraft] = useState(false);

  const [editedText, setEditedText] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [verifyingAction, setVerifyingAction] = useState<
    "approve" | "edit_approve" | "reject" | null
  >(null);
  const [publishingId, setPublishingId] = useState<string | null>(null);

  // Upsert modality modal
  const [modalityModalOpen, setModalityModalOpen] = useState(false);
  const [modFormCode, setModFormCode] = useState("");
  const [modFormName, setModFormName] = useState("");
  const [savingModality, setSavingModality] = useState(false);

  const loadAll = useCallback(
    async (st?: string) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const [modRes, ordRes] = await Promise.all([
          apiClient.GET("/api/v1/radiology/modalities"),
          apiClient.GET("/api/v1/radiology/orders", {
            params: { query: st ? { status: st } : {} }
          })
        ]);
        const firstError = modRes.error || ordRes.error;
        if (firstError) {
          const msg = extractApiError(firstError, tCommon("errorGeneric"));
          setErrorMsg(msg);
          pushToast({ title: msg, variant: "error" });
        }
        const modList = modRes.data ?? [];
        setModalities(modList);
        if (modList.length > 0 && !modList.some((m) => m.code === modCode)) {
          setModCode(modList[0].code);
        }
        const list = ordRes.data ?? [];
        setOrders(list);
        setSelectedId((prev) =>
          prev && list.some((o) => o.id === prev) ? prev : (list[0]?.id ?? "")
        );
      } catch (err) {
        const msg = extractApiError(err, tCommon("errorGeneric"));
        setErrorMsg(msg);
        pushToast({ title: msg, variant: "error" });
      } finally {
        setLoading(false);
      }
    },
    [modCode, pushToast, tCommon]
  );

  useEffect(() => {
    void loadAll(statusFilter);
  }, [loadAll, statusFilter]);

  const selectedOrder = orders.find((o) => o.id === selectedId) ?? null;

  useEffect(() => {
    if (!selectedOrder) {
      setSlots([]);
      return;
    }
    let active = true;
    const loadSlots = async () => {
      setLoadingSlots(true);
      try {
        const { data, error } = await apiClient.GET("/api/v1/radiology/slots", {
          params: {
            query: { modality: selectedOrder.modality_code, slot_date: slotDate }
          }
        });
        if (!active) return;
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          setSlots([]);
          return;
        }
        const nextSlots = data ?? [];
        setSlots(nextSlots);
        const free = nextSlots.filter((s) => s.status === "free");
        setSlotTime((prev) =>
          free.some((s) => s.slot_time === prev) ? prev : (free[0]?.slot_time ?? "")
        );
      } catch (err) {
        if (!active) return;
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
        setSlots([]);
      } finally {
        if (active) setLoadingSlots(false);
      }
    };
    void loadSlots();
    return () => {
      active = false;
    };
  }, [selectedOrder, slotDate, pushToast, tCommon]);

  const freeSlots = useMemo(
    () => slots.filter((s) => s.status === "free"),
    [slots]
  );

  const handleCreateOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || creatingOrder) return;
    if (!visitId.trim() || !studyName.trim() || !modCode) return;

    setCreatingOrder(true);
    try {
      const { error } = await apiClient.POST("/api/v1/radiology/orders", {
        body: {
          visit_id: visitId.trim(),
          modality_code: modCode,
          study_name: studyName.trim(),
          priority
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("orderCreated"), variant: "success" });
      setVisitId("");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCreatingOrder(false);
    }
  };

  const handleSchedule = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selectedOrder || bookingSlot || !slotTime) return;

    setBookingSlot(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/schedule",
        {
          params: { path: { order_id: selectedOrder.id } },
          body: { scheduled_date: slotDate, slot_time: slotTime }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("slotBooked"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setBookingSlot(false);
    }
  };

  const handleArrival = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selectedOrder || savingArrival) return;

    setSavingArrival(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/arrival-check",
        {
          params: { path: { order_id: selectedOrder.id } },
          body: {
            identity_verified: identityOk,
            contrast_required: contrastReq,
            allergy_checked: allergyOk,
            has_contrast_allergy: hasAllergy,
            pregnancy_screened: pregnancyOk,
            is_pregnant: false
          }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("arrivalSaved"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingArrival(false);
    }
  };

  const handleScan = async (orderId: string) => {
    if (!canWrite || scanningOrderId) return;

    setScanningOrderId(orderId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/scan",
        {
          params: { path: { order_id: orderId } }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("scanCompleted"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setScanningOrderId(null);
    }
  };

  const handleUploadImage = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selectedOrder || uploadingImage) return;

    let fileToSend: File | null = imageFile;
    if (!fileToSend && imageUrl.trim()) {
      const refPayload = JSON.stringify({
        reference: imageUrl.trim(),
        notes: imageNotes.trim() || undefined
      });
      fileToSend = new File([refPayload], "study-reference.json", {
        type: "application/json"
      });
    }

    if (!fileToSend) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }

    setUploadingImage(true);
    try {
      const formData = new FormData();
      formData.append("file", fileToSend);
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/images",
        {
          params: { path: { order_id: selectedOrder.id } },
          body: formData as unknown as { file: string }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("imageUploadedToast"), variant: "success" });
      setImageFile(null);
      setImageUrl("");
      setImageNotes("");
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setUploadingImage(false);
    }
  };

  const handleDraft = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selectedOrder || !draftText.trim() || savingDraft) return;

    setSavingDraft(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/report-draft",
        {
          params: { path: { order_id: selectedOrder.id } },
          body: {
            draft_text: draftText.trim(),
            urgent_finding: urgentFinding,
            urgent_notes: urgentNotes.trim() || undefined
          }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("draftSaved"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingDraft(false);
    }
  };

  const handleVerify = async (action: "approve" | "edit_approve" | "reject") => {
    if (!canVerify || !selectedOrder || verifyingAction || publishingId) return;

    setVerifyingAction(action);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/verify",
        {
          params: { path: { order_id: selectedOrder.id } },
          body: {
            action,
            edited_report_text:
              action === "edit_approve" ? editedText.trim() || undefined : undefined,
            rejection_reason:
              action === "reject" ? rejectReason.trim() || undefined : undefined
          }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("verifiedSuccess"), variant: "success" });
      setRejectReason("");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setVerifyingAction(null);
    }
  };

  const handlePublish = async (orderId: string) => {
    if (!canVerify || verifyingAction || publishingId) return;

    setPublishingId(orderId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/radiology/orders/{order_id}/publish",
        {
          params: { path: { order_id: orderId } }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("publishedSuccess"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setPublishingId(null);
    }
  };

  const handleSaveModality = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageModalities || savingModality) return;
    if (!modFormCode.trim() || !modFormName.trim()) return;

    setSavingModality(true);
    try {
      const { error } = await apiClient.POST("/api/v1/radiology/modalities", {
        body: {
          code: modFormCode.trim().toUpperCase(),
          name: modFormName.trim(),
          room_name: "Imaging Suite 1",
          slot_duration_minutes: 30,
          price: "1200.00",
          tax_percent: "0.00"
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("modalitySavedToast"), variant: "success" });
      setModalityModalOpen(false);
      setModFormCode("");
      setModFormName("");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingModality(false);
    }
  };

  const arrivalItems = [
    { key: "identity", label: t("identityCheck"), checked: identityOk, toggle: () => setIdentityOk((v) => !v) },
    { key: "contrast", label: t("contrastReq"), checked: contrastReq, toggle: () => setContrastReq((v) => !v) },
    { key: "allergy", label: t("allergyCheck"), checked: allergyOk, toggle: () => setAllergyOk((v) => !v) },
    { key: "hasAllergy", label: t("hasContrastAllergy"), checked: hasAllergy, toggle: () => setHasAllergy((v) => !v) },
    { key: "pregnancy", label: t("pregnancyCheck"), checked: pregnancyOk, toggle: () => setPregnancyOk((v) => !v) }
  ];

  const verifyBusy = Boolean(verifyingAction || publishingId);

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            <div className="w-full sm:w-44">
              <Select
                aria-label={t("statusFilter")}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">{t("statusFilter")}</option>
                {RADIOLOGY_STATUS_OPTIONS.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </Select>
            </div>
            {canManageModalities ? (
              <Button
                variant="outline"
                size="md"
                leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
                onClick={() => setModalityModalOpen(true)}
              >
                {t("addModalityTitle")}
              </Button>
            ) : null}
            <Button
              variant="outline"
              size="md"
              loading={loading}
              disabled={loading}
              leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              onClick={() => void loadAll(statusFilter)}
            >
              {tCommon("refresh")}
            </Button>
          </div>
        }
      />

      {errorMsg ? (
        <div
          role="alert"
          className="rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          {errorMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-4 lg:col-span-5">
          {canWrite ? (
            <form
              onSubmit={(e) => void handleCreateOrder(e)}
              className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle"
            >
              <h2 className="text-sm font-semibold text-foreground">{t("orderTab")}</h2>
              <FormField id="rad-visit" label={t("visitId")} required>
                <Input
                  id="rad-visit"
                  value={visitId}
                  onChange={(e) => setVisitId(e.target.value)}
                  required
                />
              </FormField>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="min-w-0">
                  <FormField id="rad-mod" label={t("modality")}>
                    <Select
                      id="rad-mod"
                      value={modCode}
                      onChange={(e) => setModCode(e.target.value)}
                    >
                      {modalities.map((m) => (
                        <option key={m.code} value={m.code}>
                          {m.code}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                </div>
                <div className="min-w-0">
                  <FormField id="rad-prio" label={t("priority")}>
                    <Select
                      id="rad-prio"
                      value={priority}
                      onChange={(e) =>
                        setPriority(e.target.value as "routine" | "urgent" | "STAT")
                      }
                    >
                      <option value="routine">routine</option>
                      <option value="urgent">urgent</option>
                      <option value="STAT">STAT</option>
                    </Select>
                  </FormField>
                </div>
              </div>
              <FormField id="rad-study" label={t("studyName")} required>
                <Input
                  id="rad-study"
                  value={studyName}
                  onChange={(e) => setStudyName(e.target.value)}
                  required
                />
              </FormField>
              <Button
                type="submit"
                fullWidth
                loading={creatingOrder}
                disabled={creatingOrder || modalities.length === 0}
              >
                {t("createOrderBtn")}
              </Button>
            </form>
          ) : null}

          <div className="rounded-lg border border-border bg-card p-4 shadow-subtle">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">
                {t("worklistTitle")}
              </h2>
              <Badge tone="neutral">{orders.length}</Badge>
            </div>
            {loading ? (
              <p className="py-4 text-sm text-muted-foreground">{tCommon("loading")}</p>
            ) : orders.length === 0 ? (
              <EmptyState
                icon={<ScanLine className="h-5 w-5" aria-hidden="true" />}
                title={t("noOrders")}
              />
            ) : (
              <ul className="space-y-2">
                {orders.map((ord) => {
                  const isSelected = ord.id === selectedId;
                  return (
                    <li key={ord.id}>
                      <Button
                        type="button"
                        variant={isSelected ? "secondary" : "outline"}
                        fullWidth
                        onClick={() => setSelectedId(ord.id)}
                        className={cn(
                          "h-auto flex-col items-stretch justify-start gap-1.5 p-3 text-left font-normal",
                          isSelected && "border-primary bg-accent/50"
                        )}
                      >
                        <div className="flex w-full items-center justify-between gap-2">
                          <span className="min-w-0 truncate font-mono text-sm font-semibold text-foreground">
                            {ord.order_code} · {ord.modality_code}
                          </span>
                          <StatusBadge
                            label={ord.priority}
                            tone={statusTone(ord.priority)}
                          />
                        </div>
                        <div className="flex w-full items-center justify-between gap-2 text-xs text-muted-foreground">
                          <span className="min-w-0 truncate">{ord.study_name}</span>
                          <StatusBadge label={ord.status} tone={statusTone(ord.status)} />
                        </div>
                      </Button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="min-w-0 space-y-4 lg:col-span-7">
          {selectedOrder ? (
            <>
              {selectedOrder.report?.urgent_finding ? (
                <div
                  role="alert"
                  className="flex items-start gap-3 rounded-lg border-2 border-status-danger-border bg-status-danger-bg p-4 text-status-danger-fg"
                >
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-sm font-bold">{t("urgentFinding")}</p>
                    <p className="mt-1 break-words text-xs">
                      {selectedOrder.report.urgent_notes ?? "—"}
                    </p>
                  </div>
                </div>
              ) : null}

              <div className="rounded-lg border border-border bg-card p-4 shadow-subtle">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="break-words font-mono text-base font-bold text-foreground">
                      {selectedOrder.order_code} · {selectedOrder.patient_code}
                    </h3>
                    <p className="break-words text-xs text-muted-foreground">
                      {selectedOrder.modality_code} — {selectedOrder.study_name} ·{" "}
                      {selectedOrder.accession_id ?? "—"}
                    </p>
                  </div>
                  {canWrite ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={scanningOrderId === selectedOrder.id}
                      disabled={Boolean(scanningOrderId)}
                      onClick={() => void handleScan(selectedOrder.id)}
                    >
                      {t("completeScanBtn")}
                    </Button>
                  ) : null}
                </div>
              </div>

              {canWrite ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <form
                    onSubmit={(e) => void handleSchedule(e)}
                    className="min-w-0 space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle"
                  >
                    <h4 className="text-sm font-semibold text-foreground">
                      {t("scheduleTitle")}
                    </h4>
                    <FormField id="rad-slot-date" label={t("slotDate")}>
                      <Input
                        id="rad-slot-date"
                        type="date"
                        value={slotDate}
                        onChange={(e) => setSlotDate(e.target.value)}
                      />
                    </FormField>
                    <FormField id="rad-slot-time" label={t("slotTime")}>
                      <Select
                        id="rad-slot-time"
                        value={slotTime}
                        disabled={loadingSlots || freeSlots.length === 0}
                        onChange={(e) => setSlotTime(e.target.value)}
                      >
                        {freeSlots.length === 0 ? (
                          <option value="">{tCommon("noData")}</option>
                        ) : (
                          freeSlots.map((s) => (
                            <option key={s.slot_time} value={s.slot_time}>
                              {s.slot_time}
                            </option>
                          ))
                        )}
                      </Select>
                    </FormField>
                    <Button
                      type="submit"
                      fullWidth
                      size="sm"
                      loading={bookingSlot}
                      disabled={bookingSlot || loadingSlots || !slotTime}
                    >
                      {t("bookSlotBtn")}
                    </Button>
                  </form>

                  <form
                    onSubmit={(e) => void handleArrival(e)}
                    className="min-w-0 space-y-2.5 rounded-lg border border-border bg-card p-4 shadow-subtle"
                  >
                    <h4 className="text-sm font-semibold text-foreground">
                      {t("arrivalTitle")}
                    </h4>
                    <div className="space-y-2">
                      {arrivalItems.map((item) => (
                        <Button
                          key={item.key}
                          type="button"
                          role="checkbox"
                          aria-checked={item.checked}
                          variant={item.checked ? "secondary" : "outline"}
                          size="sm"
                          fullWidth
                          disabled={savingArrival}
                          onClick={item.toggle}
                          leftIcon={
                            item.checked ? (
                              <CheckSquare
                                className="h-4 w-4 text-primary"
                                aria-hidden="true"
                              />
                            ) : (
                              <Square
                                className="h-4 w-4 text-muted-foreground"
                                aria-hidden="true"
                              />
                            )
                          }
                          className="justify-start text-left font-normal"
                        >
                          <span className="min-w-0 truncate">{item.label}</span>
                        </Button>
                      ))}
                    </div>
                    <Button
                      type="submit"
                      fullWidth
                      size="sm"
                      loading={savingArrival}
                      disabled={savingArrival}
                    >
                      {t("saveArrivalBtn")}
                    </Button>
                  </form>
                </div>
              ) : null}

              {canWrite || selectedOrder.image_refs.length > 0 ? (
                <div className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                      <ImagePlus className="h-4 w-4 text-primary" aria-hidden="true" />
                      {t("uploadImageTitle")}
                    </h4>
                    <Badge tone="info">{selectedOrder.image_refs.length}</Badge>
                  </div>

                  {selectedOrder.image_refs.length > 0 ? (
                    <ul className="space-y-2">
                      {selectedOrder.image_refs.map((ref, idx) => (
                        <li
                          key={`${String(ref.uri ?? idx)}-${idx}`}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2 text-xs"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="truncate font-mono font-medium text-foreground">
                              {String(ref.filename ?? "study")}
                            </p>
                            {ref.uri ? (
                              <p className="truncate text-muted-foreground">
                                {String(ref.uri)}
                              </p>
                            ) : null}
                          </div>
                          {ref.content_type ? (
                            <Badge tone="neutral">{String(ref.content_type)}</Badge>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}

                  {canWrite ? (
                    <form
                      onSubmit={(e) => void handleUploadImage(e)}
                      className="space-y-3"
                    >
                      <Input
                        ref={fileInputRef}
                        id="rad-image-file"
                        type="file"
                        aria-label={t("uploadImageTitle")}
                        onChange={(e) =>
                          setImageFile(e.target.files?.[0] ?? null)
                        }
                        className="py-2 file:mr-3 file:rounded-sm file:border-0 file:bg-secondary file:px-3 file:py-1 file:text-xs file:font-medium file:text-secondary-foreground"
                      />
                      <FormField id="rad-image-url" label={t("imageUrlLabel")}>
                        <Input
                          id="rad-image-url"
                          value={imageUrl}
                          onChange={(e) => setImageUrl(e.target.value)}
                        />
                      </FormField>
                      <FormField id="rad-image-notes" label={t("imageNotesLabel")}>
                        <Textarea
                          id="rad-image-notes"
                          rows={2}
                          value={imageNotes}
                          onChange={(e) => setImageNotes(e.target.value)}
                        />
                      </FormField>
                      <Button
                        type="submit"
                        size="sm"
                        loading={uploadingImage}
                        disabled={
                          uploadingImage || (!imageFile && !imageUrl.trim())
                        }
                        leftIcon={<Upload className="h-4 w-4" aria-hidden="true" />}
                      >
                        {t("uploadImageBtn")}
                      </Button>
                    </form>
                  ) : null}
                </div>
              ) : null}

              {canWrite ? (
                <form
                  onSubmit={(e) => void handleDraft(e)}
                  className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle"
                >
                  <h4 className="text-sm font-semibold text-foreground">
                    {t("draftTitle")}
                  </h4>
                  <FormField id="rad-draft" label={t("draftText")} required>
                    <Textarea
                      id="rad-draft"
                      rows={3}
                      value={draftText}
                      onChange={(e) => setDraftText(e.target.value)}
                      required
                    />
                  </FormField>
                  <Button
                    type="button"
                    role="checkbox"
                    aria-checked={urgentFinding}
                    variant={urgentFinding ? "danger" : "outline"}
                    size="sm"
                    disabled={savingDraft}
                    onClick={() => setUrgentFinding((v) => !v)}
                    leftIcon={
                      urgentFinding ? (
                        <CheckSquare className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Square
                          className="h-4 w-4 text-muted-foreground"
                          aria-hidden="true"
                        />
                      )
                    }
                  >
                    {t("urgentFinding")}
                  </Button>
                  {urgentFinding ? (
                    <FormField id="rad-urgent-notes" label={t("urgentNotes")}>
                      <Input
                        id="rad-urgent-notes"
                        value={urgentNotes}
                        onChange={(e) => setUrgentNotes(e.target.value)}
                      />
                    </FormField>
                  ) : null}
                  <Button
                    type="submit"
                    size="sm"
                    loading={savingDraft}
                    disabled={savingDraft}
                  >
                    {t("saveDraftBtn")}
                  </Button>
                </form>
              ) : null}

              {selectedOrder.report ? (
                <div className="rounded-lg border border-border bg-card p-4 shadow-subtle">
                  <h4 className="mb-2 text-xs font-semibold uppercase text-muted-foreground">
                    {t("aiAssistTitle")} ({selectedOrder.report.ai_model_version ?? "—"})
                  </h4>
                  <pre className="overflow-x-auto rounded-md border border-status-info-border bg-status-info-bg p-2.5 font-mono text-xs text-status-info-fg">
                    {JSON.stringify(selectedOrder.report.ai_measurements, null, 2)}
                  </pre>
                  {selectedOrder.report.ai_summary ? (
                    <p className="mt-2 break-words text-xs text-muted-foreground">
                      {selectedOrder.report.ai_summary}
                    </p>
                  ) : null}
                </div>
              ) : null}

              {canVerify ? (
                <div className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle">
                  <h4 className="text-sm font-semibold text-foreground">
                    {t("verifyTitle")}
                  </h4>
                  <FormField id="rad-edited-rep" label={t("editedReportText")}>
                    <Textarea
                      id="rad-edited-rep"
                      rows={2}
                      value={editedText}
                      onChange={(e) => setEditedText(e.target.value)}
                    />
                  </FormField>
                  <FormField id="rad-reject-reason" label={t("rejectionReason")}>
                    <Input
                      id="rad-reject-reason"
                      value={rejectReason}
                      onChange={(e) => setRejectReason(e.target.value)}
                    />
                  </FormField>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      loading={verifyingAction === "approve"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("approve")}
                    >
                      {t("approveBtn")}
                    </Button>
                    <Button
                      variant="warning"
                      size="sm"
                      loading={verifyingAction === "edit_approve"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("edit_approve")}
                    >
                      {t("editApproveBtn")}
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      loading={verifyingAction === "reject"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("reject")}
                    >
                      {t("rejectBtn")}
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={publishingId === selectedOrder.id}
                      disabled={verifyBusy}
                      onClick={() => void handlePublish(selectedOrder.id)}
                      className="sm:ml-auto"
                    >
                      {t("publishBtn")}
                    </Button>
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <div className="space-y-4 rounded-lg border border-border bg-card p-4 shadow-subtle">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-foreground">
                  {t("modality")} ({modalities.length})
                </h3>
                {canManageModalities ? (
                  <Button
                    variant="outline"
                    size="sm"
                    leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setModalityModalOpen(true)}
                  >
                    {t("addModalityTitle")}
                  </Button>
                ) : null}
              </div>
              {modalities.length === 0 ? (
                <EmptyState
                  icon={<ScanLine className="h-5 w-5" aria-hidden="true" />}
                  title={tCommon("noData")}
                />
              ) : (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {modalities.map((mod) => (
                    <div
                      key={mod.id}
                      className="flex min-w-0 items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-mono text-xs font-semibold text-foreground">
                          {mod.code}
                        </p>
                        <p className="truncate text-xs text-muted-foreground">
                          {mod.name}
                        </p>
                      </div>
                      <Badge tone="info">{mod.room_name}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <Modal
        open={modalityModalOpen}
        onClose={() => {
          if (!savingModality) setModalityModalOpen(false);
        }}
        title={t("addModalityTitle")}
        footer={
          <>
            <Button
              variant="outline"
              disabled={savingModality}
              onClick={() => setModalityModalOpen(false)}
            >
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              form="rad-modality-form"
              loading={savingModality}
              disabled={savingModality}
            >
              {t("addModalityBtn")}
            </Button>
          </>
        }
      >
        <form
          id="rad-modality-form"
          onSubmit={(e) => void handleSaveModality(e)}
          className="space-y-4"
        >
          <FormField id="rad-mod-code" label={t("modalityCodeLabel")} required>
            <Input
              id="rad-mod-code"
              value={modFormCode}
              onChange={(e) => setModFormCode(e.target.value)}
              minLength={2}
              maxLength={24}
              required
            />
          </FormField>
          <FormField id="rad-mod-name" label={t("modalityNameLabel")} required>
            <Input
              id="rad-mod-name"
              value={modFormName}
              onChange={(e) => setModFormName(e.target.value)}
              minLength={2}
              maxLength={120}
              required
            />
          </FormField>
        </form>
      </Modal>
    </div>
  );
}
