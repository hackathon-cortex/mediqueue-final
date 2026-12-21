"use client";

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
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";
import { PrescriptionBuilder } from "@/features/pharmacy/PrescriptionBuilder";
import { ReviewQueuePanel } from "@/features/clinical/ReviewQueuePanel";

type QueueTokenRead = components["schemas"]["QueueTokenRead"];
type VisitSummaryResponse = components["schemas"]["VisitSummaryResponse"];
type StaffRead = components["schemas"]["StaffRead"];

export function DoctorConsole() {
  const t = useTranslations("clinical");
  const tDoc = useTranslations("doctor");
  const tMod = useTranslations("modules.doctor");
  const tRec = useTranslations("reception");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [doctorId, setDoctorId] = useState("");
  const [dutyStatus, setDutyStatus] = useState("on_duty");
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [summary, setSummary] = useState<VisitSummaryResponse | null>(null);

  // Consultation form
  const [diagnosis, setDiagnosis] = useState("");
  const [clinicalNotes, setClinicalNotes] = useState("");
  const [rxNotes, setRxNotes] = useState("");
  const [labTests, setLabTests] = useState("");
  const [radStudies, setRadStudies] = useState("");
  const [admitRequested, setAdmitRequested] = useState(false);
  const [disposition, setDisposition] = useState<"completed" | "admit" | "follow_up" | "discharge">("completed");
  const [followUpDate, setFollowUpDate] = useState("");

  // Return & referral controls
  const [returnTargetDoctorId, setReturnTargetDoctorId] = useState("");
  const [returnReason, setReturnReason] = useState("");
  const [referDoctorId, setReferDoctorId] = useState("");
  const [referUrgency, setReferUrgency] = useState<"routine" | "urgent" | "critical">("routine");
  const [referReason, setReferReason] = useState("");

  useEffect(() => {
    const init = async () => {
      const { data } = await apiClient.GET("/api/v1/staff", {
        params: { query: { role: "doctor" } }
      });
      if (data && data.length > 0) {
        setDoctors(data);
        const preferred = user?.staff_id && data.some((d) => d.id === user.staff_id)
          ? user.staff_id
          : data[0].id;
        setDoctorId(preferred);
      }
    };
    void init();
  }, [user?.staff_id]);

  const loadQueueAndStatus = useCallback(async (docId: string) => {
    if (!docId) return;
    const [qRes, sRes] = await Promise.all([
      apiClient.GET("/api/v1/queue", { params: { query: { doctor: docId } } }),
      apiClient.GET("/api/v1/doctors/{doctor_id}/schedule", {
        params: { path: { doctor_id: docId } }
      })
    ]);
    const items = qRes.data?.items ?? [];
    setQueueItems(items);
    if (sRes.data) {
      setDutyStatus(sRes.data.profile.duty_status);
    }
    if (!selectedVisitId && items.length > 0) {
      setSelectedVisitId(items[0].visit_id);
    }
  }, [selectedVisitId]);

  const loadSummary = useCallback(async (visitId: string) => {
    if (!visitId) return;
    const { data } = await apiClient.GET("/api/v1/visits/{visit_id}/summary", {
      params: { path: { visit_id: visitId } }
    });
    setSummary(data ?? null);
  }, []);

  useEffect(() => {
    if (doctorId) void loadQueueAndStatus(doctorId);
  }, [doctorId, loadQueueAndStatus]);

  useEffect(() => {
    if (selectedVisitId) void loadSummary(selectedVisitId);
  }, [selectedVisitId, loadSummary]);

  const { status: wsStatus } = useWebSocket("/ws/queue", {
    enabled: Boolean(doctorId),
    onMessage: () => {
      if (doctorId) void loadQueueAndStatus(doctorId);
    },
    onReconnect: () => {
      if (doctorId) void loadQueueAndStatus(doctorId);
    }
  });

  const handleCallNext = async () => {
    if (!doctorId) return;
    const { data, error } = await apiClient.POST("/api/v1/doctors/{doctor_id}/next-patient", {
      params: { path: { doctor_id: doctorId } }
    });
    if (error || !data) {
      pushToast({ title: tRec("noQueue"), variant: "info" });
      return;
    }
    setSelectedVisitId(data.visit_id);
    pushToast({ title: tRec("calledNextToast"), description: data.token_display, variant: "success" });
    void loadQueueAndStatus(doctorId);
    void loadSummary(data.visit_id);
  };

  const handleToggleDuty = async (nextStatus: "on_duty" | "off_duty" | "on_call") => {
    if (!doctorId) return;
    const { error } = await apiClient.PUT("/api/v1/doctors/{doctor_id}/duty-status", {
      params: { path: { doctor_id: doctorId } },
      body: { duty_status: nextStatus }
    });
    if (!error) {
      setDutyStatus(nextStatus);
    }
  };

  const handleConsultSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId) return;
    const splitList = (raw: string) =>
      raw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);

    const { error } = await apiClient.POST("/api/v1/consultations", {
      body: {
        visit_id: selectedVisitId,
        diagnosis: diagnosis.trim(),
        clinical_notes: clinicalNotes.trim() || null,
        orders: {
          prescription_notes: splitList(rxNotes),
          lab_tests: splitList(labTests),
          radiology_studies: splitList(radStudies),
          admission_requested: admitRequested
        },
        follow_up_date: followUpDate || null,
        disposition
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("consultSaved"), variant: "success" });
    setDiagnosis("");
    setClinicalNotes("");
    setRxNotes("");
    setLabTests("");
    setRadStudies("");
    void loadSummary(selectedVisitId);
    void loadQueueAndStatus(doctorId);
  };

  const selectedToken =
    queueItems.find((item) => item.visit_id === selectedVisitId) ?? null;

  const alternateDoctors = doctors.filter((d) => d.id !== doctorId);

  useEffect(() => {
    if (alternateDoctors.length > 0 && !referDoctorId) {
      setReferDoctorId(alternateDoctors[0].id);
    } else if (doctors.length > 0 && !referDoctorId) {
      setReferDoctorId(doctors[0].id);
    }
  }, [alternateDoctors, doctors, referDoctorId]);

  const handleReturnSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedToken || !returnReason.trim()) return;
    const targetDoc = doctors.find((d) => d.id === returnTargetDoctorId);
    const { error } = await apiClient.POST("/api/v1/queue/{token_id}/return", {
      params: { path: { token_id: selectedToken.id } },
      body: {
        reason: returnReason.trim(),
        target_doctor_id: returnTargetDoctorId || null,
        target_department: targetDoc?.department ?? null
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: tDoc("returnSubmitted"), variant: "success" });
    setReturnReason("");
    setReturnTargetDoctorId("");
    setSelectedVisitId("");
    setSummary(null);
    await loadQueueAndStatus(doctorId);
  };

  const handleReferSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId || !referDoctorId || !referReason.trim()) return;
    const targetDoc = doctors.find((d) => d.id === referDoctorId);
    const { error } = await apiClient.POST("/api/v1/visits/{visit_id}/refer", {
      params: { path: { visit_id: selectedVisitId } },
      body: {
        to_doctor_id: referDoctorId,
        to_department: targetDoc?.department ?? null,
        urgency: referUrgency,
        reason: referReason.trim()
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: tDoc("referSubmitted"), variant: "success" });
    setReferReason("");
    setReferUrgency("routine");
    await loadQueueAndStatus(doctorId);
    await loadSummary(selectedVisitId);
  };

  const cols: ColumnDef<QueueTokenRead>[] = [
    {
      key: "token",
      header: tRec("tokenNumber"),
      render: (r) => (
        <button
          type="button"
          onClick={() => setSelectedVisitId(r.visit_id)}
          className="font-mono font-bold text-primary hover:underline"
        >
          {r.token_display}
        </button>
      )
    },
    {
      key: "urgency",
      header: tRec("urgencyLabel"),
      render: (r) => (
        <StatusBadge
          label={tStatus(r.urgency)}
          tone={(r.urgency === "critical" ? "danger" : r.urgency === "urgent" ? "warning" : "info") as StatusTone}
        />
      )
    },
    {
      key: "status",
      header: tCommon("actions"),
      render: (r) => <StatusBadge label={tStatus(r.status)} tone="success" />
    }
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {doctors.length > 1 && (
              <select
                value={doctorId}
                onChange={(e) => setDoctorId(e.target.value)}
                className="min-h-[40px] rounded-lg border border-input bg-card px-3 text-xs"
              >
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
            )}
            {(["on_duty", "on_call", "off_duty"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => void handleToggleDuty(st)}
                className={`min-h-[40px] rounded-lg border px-3 text-xs font-semibold ${
                  dutyStatus === st
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-card"
                }`}
              >
                {tStatus(st)}
              </button>
            ))}
          </div>
        }
      />

      <WsStatusBanner status={wsStatus} />

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{t("liveQueue")}</h2>
            <button
              type="button"
              onClick={() => void handleCallNext()}
              className="min-h-[40px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground"
            >
              {t("callNextBtn")}
            </button>
          </div>
          <DataTable rows={queueItems} columns={cols} rowKey={(r) => r.id} />

          {summary && (
            <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h3 className="text-sm font-semibold">{t("visitSummary")}</h3>
              <p className="mt-1 text-sm font-bold text-primary">
                {String(summary.patient.full_name ?? "")} ({String(summary.patient.patient_code ?? "")})
              </p>
              {(summary.vitals ?? []).length > 0 && (
                <div className="mt-3 rounded-lg bg-muted/40 p-3 text-xs">
                  {(() => {
                    const latest = summary.vitals![0];
                    return (
                      <div className="flex items-center justify-between">
                        <span>
                          BP {latest.bp_systolic}/{latest.bp_diastolic} · HR {latest.pulse_bpm} · SpO2 {latest.spo2_pct}% · {latest.temperature_c}°C
                        </span>
                        {latest.is_critical && (
                          <StatusBadge label={tStatus("critical")} tone="danger" />
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}
            </div>
          )}
        </section>

        <form
          onSubmit={handleConsultSubmit}
          className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm"
        >
          <h2 className="text-base font-semibold">{tMod("title")}</h2>
          <FormField id="consDiag" label={t("diagnosis")} required>
            <input
              id="consDiag"
              required
              value={diagnosis}
              onChange={(e) => setDiagnosis(e.target.value)}
              className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <FormField id="consNotes" label={t("clinicalNotes")}>
            <textarea
              id="consNotes"
              rows={3}
              value={clinicalNotes}
              onChange={(e) => setClinicalNotes(e.target.value)}
              className="w-full rounded-lg border border-input bg-background p-3 text-sm"
            />
          </FormField>
          <FormField id="consRx" label={t("rxOrders")}>
            <input
              id="consRx"
              value={rxNotes}
              onChange={(e) => setRxNotes(e.target.value)}
              className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <FormField id="consLab" label={t("labOrders")}>
            <input
              id="consLab"
              value={labTests}
              onChange={(e) => setLabTests(e.target.value)}
              className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <FormField id="consRad" label={t("radOrders")}>
            <input
              id="consRad"
              value={radStudies}
              onChange={(e) => setRadStudies(e.target.value)}
              className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <div className="grid gap-3 sm:grid-cols-2">
            <FormField id="consDisp" label={t("disposition")}>
              <select
                id="consDisp"
                value={disposition}
                onChange={(e) => setDisposition(e.target.value as typeof disposition)}
                className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              >
                <option value="completed">completed</option>
                <option value="follow_up">follow_up</option>
                <option value="admit">admit</option>
                <option value="discharge">discharge</option>
              </select>
            </FormField>
            <FormField id="consFollow" label={t("followUpDate")}>
              <input
                id="consFollow"
                type="date"
                value={followUpDate}
                onChange={(e) => setFollowUpDate(e.target.value)}
                className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
          </div>
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={admitRequested}
              onChange={(e) => setAdmitRequested(e.target.checked)}
            />
            <span>{t("admitRequest")}</span>
          </label>
          <button
            type="submit"
            disabled={!selectedVisitId}
            className="min-h-[44px] w-full rounded-lg bg-primary text-sm font-semibold text-primary-foreground disabled:opacity-50"
          >
            {t("saveConsult")}
          </button>
        </form>
      </div>
      {selectedVisitId && (
        <div className="grid gap-6 lg:grid-cols-2">
          <form
            onSubmit={(e) => void handleReturnSubmit(e)}
            className="space-y-3 rounded-xl border border-amber-200 bg-card p-5 shadow-sm"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">{tDoc("returnTitle")}</h3>
              {selectedToken ? (
                <StatusBadge label={selectedToken.token_display} tone="warning" />
              ) : null}
            </div>
            <FormField id="ret-doc" label={tDoc("returnTargetDoctorLabel")}>
              <select
                id="ret-doc"
                value={returnTargetDoctorId}
                onChange={(e) => setReturnTargetDoctorId(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              >
                <option value="">{tDoc("returnAutoAssign")}</option>
                {alternateDoctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} ({d.department})
                  </option>
                ))}
              </select>
            </FormField>
            <FormField id="ret-reason" label={tDoc("returnReasonLabel")} required>
              <textarea
                id="ret-reason"
                rows={2}
                required
                value={returnReason}
                onChange={(e) => setReturnReason(e.target.value)}
                className="w-full rounded-lg border border-input bg-background p-2.5 text-xs"
              />
            </FormField>
            <button
              type="submit"
              disabled={!selectedToken || !returnReason.trim()}
              className="min-h-[40px] w-full rounded-lg bg-amber-600 px-4 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
            >
              {tDoc("returnBtn")}
            </button>
          </form>

          <form
            onSubmit={(e) => void handleReferSubmit(e)}
            className="space-y-3 rounded-xl border border-border bg-card p-5 shadow-sm"
          >
            <h3 className="text-sm font-semibold">{tDoc("referTitle")}</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField id="ref-doc" label={tDoc("referToDoctorLabel")} required>
                <select
                  id="ref-doc"
                  value={referDoctorId}
                  onChange={(e) => setReferDoctorId(e.target.value)}
                  className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                >
                  {(alternateDoctors.length > 0 ? alternateDoctors : doctors).map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name} ({d.department})
                    </option>
                  ))}
                </select>
              </FormField>
              <FormField id="ref-urg" label={tDoc("referUrgencyLabel")}>
                <select
                  id="ref-urg"
                  value={referUrgency}
                  onChange={(e) =>
                    setReferUrgency(e.target.value as "routine" | "urgent" | "critical")
                  }
                  className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
                >
                  <option value="routine">{tStatus("routine")}</option>
                  <option value="urgent">{tStatus("urgent")}</option>
                  <option value="critical">{tStatus("critical")}</option>
                </select>
              </FormField>
            </div>
            <FormField id="ref-reason" label={tDoc("referReasonLabel")} required>
              <textarea
                id="ref-reason"
                rows={2}
                required
                value={referReason}
                onChange={(e) => setReferReason(e.target.value)}
                className="w-full rounded-lg border border-input bg-background p-2.5 text-xs"
              />
            </FormField>
            <button
              type="submit"
              disabled={!referDoctorId || !referReason.trim()}
              className="min-h-[40px] w-full rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {tDoc("referBtn")}
            </button>
          </form>
        </div>
      )}
      {selectedVisitId && <PrescriptionBuilder visitId={selectedVisitId} />}
      <ReviewQueuePanel doctorId={doctorId} />
    </div>
  );
}
