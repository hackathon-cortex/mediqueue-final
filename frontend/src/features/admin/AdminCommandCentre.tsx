"use client";

import { FileDown, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { FormField } from "@/components/FormField";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useWebSocket } from "@/lib/ws";

type HospitalSettingRead = components["schemas"]["HospitalSettingRead"];
type FeedbackRead = components["schemas"]["FeedbackRead"];
type OperationalLimitsRead = components["schemas"]["OperationalLimitsRead"];
type IcuThresholdRead = components["schemas"]["IcuThresholdRead"];

const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/api\/v1\/?$/, "");

const DASHBOARDS = [
  "patient_flow",
  "doctors",
  "beds",
  "icu",
  "lab_radiology",
  "pharmacy",
  "finance",
  "staff",
  "patient_experience",
  "predictive"
] as const;

interface OverviewData {
  waiting_queue_count: number;
  longest_wait_minutes: number;
  bed_occupancy_pct: number;
  icu_active_alarms: number;
  delayed_reports: number;
  low_stock_count: number;
  doctors_on_duty: number;
}

interface AnalyticsPayload {
  dashboard: string;
  kpis: Record<string, unknown>;
  series: Array<{ label: string; value: number }>;
}

interface AuditLogEntry {
  id: string;
  user_role: string;
  action: string;
  entity_type: string;
  created_at: string;
}

