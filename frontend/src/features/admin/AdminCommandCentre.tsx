"use client";

import { FileDown, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { FormField } from "@/components/FormField";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useWebSocket } from "@/lib/ws";

type HospitalSettingRead = components["schemas"]["HospitalSettingRead"];
type FeedbackRead = components["schemas"]["FeedbackRead"];

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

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
    const [ovRes, stRes, fbRes, audRes] = await Promise.all([
      apiClient.GET("/api/v1/admin/overview"),
      apiClient.GET("/api/v1/settings"),
      apiClient.GET("/api/v1/feedback"),
      apiClient.GET("/api/v1/audit-logs", { params: { query: { limit: 15 } } })
    ]);
    if (ovRes.data) setOverview(ovRes.data as unknown as OverviewData);
    setSettingsList(stRes.data ?? []);
    setFeedbackList(fbRes.data ?? []);
    setAuditLogs((audRes.data as unknown as AuditLogEntry[] | undefined) ?? []);
    await loadDash(selectedDash);
  }, [loadDash, selectedDash]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useWebSocket<OverviewData>("/ws/admin", {
    onMessage: (msg) => {
      if (msg && typeof msg.bed_occupancy_pct === "number") {
        setOverview(msg);
      }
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

  return (
    <div className="space-y-6">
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
    </div>
  );
}
