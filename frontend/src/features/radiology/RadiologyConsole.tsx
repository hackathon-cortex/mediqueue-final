"use client";

import { AlertTriangle, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type ModalityRead = components["schemas"]["ModalityRead"];
type ModalitySlotRead = components["schemas"]["ModalitySlotRead"];
type RadiologyOrderRead = components["schemas"]["RadiologyOrderRead"];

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
  const { user, hasPermission } = useAuth();
  const { pushToast } = useToast();

  const [modalities, setModalities] = useState<ModalityRead[]>([]);
  const [orders, setOrders] = useState<RadiologyOrderRead[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [slots, setSlots] = useState<ModalitySlotRead[]>([]);
  const [loading, setLoading] = useState(true);

  // Order creation form (for doctors)
  const [visitId, setVisitId] = useState("");
  const [modCode, setModCode] = useState("XRAY");
  const [studyName, setStudyName] = useState("Chest PA View");
  const [priority, setPriority] = useState<"routine" | "urgent" | "STAT">("routine");

  // Scheduling & Arrival
  const [slotDate, setSlotDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slotTime, setSlotTime] = useState("09:00");
  const [identityOk, setIdentityOk] = useState(true);
  const [contrastReq, setContrastReq] = useState(false);
  const [allergyOk, setAllergyOk] = useState(true);
  const [hasAllergy, setHasAllergy] = useState(false);
  const [pregnancyOk, setPregnancyOk] = useState(true);

  // Draft & Verify
  const [draftText, setDraftText] = useState("");
  const [urgentFinding, setUrgentFinding] = useState(false);
  const [urgentNotes, setUrgentNotes] = useState("");
  const [editedText, setEditedText] = useState("");
  const [rejectReason, setRejectReason] = useState("");

  const loadAll = useCallback(async (st?: string) => {
    setLoading(true);
    const [modRes, ordRes] = await Promise.all([
      apiClient.GET("/api/v1/radiology/modalities"),
      apiClient.GET("/api/v1/radiology/orders", {
        params: { query: st ? { status: st } : {} }
      })
    ]);
    setModalities(modRes.data ?? []);
    const list = ordRes.data ?? [];
    setOrders(list);
    setSelectedId((prev) => (prev && list.some((o) => o.id === prev) ? prev : (list[0]?.id ?? "")));
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadAll(statusFilter);
  }, [loadAll, statusFilter]);

  const selectedOrder = orders.find((o) => o.id === selectedId) ?? null;

  useEffect(() => {
    if (!selectedOrder) return;
    const loadSlots = async () => {
      const { data } = await apiClient.GET("/api/v1/radiology/slots", {
        params: {
          query: { modality: selectedOrder.modality_code, slot_date: slotDate }
        }
      });
      setSlots(data ?? []);
    };
    void loadSlots();
  }, [selectedOrder, slotDate]);

  const handleCreateOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (!visitId.trim()) return;
    const { error } = await apiClient.POST("/api/v1/radiology/orders", {
      body: {
        visit_id: visitId.trim(),
        modality_code: modCode,
        study_name: studyName.trim(),
        priority
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("orderCreated"), variant: "success" });
    setVisitId("");
    await loadAll(statusFilter);
  };

  const handleSchedule = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedOrder) return;
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/schedule", {
      params: { path: { order_id: selectedOrder.id } },
      body: { scheduled_date: slotDate, slot_time: slotTime }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("slotBooked"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleArrival = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedOrder) return;
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/arrival-check", {
      params: { path: { order_id: selectedOrder.id } },
      body: {
        identity_verified: identityOk,
        contrast_required: contrastReq,
        allergy_checked: allergyOk,
        has_contrast_allergy: hasAllergy,
        pregnancy_screened: pregnancyOk,
        is_pregnant: false
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("arrivalSaved"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleScan = async (orderId: string) => {
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/scan", {
      params: { path: { order_id: orderId } }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("scanCompleted"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleDraft = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedOrder || !draftText.trim()) return;
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/report-draft", {
      params: { path: { order_id: selectedOrder.id } },
      body: {
        draft_text: draftText.trim(),
        urgent_finding: urgentFinding,
        urgent_notes: urgentNotes.trim() || undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("draftSaved"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleVerify = async (action: "approve" | "edit_approve" | "reject") => {
    if (!selectedOrder) return;
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/verify", {
      params: { path: { order_id: selectedOrder.id } },
      body: {
        action,
        edited_report_text: action === "edit_approve" ? editedText.trim() || undefined : undefined,
        rejection_reason: action === "reject" ? rejectReason.trim() || undefined : undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("verifiedSuccess"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handlePublish = async (orderId: string) => {
    const { error } = await apiClient.POST("/api/v1/radiology/orders/{order_id}/publish", {
      params: { path: { order_id: orderId } }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("publishedSuccess"), variant: "success" });
    await loadAll(statusFilter);
  };

  const canOrder = user?.role === "doctor";
  const canVerify = hasPermission("radiology:verify");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex items-center gap-2">
            <select
              aria-label={t("statusFilter")}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">{t("statusFilter")}</option>
              <option value="ordered">ordered</option>
              <option value="scheduled">scheduled</option>
              <option value="arrived">arrived</option>
              <option value="scanned">scanned</option>
              <option value="drafted">drafted</option>
              <option value="verified">verified</option>
              <option value="published">published</option>
            </select>
            <button
              type="button"
              onClick={() => void loadAll(statusFilter)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50"
            >
              <RefreshCw className="h-4 w-4" />
              {tCommon("refresh")}
            </button>
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-5">
          {canOrder ? (
            <form
              onSubmit={(e) => void handleCreateOrder(e)}
              className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            >
              <h2 className="text-sm font-semibold text-slate-900">{t("orderTab")}</h2>
              <FormField id="rad-visit" label={t("visitId")}>
                <input
                  id="rad-visit"
                  value={visitId}
                  onChange={(e) => setVisitId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </FormField>
              <div className="grid grid-cols-2 gap-3">
                <FormField id="rad-mod" label={t("modality")}>
                  <select
                    id="rad-mod"
                    value={modCode}
                    onChange={(e) => setModCode(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    {modalities.map((m) => (
                      <option key={m.code} value={m.code}>
                        {m.code}
                      </option>
                    ))}
                  </select>
                </FormField>
                <FormField id="rad-prio" label={t("priority")}>
                  <select
                    id="rad-prio"
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as "routine" | "urgent" | "STAT")}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="routine">routine</option>
                    <option value="urgent">urgent</option>
                    <option value="STAT">STAT</option>
                  </select>
                </FormField>
              </div>
              <FormField id="rad-study" label={t("studyName")}>
                <input
                  id="rad-study"
                  value={studyName}
                  onChange={(e) => setStudyName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </FormField>
              <button
                type="submit"
                className="w-full rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700"
              >
                {t("createOrderBtn")}
              </button>
            </form>
          ) : null}

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">{t("worklistTitle")}</h2>
            {loading ? (
              <p className="text-sm text-slate-500">{tCommon("loading")}</p>
            ) : orders.length === 0 ? (
              <p className="text-sm text-slate-500">{t("noOrders")}</p>
            ) : (
              <ul className="space-y-2">
                {orders.map((ord) => (
                  <li key={ord.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(ord.id)}
                      className={`w-full rounded-lg border p-3 text-left transition ${
                        ord.id === selectedId
                          ? "border-teal-500 bg-teal-50/60"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-sm font-semibold text-slate-900">
                          {ord.order_code} · {ord.modality_code}
                        </span>
                        <StatusBadge label={ord.priority} tone={statusTone(ord.priority)} />
                      </div>
                      <div className="mt-1 flex items-center justify-between text-xs text-slate-600">
                        <span>{ord.study_name}</span>
                        <StatusBadge label={ord.status} tone={statusTone(ord.status)} />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-7">
          {selectedOrder ? (
            <>
              {selectedOrder.report?.urgent_finding ? (
                <div className="flex items-start gap-3 rounded-xl border-2 border-rose-500 bg-rose-50 p-4 text-rose-900">
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
                  <div>
                    <p className="text-sm font-bold">{t("urgentFinding")}</p>
                    <p className="mt-1 text-xs">{selectedOrder.report.urgent_notes ?? "—"}</p>
                  </div>
                </div>
              ) : null}

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-mono text-base font-bold text-slate-900">
                      {selectedOrder.order_code} · {selectedOrder.patient_code}
                    </h3>
                    <p className="text-xs text-slate-500">
                      {selectedOrder.modality_code} — {selectedOrder.study_name} ·{" "}
                      {selectedOrder.accession_id ?? "—"}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleScan(selectedOrder.id)}
                    className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                  >
                    {t("completeScanBtn")}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <form
                  onSubmit={(e) => void handleSchedule(e)}
                  className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <h4 className="text-sm font-semibold text-slate-900">{t("scheduleTitle")}</h4>
                  <FormField id="rad-slot-date" label={t("slotDate")}>
                    <input
                      id="rad-slot-date"
                      type="date"
                      value={slotDate}
                      onChange={(e) => setSlotDate(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </FormField>
                  <FormField id="rad-slot-time" label={t("slotTime")}>
                    <select
                      id="rad-slot-time"
                      value={slotTime}
                      onChange={(e) => setSlotTime(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    >
                      {slots
                        .filter((s) => s.status === "free")
                        .map((s) => (
                          <option key={s.slot_time} value={s.slot_time}>
                            {s.slot_time}
                          </option>
                        ))}
                    </select>
                  </FormField>
                  <button
                    type="submit"
                    className="w-full rounded-lg bg-teal-600 px-3 py-2 text-xs font-semibold text-white hover:bg-teal-700"
                  >
                    {t("bookSlotBtn")}
                  </button>
                </form>

                <form
                  onSubmit={(e) => void handleArrival(e)}
                  className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <h4 className="text-sm font-semibold text-slate-900">{t("arrivalTitle")}</h4>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={identityOk}
                      onChange={(e) => setIdentityOk(e.target.checked)}
                    />
                    {t("identityCheck")}
                  </label>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={contrastReq}
                      onChange={(e) => setContrastReq(e.target.checked)}
                    />
                    {t("contrastReq")}
                  </label>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={allergyOk}
                      onChange={(e) => setAllergyOk(e.target.checked)}
                    />
                    {t("allergyCheck")}
                  </label>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={hasAllergy}
                      onChange={(e) => setHasAllergy(e.target.checked)}
                    />
                    {t("hasContrastAllergy")}
                  </label>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={pregnancyOk}
                      onChange={(e) => setPregnancyOk(e.target.checked)}
                    />
                    {t("pregnancyCheck")}
                  </label>
                  <button
                    type="submit"
                    className="w-full rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    {t("saveArrivalBtn")}
                  </button>
                </form>
              </div>

              <form
                onSubmit={(e) => void handleDraft(e)}
                className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <h4 className="text-sm font-semibold text-slate-900">{t("draftTitle")}</h4>
                <FormField id="rad-draft" label={t("draftText")}>
                  <textarea
                    id="rad-draft"
                    rows={3}
                    value={draftText}
                    onChange={(e) => setDraftText(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    required
                  />
                </FormField>
                <label className="flex items-center gap-2 text-xs font-medium text-rose-700">
                  <input
                    type="checkbox"
                    checked={urgentFinding}
                    onChange={(e) => setUrgentFinding(e.target.checked)}
                  />
                  {t("urgentFinding")}
                </label>
                {urgentFinding ? (
                  <FormField id="rad-urgent-notes" label={t("urgentNotes")}>
                    <input
                      id="rad-urgent-notes"
                      value={urgentNotes}
                      onChange={(e) => setUrgentNotes(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </FormField>
                ) : null}
                <button
                  type="submit"
                  className="rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700"
                >
                  {t("saveDraftBtn")}
                </button>
              </form>

              {selectedOrder.report ? (
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h4 className="mb-2 text-xs font-semibold uppercase text-slate-500">
                    {t("aiAssistTitle")} ({selectedOrder.report.ai_model_version ?? "—"})
                  </h4>
                  <pre className="overflow-auto rounded bg-indigo-50 p-2 text-xs">
                    {JSON.stringify(selectedOrder.report.ai_measurements, null, 2)}
                  </pre>
                  {selectedOrder.report.ai_summary ? (
                    <p className="mt-2 text-xs text-slate-600">{selectedOrder.report.ai_summary}</p>
                  ) : null}
                </div>
              ) : null}

              {canVerify ? (
                <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h4 className="text-sm font-semibold text-slate-900">{t("verifyTitle")}</h4>
                  <FormField id="rad-edited-rep" label={t("editedReportText")}>
                    <textarea
                      id="rad-edited-rep"
                      rows={2}
                      value={editedText}
                      onChange={(e) => setEditedText(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </FormField>
                  <FormField id="rad-reject-reason" label={t("rejectionReason")}>
                    <input
                      id="rad-reject-reason"
                      value={rejectReason}
                      onChange={(e) => setRejectReason(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </FormField>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void handleVerify("approve")}
                      className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      {t("approveBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleVerify("edit_approve")}
                      className="rounded-lg bg-amber-600 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-700"
                    >
                      {t("editApproveBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleVerify("reject")}
                      className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-semibold text-white hover:bg-rose-700"
                    >
                      {t("rejectBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handlePublish(selectedOrder.id)}
                      className="ml-auto rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      {t("publishBtn")}
                    </button>
                  </div>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