export function AdminCommandCentre() {
  const t = useTranslations("adminCmd");
  const tAdmin = useTranslations("admin");
  const tIcu = useTranslations("icu");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [selectedDash, setSelectedDash] = useState<string>("patient_flow");
  const [analytics, setAnalytics] = useState<AnalyticsPayload | null>(null);
  const [settingsList, setSettingsList] = useState<HospitalSettingRead[]>([]);
  const [feedbackList, setFeedbackList] = useState<FeedbackRead[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);

  const [settingKey, setSettingKey] = useState("triage_spo2_critical");
  const [settingJson, setSettingJson] = useState('{"spo2_min": 90}');

  // Operational Limits & Ratios state
  const [regValidityMonths, setRegValidityMonths] = useState(12);
  const [slotHoldMinutes, setSlotHoldMinutes] = useState(10);
  const [queueAgingStepMinutes, setQueueAgingStepMinutes] = useState(20);
  const [queueMaxBoost, setQueueMaxBoost] = useState(2);
  const [avgConsultMinutes, setAvgConsultMinutes] = useState(12);
  const [icuEscalationSeconds, setIcuEscalationSeconds] = useState(120);
  const [icuRepeatSeconds, setIcuRepeatSeconds] = useState(120);
  const [icuStaleSeconds, setIcuStaleSeconds] = useState(180);
  const [icuFallbackCount, setIcuFallbackCount] = useState(2);

  // ICU Thresholds & Escalation Timing state
  const [hrMin, setHrMin] = useState(50);
  const [hrMax, setHrMax] = useState(120);
  const [spo2Min, setSpo2Min] = useState(90);
  const [bpSysMin, setBpSysMin] = useState(90);
  const [bpSysMax, setBpSysMax] = useState(180);
  const [rrMin, setRrMin] = useState(10);
  const [rrMax, setRrMax] = useState(28);
  const [tempMax, setTempMax] = useState("39.0");
  const [thEscalationSeconds, setThEscalationSeconds] = useState(120);
  const [thRepeatSeconds, setThRepeatSeconds] = useState(120);
  const [thStaleSeconds, setThStaleSeconds] = useState(180);
  const [thFallbackCount, setThFallbackCount] = useState(2);

  const loadDash = useCallback(async (dash: string) => {
    const { data, error } = await apiClient.GET("/api/v1/analytics/{dashboard}", {
      params: { path: { dashboard: dash } }
    });
    if (error || !data) {
      setAnalytics(null);
      return;
    }
    setAnalytics(data as unknown as AnalyticsPayload);
  }, []);

  const loadAll = useCallback(async () => {
    const [ovRes, stRes, fbRes, audRes, opRes, icuThRes] = await Promise.all([
      apiClient.GET("/api/v1/admin/overview"),
      apiClient.GET("/api/v1/settings"),
      apiClient.GET("/api/v1/feedback"),
      apiClient.GET("/api/v1/audit-logs", { params: { query: { limit: 15 } } }),
      apiClient.GET("/api/v1/settings/operational"),
      apiClient.GET("/api/v1/icu/thresholds")
    ]);
    if (ovRes.data) setOverview(ovRes.data as unknown as OverviewData);
    setSettingsList(stRes.data ?? []);
    setFeedbackList(fbRes.data ?? []);
    setAuditLogs((audRes.data as unknown as AuditLogEntry[] | undefined) ?? []);
    if (opRes.data) {
      const op = opRes.data as OperationalLimitsRead;
      setRegValidityMonths(op.registration_validity_months);
      setSlotHoldMinutes(op.slot_hold_minutes);
      setQueueAgingStepMinutes(op.queue_aging_config.aging_step_minutes);
      setQueueMaxBoost(op.queue_aging_config.max_boost);
      setAvgConsultMinutes(op.queue_aging_config.avg_consult_minutes);
      setIcuEscalationSeconds(op.icu_timing_config.escalation_seconds);
      setIcuRepeatSeconds(op.icu_timing_config.escalation_repeat_seconds);
      setIcuStaleSeconds(op.icu_timing_config.monitor_stale_seconds);
      setIcuFallbackCount(op.icu_timing_config.fallback_after_escalations);
    }
    if (icuThRes.data) {
      const th = icuThRes.data as IcuThresholdRead;
      setHrMin(th.hr_min);
      setHrMax(th.hr_max);
      setSpo2Min(th.spo2_min);
      setBpSysMin(th.bp_sys_min);
      setBpSysMax(th.bp_sys_max);
      setRrMin(th.rr_min);
      setRrMax(th.rr_max);
      setTempMax(String(th.temp_max));
      setThEscalationSeconds(th.escalation_seconds);
      setThRepeatSeconds(th.escalation_repeat_seconds);
      setThStaleSeconds(th.monitor_stale_seconds);
      setThFallbackCount(th.fallback_after_escalations);
    }
    await loadDash(selectedDash);
  }, [loadDash, selectedDash]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const { status: wsStatus } = useWebSocket<OverviewData>("/ws/admin", {
    onMessage: (msg) => {
      if (msg && typeof msg.bed_occupancy_pct === "number") {
        setOverview(msg);
      }
    },
    onReconnect: () => {
      void loadAll();
    }
  });

  const handleExport = async (fmt: "pdf" | "excel") => {
    const tokens = getStoredTokens();
    const res = await fetch(
      `${API_BASE}/api/v1/analytics/${selectedDash}/export?format=${fmt}`,
      {
        headers: tokens?.accessToken ? { Authorization: `Bearer ${tokens.accessToken}` } : {}
      }
    );
    if (!res.ok) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    const url = URL.createObjectURL(await res.blob());
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const handleSaveSetting = async (e: FormEvent) => {
    e.preventDefault();
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(settingJson) as Record<string, unknown>;
    } catch {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    const { error } = await apiClient.PUT("/api/v1/settings", {
      body: {
        key: settingKey.trim(),
        category: "clinical",
        value_json: parsed,
        threshold_status: "REQUIRES CLINICAL SIGN-OFF"
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleResolveFeedback = async (id: string) => {
    const { error } = await apiClient.PUT("/api/v1/feedback/{feedback_id}/resolve", {
      params: { path: { feedback_id: id } },
      body: { status: "resolved", resolution_notes: "Addressed by administration" }
    });
    if (!error) {
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    }
  };

  const handleSaveOperational = async (e: FormEvent) => {
    e.preventDefault();
    const { error } = await apiClient.PUT("/api/v1/settings/operational", {
      body: {
        registration_validity_months: Number(regValidityMonths),
        slot_hold_minutes: Number(slotHoldMinutes),
        queue_aging_config: {
          aging_step_minutes: Number(queueAgingStepMinutes),
          max_boost: Number(queueMaxBoost),
          avg_consult_minutes: Number(avgConsultMinutes)
        },
        icu_timing_config: {
          escalation_seconds: Number(icuEscalationSeconds),
          escalation_repeat_seconds: Number(icuRepeatSeconds),
          monitor_stale_seconds: Number(icuStaleSeconds),
          fallback_after_escalations: Number(icuFallbackCount)
        },
        clinical_signed_off: false,
        threshold_status: "REQUIRES CLINICAL SIGN-OFF"
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: tAdmin("operationalSaved"), variant: "success" });
    await loadAll();
  };

  const handleSaveIcuThresholds = async (e: FormEvent) => {
    e.preventDefault();
    const { error } = await apiClient.PUT("/api/v1/icu/thresholds", {
      body: {
        hr_min: Number(hrMin),
        hr_max: Number(hrMax),
        spo2_min: Number(spo2Min),
        bp_sys_min: Number(bpSysMin),
        bp_sys_max: Number(bpSysMax),
        rr_min: Number(rrMin),
        rr_max: Number(rrMax),
        temp_max: tempMax,
        escalation_seconds: Number(thEscalationSeconds),
        escalation_repeat_seconds: Number(thRepeatSeconds),
        monitor_stale_seconds: Number(thStaleSeconds),
        fallback_after_escalations: Number(thFallbackCount)
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  return (
    <div className="space-y-6">
      <WsStatusBanner status={wsStatus} />
      <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold">{t("liveOverview")}</h2>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {tCommon("refresh")}
          </button>
        </div>

        {overview ? (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-7">
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("queueWaiting")}</p>
              <p className="text-xl font-bold">{overview.waiting_queue_count}</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("longestWait")}</p>
              <p className="text-xl font-bold">{overview.longest_wait_minutes}</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("bedOcc")}</p>
              <p className="text-xl font-bold">{overview.bed_occupancy_pct}%</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("icuAlarms")}</p>
              <p className="text-xl font-bold text-rose-600">{overview.icu_active_alarms}</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("delayedReports")}</p>
              <p className="text-xl font-bold">{overview.delayed_reports}</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("lowStock")}</p>
              <p className="text-xl font-bold text-amber-600">{overview.low_stock_count}</p>
            </div>
            <div className="rounded-lg border border-border p-3">
              <p className="text-[11px] text-muted-foreground">{t("doctorsOnDuty")}</p>
              <p className="text-xl font-bold text-emerald-600">{overview.doctors_on_duty}</p>
            </div>
          </div>
        ) : null}
      </div>

      <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">{t("dashboardsTitle")}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedDash}
              onChange={(e) => {
                setSelectedDash(e.target.value);
                void loadDash(e.target.value);
              }}
              className="rounded-lg border border-input bg-background px-3 py-1.5 text-xs"
            >
              {DASHBOARDS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => void handleExport("pdf")}
              className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-xs"
            >
              <FileDown className="h-3.5 w-3.5" />
              {t("exportPdf")}
            </button>
            <button
              type="button"
              onClick={() => void handleExport("excel")}
              className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-xs"
            >
              <FileDown className="h-3.5 w-3.5" />
              {t("exportExcel")}
            </button>
          </div>
        </div>

        {analytics ? (
          <div className="space-y-4">
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.series}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#0d9488" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <pre className="overflow-auto rounded bg-muted/40 p-2 text-xs">
              {JSON.stringify(analytics.kpis, null, 2)}
            </pre>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">{tCommon("accessDeniedTitle")}</p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSaveSetting(e)}
          className="space-y-3 rounded-xl border border-border bg-card p-5 shadow-sm"
        >
          <h3 className="text-sm font-semibold">{t("settingsTitle")}</h3>
          <FormField id="adm-set-k" label={t("settingKey")}>
            <input
              id="adm-set-k"
              value={settingKey}
              onChange={(e) => setSettingKey(e.target.value)}
              className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
            />
          </FormField>
          <FormField id="adm-set-v" label={t("settingValue")}>
            <input
              id="adm-set-v"
              value={settingJson}
              onChange={(e) => setSettingJson(e.target.value)}
              className="w-full rounded-lg border border-input bg-background px-3 py-2 font-mono text-xs"
            />
          </FormField>
          <button
            type="submit"
            className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground"
          >
            {t("saveSettingBtn")}
          </button>
          <ul className="space-y-1 text-xs text-muted-foreground">
            {settingsList.map((s) => (
              <li key={s.id}>
                <span className="font-mono font-semibold">{s.key}</span> ={" "}
                {JSON.stringify(s.value_json)} ({s.threshold_status})
              </li>
            ))}
          </ul>
        </form>

        <div className="space-y-3 rounded-xl border border-border bg-card p-5 shadow-sm">
          <h3 className="text-sm font-semibold">{t("feedbackTitle")}</h3>
          {feedbackList.length === 0 ? (
            <p className="text-xs text-muted-foreground">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {feedbackList.slice(0, 6).map((f) => (
                <li
                  key={f.id}
                  className="flex items-center justify-between gap-2 rounded border border-border p-2.5"
                >
                  <div>
                    <span className="font-semibold">
                      [{f.category}] {f.rating}/5 · {f.department}
                    </span>
                    <p className="text-muted-foreground">{f.comment}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge
                      label={f.status}
                      tone={f.status === "resolved" ? "success" : "warning"}
                    />
                    {f.status !== "resolved" ? (
                      <button
                        type="button"
                        onClick={() => void handleResolveFeedback(f.id)}
                        className="rounded bg-emerald-600 px-2.5 py-1 text-white"
                      >
                        {t("resolveBtn")}
                      </button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}

          <h3 className="pt-2 text-sm font-semibold">{t("auditTitle")}</h3>
          <ul className="max-h-40 space-y-1 overflow-auto text-[11px] text-muted-foreground">
            {auditLogs.map((a) => (
              <li key={a.id} className="font-mono">
                {a.action} · {a.entity_type} ({a.user_role})
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSaveOperational(e)}
          className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{tAdmin("operationalLimitsTitle")}</h3>
            <StatusBadge label={tAdmin("clinicalSignOffRequired")} tone="warning" />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField id="op-reg-val" label={tAdmin("regValidityMonths")}>
              <input
                id="op-reg-val"
                type="number"
                min={1}
                value={regValidityMonths}
                onChange={(e) => setRegValidityMonths(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-slot-hold" label={tAdmin("slotHoldMinutes")}>
              <input
                id="op-slot-hold"
                type="number"
                min={1}
                value={slotHoldMinutes}
                onChange={(e) => setSlotHoldMinutes(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-aging-step" label={tAdmin("queueAgingStepMinutes")}>
              <input
                id="op-aging-step"
                type="number"
                min={1}
                value={queueAgingStepMinutes}
                onChange={(e) => setQueueAgingStepMinutes(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-max-boost" label={tAdmin("queueMaxBoost")}>
              <input
                id="op-max-boost"
                type="number"
                min={0}
                value={queueMaxBoost}
                onChange={(e) => setQueueMaxBoost(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-avg-consult" label={tAdmin("avgConsultMinutes")}>
              <input
                id="op-avg-consult"
                type="number"
                min={1}
                value={avgConsultMinutes}
                onChange={(e) => setAvgConsultMinutes(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-icu-esc" label={tAdmin("icuEscalationSeconds")}>
              <input
                id="op-icu-esc"
                type="number"
                min={10}
                value={icuEscalationSeconds}
                onChange={(e) => setIcuEscalationSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-icu-rep" label={tAdmin("icuRepeatSeconds")}>
              <input
                id="op-icu-rep"
                type="number"
                min={10}
                value={icuRepeatSeconds}
                onChange={(e) => setIcuRepeatSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-icu-stale" label={tAdmin("icuStaleSeconds")}>
              <input
                id="op-icu-stale"
                type="number"
                min={10}
                value={icuStaleSeconds}
                onChange={(e) => setIcuStaleSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="op-icu-fallback" label={tAdmin("icuFallbackCount")}>
              <input
                id="op-icu-fallback"
                type="number"
                min={1}
                value={icuFallbackCount}
                onChange={(e) => setIcuFallbackCount(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
          </div>
          <button
            type="submit"
            className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground"
          >
            {tAdmin("saveOperationalBtn")}
          </button>
        </form>

        <form
          onSubmit={(e) => void handleSaveIcuThresholds(e)}
          className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{tAdmin("icuThresholdsTitle")}</h3>
            <StatusBadge label={tAdmin("clinicalSignOffRequired")} tone="warning" />
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <FormField id="th-hr-min" label={`${tIcu("hrLabel")} (≥)`}>
              <input
                id="th-hr-min"
                type="number"
                value={hrMin}
                onChange={(e) => setHrMin(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-hr-max" label={`${tIcu("hrLabel")} (≤)`}>
              <input
                id="th-hr-max"
                type="number"
                value={hrMax}
                onChange={(e) => setHrMax(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-spo2-min" label={`${tIcu("spo2Label")} (≥)`}>
              <input
                id="th-spo2-min"
                type="number"
                value={spo2Min}
                onChange={(e) => setSpo2Min(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-bp-min" label={`${tIcu("bpSysLabel")} (≥)`}>
              <input
                id="th-bp-min"
                type="number"
                value={bpSysMin}
                onChange={(e) => setBpSysMin(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-bp-max" label={`${tIcu("bpSysLabel")} (≤)`}>
              <input
                id="th-bp-max"
                type="number"
                value={bpSysMax}
                onChange={(e) => setBpSysMax(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-rr-min" label={`${tIcu("rrLabel")} (≥)`}>
              <input
                id="th-rr-min"
                type="number"
                value={rrMin}
                onChange={(e) => setRrMin(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-rr-max" label={`${tIcu("rrLabel")} (≤)`}>
              <input
                id="th-rr-max"
                type="number"
                value={rrMax}
                onChange={(e) => setRrMax(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-temp-max" label={`${tIcu("tempLabel")} (≤)`}>
              <input
                id="th-temp-max"
                value={tempMax}
                onChange={(e) => setTempMax(e.target.value)}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-esc" label={tAdmin("icuEscalationSeconds")}>
              <input
                id="th-esc"
                type="number"
                value={thEscalationSeconds}
                onChange={(e) => setThEscalationSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-rep" label={tAdmin("icuRepeatSeconds")}>
              <input
                id="th-rep"
                type="number"
                value={thRepeatSeconds}
                onChange={(e) => setThRepeatSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-stale" label={tAdmin("icuStaleSeconds")}>
              <input
                id="th-stale"
                type="number"
                value={thStaleSeconds}
                onChange={(e) => setThStaleSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
            <FormField id="th-fb" label={tAdmin("icuFallbackCount")}>
              <input
                id="th-fb"
                type="number"
                value={thFallbackCount}
                onChange={(e) => setThFallbackCount(Number(e.target.value))}
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
              />
            </FormField>
          </div>
          <button
            type="submit"
            className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground"
          >
            {tCommon("save")}
          </button>
        </form>
      </div>
    </div>
  );
}
