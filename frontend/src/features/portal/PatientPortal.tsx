"use client";

import { FileDown, RefreshCw, Smartphone } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type StaffRead = components["schemas"]["StaffRead"];
type SlotRead = components["schemas"]["SlotRead"];
type VisitRead = components["schemas"]["VisitRead"];
type LabOrderRead = components["schemas"]["LabOrderRead"];
type RadiologyOrderRead = components["schemas"]["RadiologyOrderRead"];
type PrescriptionRead = components["schemas"]["PrescriptionRead"];
type BillRead = components["schemas"]["BillRead"];
type BillDetailResponse = components["schemas"]["BillDetailResponse"];
type QueueTokenRead = components["schemas"]["QueueTokenRead"];

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function PatientPortal() {
  const t = useTranslations("portal");
  const tMod = useTranslations("modules.portal");
  const tCommon = useTranslations("common");
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [doctorId, setDoctorId] = useState("");
  const [slotDate, setSlotDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slots, setSlots] = useState<SlotRead[]>([]);
  const [slotId, setSlotId] = useState("");
  const [symptoms, setSymptoms] = useState("");
  const [triageSummary, setTriageSummary] = useState<string | null>(null);

  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [labReports, setLabReports] = useState<LabOrderRead[]>([]);
  const [radReports, setRadReports] = useState<RadiologyOrderRead[]>([]);
  const [prescriptions, setPrescriptions] = useState<PrescriptionRead[]>([]);
  const [bills, setBills] = useState<BillRead[]>([]);
  const [billDetails, setBillDetails] = useState<Record<string, BillDetailResponse>>({});
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);

  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }
  }, [doctorId]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    const [dRes, vRes, lRes, rRes, rxRes, bRes] = await Promise.all([
      apiClient.GET("/api/v1/doctors"),
      apiClient.GET("/api/v1/visits"),
      apiClient.GET("/api/v1/lab/orders"),
      apiClient.GET("/api/v1/radiology/orders"),
      apiClient.GET("/api/v1/prescriptions"),
      apiClient.GET("/api/v1/bills")
    ]);
    const docList = dRes.data ?? [];
    setDoctors(docList);
    const activeDocId = doctorId || vRes.data?.[0]?.doctor_id || docList[0]?.id || "";
    if (docList.length > 0) {
      setDoctorId((prev) => prev || docList[0].id);
    }
    setVisits(vRes.data ?? []);
    setLabReports(lRes.data ?? []);
    setRadReports(rRes.data ?? []);
    setPrescriptions(rxRes.data ?? []);
    const billList = bRes.data ?? [];
    setBills(billList);
    if (activeDocId) {
      const qRes = await apiClient.GET("/api/v1/queue", {
        params: { query: { doctor: activeDocId } }
      });
      setQueueItems(qRes.data?.items ?? []);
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
    setLoading(false);
  }, [doctorId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!doctorId) return;
    const loadSlots = async () => {
      const { data } = await apiClient.GET("/api/v1/doctors/{doctor_id}/slots", {
        params: { path: { doctor_id: doctorId }, query: { date: slotDate } }
      });
      const free = (data ?? []).filter((s) => s.state === "free");
      setSlots(free);
      setSlotId(free[0]?.id ?? "");
    };
    void loadSlots();
  }, [doctorId, slotDate]);

  useWebSocket<{ items?: QueueTokenRead[] }>("/ws/queue", {
    onMessage: (msg) => {
      if (msg?.items) {
        setQueueItems(msg.items);
      }
    }
  });

  const handleBook = async (e: FormEvent) => {
    e.preventDefault();
    if (!user?.patient_id || !doctorId) return;

    const symArr = symptoms
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    let urgency: "routine" | "urgent" | "critical" = "routine";
    if (symArr.length > 0) {
      const triRes = await apiClient.POST("/api/v1/ai/triage", {
        body: { patient_id: user.patient_id, symptoms: symArr, age: 35 }
      });
      if (triRes.data) {
        urgency = triRes.data.suggested_urgency as typeof urgency;
        setTriageSummary(
          `${triRes.data.suggested_urgency.toUpperCase()} (${triRes.data.suggested_specialty})`
        );
      }
    }

    const { error } = await apiClient.POST("/api/v1/appointments", {
      body: {
        patient_id: user.patient_id,
        doctor_id: doctorId,
        slot_id: slotId || undefined,
        booking_mode: "online",
        urgency,
        queue_type: "fresh",
        symptoms: symArr
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("bookedMsg"), variant: "success" });
    setSymptoms("");
    await loadAll();
  };

  const handlePayOnline = async (visitId: string) => {
    const { data, error } = await apiClient.POST("/api/v1/payments/create-order", {
      body: { visit_id: visitId, payment_mode: "upi", is_advance: false }
    });
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({
      title: t("paymentCreated"),
      description: `${data.gateway_order_id} (INR ${(data.amount_paise / 100).toFixed(2)})`,
      variant: "success"
    });
  };

  const handleDownloadInvoice = async (invoiceId: string) => {
    const tokens = getStoredTokens();
    const res = await fetch(`${API_BASE}/api/v1/invoices/${invoiceId}/pdf`, {
      headers: tokens?.accessToken ? { Authorization: `Bearer ${tokens.accessToken}` } : {}
    });
    if (!res.ok) return;
    const url = URL.createObjectURL(await res.blob());
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const handleSubmitFeedback = async (e: FormEvent) => {
    e.preventDefault();
    if (!comment.trim()) return;
    const { error } = await apiClient.POST("/api/v1/feedback", {
      body: {
        category: "feedback",
        rating: Number(rating),
        department: "OPD",
        comment: comment.trim()
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setComment("");
    pushToast({ title: t("feedbackSent"), variant: "success" });
  };

  const myVisitIds = new Set(visits.map((v) => v.id));
  const myTokens = queueItems.filter((q) => myVisitIds.has(q.visit_id));

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-full bg-teal-50 px-3 py-1 text-xs font-medium text-teal-800">
              <Smartphone className="h-3.5 w-3.5" />
              {t("pwaReady")}
            </span>
            <button
              type="button"
              onClick={() => void loadAll()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50"
            >
              <RefreshCw className="h-4 w-4" />
              {tCommon("refresh")}
            </button>
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={(e) => void handleBook(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-5"
        >
          <h2 className="text-sm font-semibold text-slate-900">{t("bookTitle")}</h2>
          <FormField id="pt-sym" label={t("symptomsLabel")}>
            <textarea
              id="pt-sym"
              rows={2}
              value={symptoms}
              onChange={(e) => setSymptoms(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </FormField>
          {triageSummary ? (
            <p className="rounded bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-900">
              {triageSummary}
            </p>
          ) : null}
          <FormField id="pt-doc" label={t("doctorSelect")}>
            <select
              id="pt-doc"
              value={doctorId}
              onChange={(e) => setDoctorId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              {doctors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.department})
                </option>
              ))}
            </select>
          </FormField>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="date"
              value={slotDate}
              onChange={(e) => setSlotDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
            />
            <select
              value={slotId}
              onChange={(e) => setSlotId(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
            >
              {slots.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.start_time.slice(0, 5)}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            className="w-full rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700"
          >
            {t("bookBtn")}
          </button>
        </form>

        <div className="space-y-4 lg:col-span-7">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-2 text-sm font-semibold text-slate-900">{t("liveQueueTitle")}</h2>
            {myTokens.length === 0 ? (
              <p className="text-xs text-slate-500">{tCommon("noData")}</p>
            ) : (
              <div className="flex flex-wrap gap-3">
                {myTokens.map((tok) => (
                  <div key={tok.id} className="rounded-lg border border-teal-200 bg-teal-50 p-3 text-xs">
                    <span className="font-mono text-base font-bold text-teal-900">
                      {tok.token_display}
                    </span>
                    <p className="text-teal-800">
                      Pos #{tok.position ?? 1} · ~{tok.estimated_wait_minutes} min · {tok.status}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-2 text-sm font-semibold text-slate-900">{t("visitsTitle")}</h2>
            {loading ? (
              <p className="text-xs text-slate-500">{tCommon("loading")}</p>
            ) : visits.length === 0 ? (
              <p className="text-xs text-slate-500">{tCommon("noData")}</p>
            ) : (
              <ul className="space-y-2 text-xs">
                {visits.slice(0, 5).map((v) => (
                  <li
                    key={v.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 p-2.5"
                  >
                    <span>
                      <strong className="font-mono">{v.visit_code}</strong> · {v.visit_type} ·{" "}
                      {v.chief_complaint ?? "—"}
                    </span>
                    <div className="flex items-center gap-2">
                      <StatusBadge label={v.status} tone="info" />
                      {v.status === "hold" ? (
                        <button
                          type="button"
                          onClick={() => void handlePayOnline(v.id)}
                          className="rounded bg-teal-600 px-2.5 py-1 font-semibold text-white"
                        >
                          {t("payNowBtn")}
                        </button>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="mb-2 text-sm font-semibold text-slate-900">{t("reportsTitle")}</h3>
          {labReports.length === 0 && radReports.length === 0 ? (
            <p className="text-xs text-slate-500">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {labReports.map((l) => (
                <li key={l.id} className="rounded border border-slate-200 p-2">
                  <strong className="font-mono">{l.order_code}</strong> (LAB) · {l.status}
                </li>
              ))}
              {radReports.map((r) => (
                <li key={r.id} className="rounded border border-slate-200 p-2">
                  <strong className="font-mono">{r.order_code}</strong> ({r.modality_code}) ·{" "}
                  {r.study_name}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="mb-2 text-sm font-semibold text-slate-900">{t("prescriptionsTitle")}</h3>
          {prescriptions.length === 0 ? (
            <p className="text-xs text-slate-500">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {prescriptions.slice(0, 5).map((rx) => (
                <li key={rx.id} className="rounded border border-slate-200 p-2">
                  <strong className="font-mono">{rx.prescription_code}</strong> v{rx.version} ·{" "}
                  {(rx.items ?? []).map((i) => i.medicine_name).join(", ")}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="mb-2 text-sm font-semibold text-slate-900">{t("billsTitle")}</h3>
          {bills.length === 0 ? (
            <p className="text-xs text-slate-500">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {bills.slice(0, 5).map((b) => (
                <li key={b.id} className="space-y-1 rounded border border-slate-200 p-2">
                  <div className="flex items-center justify-between">
                    <strong className="font-mono">{b.bill_code}</strong>
                    <span>INR {b.net_total}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(billDetails[b.id]?.invoices ?? []).map((inv) => (
                      <button
                        key={inv.id}
                        type="button"
                        onClick={() => void handleDownloadInvoice(inv.id)}
                        className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-0.5 text-[11px]"
                      >
                        <FileDown className="h-3 w-3" />
                        {inv.invoice_number}
                      </button>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <form
        onSubmit={(e) => void handleSubmitFeedback(e)}
        className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <h3 className="text-sm font-semibold text-slate-900">{t("feedbackTitle")}</h3>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <FormField id="pt-rate" label={t("rating")}>
            <select
              id="pt-rate"
              value={rating}
              onChange={(e) => setRating(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={n}>
                  {n} / 5
                </option>
              ))}
            </select>
          </FormField>
          <div className="md:col-span-3">
            <FormField id="pt-comm" label={t("comment")}>
              <input
                id="pt-comm"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                required
              />
            </FormField>
          </div>
        </div>
        <button
          type="submit"
          className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
        >
          {t("submitFeedbackBtn")}
        </button>
      </form>
    </div>
  );
}
