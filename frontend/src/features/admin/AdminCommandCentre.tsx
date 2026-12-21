"use client";

import { Check, FileDown, Mail, MessageSquare, RefreshCw, Shield } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Select } from "@/components/Select";
import { StatusBadge } from "@/components/StatusBadge";
import { DataTable, type ColumnDef } from "@/components/Table";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, downloadApiBlob, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type HospitalSettingRead = components["schemas"]["HospitalSettingRead"];
type FeedbackRead = components["schemas"]["FeedbackRead"];
type OperationalLimitsRead = components["schemas"]["OperationalLimitsRead"];
type IcuThresholdRead = components["schemas"]["IcuThresholdRead"];
type RoleRead = components["schemas"]["RoleRead"];
type NotificationTemplateRead = components["schemas"]["NotificationTemplateRead"];
type ScheduledReportRead = components["schemas"]["ScheduledReportRead"];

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

const CHANNELS = ["in_app", "email", "whatsapp", "sms", "call"] as const;
const LANGUAGES = ["en", "hi", "gu"] as const;
const FREQUENCIES = ["daily", "weekly", "monthly"] as const;
const EXPORT_FORMATS = ["pdf", "excel"] as const;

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
  const tStatus = useTranslations("status");
  const { pushToast } = useToast();
  const { hasPermission } = useAuth();

  const canOverview = hasPermission("admin:overview");
  const canSettings = hasPermission("admin:settings");
  const canAudit = hasPermission("audit:read");
  const canReadRoles = hasPermission("roles:read");
  const canWriteRoles = hasPermission("roles:write");
  const canSendNotify = hasPermission("notifications:send");

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [selectedDash, setSelectedDash] = useState<string>("patient_flow");
  const [analytics, setAnalytics] = useState<AnalyticsPayload | null>(null);
  const [dashError, setDashError] = useState<string | null>(null);
  const [settingsList, setSettingsList] = useState<HospitalSettingRead[]>([]);
  const [feedbackList, setFeedbackList] = useState<FeedbackRead[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);

  // Roles & permissions
  const [roles, setRoles] = useState<RoleRead[]>([]);
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [selectedRolePerms, setSelectedRolePerms] = useState<string[]>([]);
  const [savingPermissions, setSavingPermissions] = useState(false);

  // Notification templates & manual send
  const [templates, setTemplates] = useState<NotificationTemplateRead[]>([]);
  const [tplEventKey, setTplEventKey] = useState("appointment_reminder");
  const [tplChannel, setTplChannel] = useState<(typeof CHANNELS)[number]>("whatsapp");
  const [tplLanguage, setTplLanguage] = useState<(typeof LANGUAGES)[number]>("en");
  const [tplSubject, setTplSubject] = useState("");
  const [tplBody, setTplBody] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(false);

  const [emailTo, setEmailTo] = useState("");
  const [emailSubject, setEmailSubject] = useState("");
  const [emailBody, setEmailBody] = useState("");
  const [emailLang, setEmailLang] = useState<(typeof LANGUAGES)[number]>("en");
  const [sendingEmail, setSendingEmail] = useState(false);

  const [waPhone, setWaPhone] = useState("");
  const [waTemplateName, setWaTemplateName] = useState("");
  const [waLang, setWaLang] = useState<(typeof LANGUAGES)[number]>("en");
  const [sendingWhatsapp, setSendingWhatsapp] = useState(false);

  // Scheduled reports
  const [scheduledReports, setScheduledReports] = useState<ScheduledReportRead[]>([]);
  const [repName, setRepName] = useState("");
  const [repDashboard, setRepDashboard] = useState<(typeof DASHBOARDS)[number]>("patient_flow");
  const [repFrequency, setRepFrequency] = useState<(typeof FREQUENCIES)[number]>("daily");
  const [repFormat, setRepFormat] = useState<(typeof EXPORT_FORMATS)[number]>("pdf");
  const [repRecipients, setRepRecipients] = useState("");
  const [schedulingReport, setSchedulingReport] = useState(false);

  // Loading & error states
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [exportingFmt, setExportingFmt] = useState<"pdf" | "excel" | null>(null);
  const [savingSetting, setSavingSetting] = useState(false);
  const [resolvingFeedbackId, setResolvingFeedbackId] = useState<string | null>(null);
  const [savingOperational, setSavingOperational] = useState(false);
  const [savingThresholds, setSavingThresholds] = useState(false);

  // Policy setting form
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

  const loadDash = useCallback(
    async (dash: string) => {
      if (!canOverview) {
        setAnalytics(null);
        setDashError(null);
        return;
      }
      setDashError(null);
      const { data, error } = await apiClient.GET("/api/v1/analytics/{dashboard}", {
        params: { path: { dashboard: dash } }
      });
      if (error || !data) {
        setAnalytics(null);
        setDashError(extractApiError(error, tCommon("errorGeneric")));
        return;
      }
      setAnalytics(data as unknown as AnalyticsPayload);
    },
    [canOverview, tCommon]
  );

  const loadAll = useCallback(
    async (options: { silent?: boolean } = {}) => {
      if (!options.silent) {
        setRefreshing(true);
      }
      setLoadError(null);

      const [
        ovRes,
        stRes,
        fbRes,
        audRes,
        opRes,
        icuThRes,
        rolesRes,
        tplRes,
        repRes
      ] = await Promise.all([
        canOverview ? apiClient.GET("/api/v1/admin/overview") : Promise.resolve({ data: undefined, error: undefined }),
        canOverview || canSettings ? apiClient.GET("/api/v1/settings") : Promise.resolve({ data: undefined, error: undefined }),
        canOverview ? apiClient.GET("/api/v1/feedback") : Promise.resolve({ data: undefined, error: undefined }),
        canAudit ? apiClient.GET("/api/v1/audit-logs", { params: { query: { limit: 15 } } }) : Promise.resolve({ data: undefined, error: undefined }),
        canOverview || canSettings ? apiClient.GET("/api/v1/settings/operational") : Promise.resolve({ data: undefined, error: undefined }),
        canSettings ? apiClient.GET("/api/v1/icu/thresholds") : Promise.resolve({ data: undefined, error: undefined }),
        canReadRoles ? apiClient.GET("/api/v1/roles") : Promise.resolve({ data: undefined, error: undefined }),
        canSettings ? apiClient.GET("/api/v1/notifications/templates") : Promise.resolve({ data: undefined, error: undefined }),
        canOverview ? apiClient.GET("/api/v1/reports/schedule") : Promise.resolve({ data: undefined, error: undefined })
      ]);

      const anyErr =
        ovRes.error ||
        stRes.error ||
        fbRes.error ||
        audRes.error ||
        opRes.error ||
        icuThRes.error ||
        rolesRes.error ||
        tplRes.error ||
        repRes.error;
      if (anyErr) {
        const msg = extractApiError(anyErr, tCommon("errorGeneric"));
        setLoadError(msg);
        if (!options.silent) {
          pushToast({ title: msg, variant: "error" });
        }
      }

      if (ovRes.data) setOverview(ovRes.data as unknown as OverviewData);
      if (stRes.data) setSettingsList(stRes.data);
      if (fbRes.data) setFeedbackList(fbRes.data);
      if (audRes.data) setAuditLogs((audRes.data as unknown as AuditLogEntry[] | undefined) ?? []);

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

      if (rolesRes.data) {
        setRoles(rolesRes.data);
        setSelectedRoleId((prev) => {
          const target =
            rolesRes.data.find((r) => r.id === prev) ?? rolesRes.data[0] ?? null;
          if (target) {
            setSelectedRolePerms(target.permissions);
            return target.id;
          }
          return "";
        });
      }

      if (tplRes.data) {
        setTemplates(tplRes.data);
      }

      if (repRes.data) {
        setScheduledReports(repRes.data);
      }

      await loadDash(selectedDash);
      setRefreshing(false);
    },
    [
      canAudit,
      canOverview,
      canReadRoles,
      canSettings,
      loadDash,
      pushToast,
      selectedDash,
      tCommon
    ]
  );

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const { status: wsStatus } = useWebSocket<OverviewData>("/ws/admin", {
    enabled: canOverview,
    onMessage: (msg) => {
      if (msg && typeof msg.bed_occupancy_pct === "number") {
        setOverview(msg);
      }
    },
    onReconnect: () => {
      void loadAll({ silent: true });
    }
  });

  const allPermissionCodes = useMemo(() => {
    const set = new Set<string>();
    for (const r of roles) {
      for (const p of r.permissions) {
        set.add(p);
      }
    }
    return Array.from(set).sort();
  }, [roles]);

  const selectedRole = useMemo(
    () => roles.find((r) => r.id === selectedRoleId) ?? null,
    [roles, selectedRoleId]
  );

  const handleSelectRole = (roleId: string) => {
    setSelectedRoleId(roleId);
    const found = roles.find((r) => r.id === roleId);
    setSelectedRolePerms(found ? [...found.permissions] : []);
  };

  const handleTogglePermission = (code: string) => {
    if (!canWriteRoles) return;
    setSelectedRolePerms((prev) =>
      prev.includes(code) ? prev.filter((p) => p !== code) : [...prev, code]
    );
  };

  const handleSavePermissions = async () => {
    if (!selectedRoleId || !canWriteRoles || savingPermissions) return;
    setSavingPermissions(true);
    const { data, error } = await apiClient.PUT("/api/v1/roles/{role_id}/permissions", {
      params: { path: { role_id: selectedRoleId } },
      body: { permissions: selectedRolePerms }
    });
    setSavingPermissions(false);
    if (error || !data) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("permissionsSavedToast"), variant: "success" });
    setRoles((prev) => prev.map((r) => (r.id === data.id ? data : r)));
    setSelectedRolePerms(data.permissions);
  };

  const handleExport = async (fmt: "pdf" | "excel") => {
    if (exportingFmt) return;
    setExportingFmt(fmt);
    try {
      const blob = await downloadApiBlob(
        `/api/v1/analytics/${selectedDash}/export?format=${fmt}`
      );
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener,noreferrer");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      pushToast({ title: extractApiError(err, tCommon("errorGeneric")), variant: "error" });
    } finally {
      setExportingFmt(null);
    }
  };

  const handleSaveSetting = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSettings || savingSetting) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(settingJson) as Record<string, unknown>;
    } catch {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setSavingSetting(true);
    const { error } = await apiClient.PUT("/api/v1/settings", {
      body: {
        key: settingKey.trim(),
        category: "clinical",
        value_json: parsed,
        threshold_status: "REQUIRES CLINICAL SIGN-OFF"
      }
    });
    setSavingSetting(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll({ silent: true });
  };

  const handleResolveFeedback = async (id: string) => {
    if (!canOverview || resolvingFeedbackId) return;
    setResolvingFeedbackId(id);
    const { error } = await apiClient.PUT("/api/v1/feedback/{feedback_id}/resolve", {
      params: { path: { feedback_id: id } },
      body: { status: "resolved", resolution_notes: "Addressed by administration" }
    });
    setResolvingFeedbackId(null);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll({ silent: true });
  };

  const handleSaveOperational = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSettings || savingOperational) return;
    setSavingOperational(true);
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
    setSavingOperational(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: tAdmin("operationalSaved"), variant: "success" });
    await loadAll({ silent: true });
  };

  const handleSaveIcuThresholds = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSettings || savingThresholds) return;
    setSavingThresholds(true);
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
    setSavingThresholds(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll({ silent: true });
  };

  const handleSaveTemplate = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSettings || savingTemplate) return;
    setSavingTemplate(true);
    const { error } = await apiClient.PUT("/api/v1/notifications/templates", {
      body: {
        event_key: tplEventKey.trim(),
        channel: tplChannel,
        language: tplLanguage,
        subject: tplSubject.trim() || null,
        body_template: tplBody.trim()
      }
    });
    setSavingTemplate(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("templateSavedToast"), variant: "success" });
    await loadAll({ silent: true });
  };

  const handleSendEmail = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSendNotify || sendingEmail) return;
    setSendingEmail(true);
    const { error } = await apiClient.POST("/api/v1/notify/email", {
      body: {
        to_email: emailTo.trim(),
        subject: emailSubject.trim(),
        body: emailBody.trim(),
        language: emailLang,
        event_key: "manual_email",
        simulate_failure: false
      }
    });
    setSendingEmail(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("notifySentToast"), variant: "success" });
    setEmailSubject("");
    setEmailBody("");
  };

  const handleSendWhatsapp = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSendNotify || sendingWhatsapp) return;
    setSendingWhatsapp(true);
    const { error } = await apiClient.POST("/api/v1/notify/whatsapp", {
      body: {
        phone: waPhone.trim(),
        template_name: waTemplateName.trim(),
        language: waLang,
        params: {},
        event_key: "manual_whatsapp",
        simulate_failure: false
      }
    });
    setSendingWhatsapp(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("notifySentToast"), variant: "success" });
  };

  const handleScheduleReport = async (e: FormEvent) => {
    e.preventDefault();
    if (!(canOverview || canSettings) || schedulingReport) return;
    setSchedulingReport(true);
    const recipients = repRecipients
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const { error } = await apiClient.POST("/api/v1/reports/schedule", {
      body: {
        report_name: repName.trim(),
        dashboard: repDashboard,
        frequency: repFrequency,
        export_format: repFormat,
        recipients
      }
    });
    setSchedulingReport(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("reportScheduledToast"), variant: "success" });
    setRepName("");
    setRepRecipients("");
    await loadAll({ silent: true });
  };

  const templateColumns: ColumnDef<NotificationTemplateRead>[] = useMemo(
    () => [
      {
        key: "event_key",
        header: t("templateKeyLabel"),
        sortValue: (row) => row.event_key,
        render: (row) => <span className="font-mono text-xs font-semibold">{row.event_key}</span>
      },
      {
        key: "channel",
        header: t("templateChannelLabel"),
        sortValue: (row) => row.channel,
        render: (row) => <Badge tone="info">{row.channel}</Badge>
      },
      {
        key: "language",
        header: "Lang",
        sortValue: (row) => row.language,
        render: (row) => <Badge tone="neutral">{row.language}</Badge>
      },
      {
        key: "subject",
        header: t("templateTitleLabel"),
        render: (row) => <span className="text-xs text-foreground">{row.subject ?? "—"}</span>
      },
      {
        key: "actions",
        header: tCommon("actions"),
        render: (row) => (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setTplEventKey(row.event_key);
              setTplChannel(
                CHANNELS.includes(row.channel as (typeof CHANNELS)[number])
                  ? (row.channel as (typeof CHANNELS)[number])
                  : "email"
              );
              setTplLanguage(
                LANGUAGES.includes(row.language as (typeof LANGUAGES)[number])
                  ? (row.language as (typeof LANGUAGES)[number])
                  : "en"
              );
              setTplSubject(row.subject ?? "");
              setTplBody(row.body_template);
            }}
          >
            {t("saveTemplateBtn")}
          </Button>
        )
      }
    ],
    [t, tCommon]
  );

  const scheduledReportColumns: ColumnDef<ScheduledReportRead>[] = useMemo(
    () => [
      {
        key: "report_name",
        header: t("reportNameLabel"),
        sortValue: (row) => row.report_name,
        render: (row) => <span className="font-medium text-foreground">{row.report_name}</span>
      },
      {
        key: "dashboard",
        header: t("reportDashboardLabel"),
        sortValue: (row) => row.dashboard,
        render: (row) => <Badge tone="brand">{row.dashboard}</Badge>
      },
      {
        key: "frequency",
        header: t("reportFreqLabel"),
        sortValue: (row) => row.frequency,
        render: (row) => <span className="text-xs capitalize text-foreground">{row.frequency}</span>
      },
      {
        key: "export_format",
        header: t("reportFormatLabel"),
        render: (row) => (
          <Badge tone="neutral">{row.export_format.toUpperCase()}</Badge>
        )
      },
      {
        key: "recipients",
        header: t("reportRecipientsLabel"),
        render: (row) => (
          <span className="text-xs text-muted-foreground">
            {row.recipients.length > 0 ? row.recipients.join(", ") : "—"}
          </span>
        )
      },
      {
        key: "is_active",
        header: "Status",
        render: (row) => (
          <StatusBadge
            label={row.is_active ? tStatus("active") : "inactive"}
            tone={row.is_active ? "success" : "neutral"}
          />
        )
      }
    ],
    [t, tStatus]
  );

  return (
    <div className="space-y-6">
      <WsStatusBanner status={wsStatus} />

      {loadError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          <span>{loadError}</span>
          <Button
            variant="outline"
            size="sm"
            loading={refreshing}
            onClick={() => void loadAll()}
          >
            {tCommon("refresh")}
          </Button>
        </div>
      ) : null}

      {/* Live Overview */}
      <div className="rounded-xl border border-border bg-card p-5 shadow-subtle">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-foreground">{t("liveOverview")}</h2>
          <Button
            variant="outline"
            size="sm"
            loading={refreshing}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
            onClick={() => void loadAll()}
          >
            {tCommon("refresh")}
          </Button>
        </div>

        {!canOverview ? (
          <EmptyState title={tCommon("accessDeniedTitle")} />
        ) : overview ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-4 lg:grid-cols-7">
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("queueWaiting")}</p>
              <p className="text-xl font-bold text-foreground">{overview.waiting_queue_count}</p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("longestWait")}</p>
              <p className="text-xl font-bold text-foreground">{overview.longest_wait_minutes}</p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("bedOcc")}</p>
              <p className="text-xl font-bold text-foreground">{overview.bed_occupancy_pct}%</p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("icuAlarms")}</p>
              <p className="text-xl font-bold text-status-danger-fg">
                {overview.icu_active_alarms}
              </p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("delayedReports")}</p>
              <p className="text-xl font-bold text-foreground">{overview.delayed_reports}</p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("lowStock")}</p>
              <p className="text-xl font-bold text-status-warning-fg">
                {overview.low_stock_count}
              </p>
            </div>
            <div className="min-w-0 rounded-lg border border-border bg-surface-subtle p-3">
              <p className="text-xs text-muted-foreground">{t("doctorsOnDuty")}</p>
              <p className="text-xl font-bold text-status-success-fg">
                {overview.doctors_on_duty}
              </p>
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
        )}
      </div>

      {/* Analytics Dashboards */}
      <div className="rounded-xl border border-border bg-card p-5 shadow-subtle">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-foreground">{t("dashboardsTitle")}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label={t("dashboardsTitle")}
              value={selectedDash}
              disabled={!canOverview}
              onChange={(e) => {
                setSelectedDash(e.target.value);
                void loadDash(e.target.value);
              }}
              className="w-auto min-w-[180px]"
            >
              {DASHBOARDS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </Select>
            <Button
              variant="outline"
              size="sm"
              loading={exportingFmt === "pdf"}
              disabled={!canOverview || Boolean(exportingFmt)}
              leftIcon={<FileDown className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => void handleExport("pdf")}
            >
              {t("exportPdf")}
            </Button>
            <Button
              variant="outline"
              size="sm"
              loading={exportingFmt === "excel"}
              disabled={!canOverview || Boolean(exportingFmt)}
              leftIcon={<FileDown className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => void handleExport("excel")}
            >
              {t("exportExcel")}
            </Button>
          </div>
        </div>

        {!canOverview ? (
          <EmptyState title={tCommon("accessDeniedTitle")} />
        ) : dashError ? (
          <EmptyState
            title={dashError}
            action={
              <Button variant="outline" size="sm" onClick={() => void loadDash(selectedDash)}>
                {tCommon("refresh")}
              </Button>
            }
          />
        ) : analytics ? (
          <div className="space-y-4">
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.series}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="value" fill="hsl(var(--brand))" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <pre className="overflow-auto rounded-md border border-border bg-surface-subtle p-3 text-xs text-foreground">
              {JSON.stringify(analytics.kpis, null, 2)}
            </pre>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
        )}
      </div>

      {/* Scheduled Reports */}
      <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle">
        <h2 className="text-base font-semibold text-foreground">{t("scheduledReportsTitle")}</h2>
        <form
          onSubmit={(e) => void handleScheduleReport(e)}
          className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5"
        >
          <FormField id="rep-name" label={t("reportNameLabel")} required className="min-w-0">
            <Input
              id="rep-name"
              required
              minLength={2}
              value={repName}
              disabled={!(canOverview || canSettings)}
              onChange={(e) => setRepName(e.target.value)}
            />
          </FormField>
          <FormField id="rep-dash" label={t("reportDashboardLabel")} className="min-w-0">
            <Select
              id="rep-dash"
              value={repDashboard}
              disabled={!(canOverview || canSettings)}
              onChange={(e) => setRepDashboard(e.target.value as (typeof DASHBOARDS)[number])}
            >
              {DASHBOARDS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="rep-freq" label={t("reportFreqLabel")} className="min-w-0">
            <Select
              id="rep-freq"
              value={repFrequency}
              disabled={!(canOverview || canSettings)}
              onChange={(e) => setRepFrequency(e.target.value as (typeof FREQUENCIES)[number])}
            >
              {FREQUENCIES.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="rep-fmt" label={t("reportFormatLabel")} className="min-w-0">
            <Select
              id="rep-fmt"
              value={repFormat}
              disabled={!(canOverview || canSettings)}
              onChange={(e) => setRepFormat(e.target.value as (typeof EXPORT_FORMATS)[number])}
            >
              {EXPORT_FORMATS.map((fmt) => (
                <option key={fmt} value={fmt}>
                  {fmt.toUpperCase()}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="rep-rec" label={t("reportRecipientsLabel")} className="min-w-0">
            <Input
              id="rep-rec"
              value={repRecipients}
              placeholder="director@example.com"
              disabled={!(canOverview || canSettings)}
              onChange={(e) => setRepRecipients(e.target.value)}
            />
          </FormField>
          <div className="min-w-0 sm:col-span-2 lg:col-span-5">
            <Button
              type="submit"
              loading={schedulingReport}
              disabled={!(canOverview || canSettings) || schedulingReport || repName.trim().length < 2}
            >
              {t("scheduleReportBtn")}
            </Button>
          </div>
        </form>

        <DataTable
          rows={scheduledReports}
          columns={scheduledReportColumns}
          rowKey={(row) => row.id}
          pageSize={5}
        />
      </section>

      {/* Policy Settings + Feedback & Audit */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSaveSetting(e)}
          className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-5 shadow-subtle"
        >
          <h3 className="text-sm font-semibold text-foreground">{t("settingsTitle")}</h3>
          <FormField id="adm-set-k" label={t("settingKey")}>
            <Input
              id="adm-set-k"
              value={settingKey}
              disabled={!canSettings}
              onChange={(e) => setSettingKey(e.target.value)}
            />
          </FormField>
          <FormField id="adm-set-v" label={t("settingValue")}>
            <Input
              id="adm-set-v"
              value={settingJson}
              disabled={!canSettings}
              onChange={(e) => setSettingJson(e.target.value)}
              className="font-mono text-xs"
            />
          </FormField>
          <Button
            type="submit"
            loading={savingSetting}
            disabled={!canSettings || savingSetting || !settingKey.trim()}
          >
            {t("saveSettingBtn")}
          </Button>
          {settingsList.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="space-y-1.5 text-xs text-muted-foreground">
              {settingsList.map((s) => (
                <li
                  key={s.id}
                  className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-foreground"
                >
                  <span className="font-mono font-semibold">{s.key}</span> ={" "}
                  {JSON.stringify(s.value_json)} ({s.threshold_status})
                </li>
              ))}
            </ul>
          )}
        </form>

        <div className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-5 shadow-subtle">
          <h3 className="text-sm font-semibold text-foreground">{t("feedbackTitle")}</h3>
          {feedbackList.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="space-y-2 text-xs">
              {feedbackList.slice(0, 6).map((f) => {
                const statusLabel =
                  f.status === "resolved" || f.status === "open"
                    ? tStatus(f.status)
                    : f.status.replace(/_/g, " ");
                return (
                  <li
                    key={f.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border p-3"
                  >
                    <div className="min-w-0 flex-1">
                      <span className="font-semibold text-foreground">
                        [{f.category}] {f.rating}/5 · {f.department}
                      </span>
                      <p className="text-muted-foreground">{f.comment}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge
                        label={statusLabel}
                        tone={f.status === "resolved" ? "success" : "warning"}
                      />
                      {f.status !== "resolved" ? (
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          loading={resolvingFeedbackId === f.id}
                          disabled={!canOverview || Boolean(resolvingFeedbackId)}
                          onClick={() => void handleResolveFeedback(f.id)}
                        >
                          {t("resolveBtn")}
                        </Button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <h3 className="pt-2 text-sm font-semibold text-foreground">{t("auditTitle")}</h3>
          {auditLogs.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="max-h-40 space-y-1 overflow-auto rounded-md border border-border bg-surface-subtle p-2.5 text-xs text-muted-foreground">
              {auditLogs.map((a) => (
                <li key={a.id} className="font-mono">
                  {a.action} · {a.entity_type} ({a.user_role})
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Operational Limits & ICU Thresholds */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSaveOperational(e)}
          className="min-w-0 space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-foreground">
              {tAdmin("operationalLimitsTitle")}
            </h3>
            <StatusBadge label={tAdmin("clinicalSignOffRequired")} tone="warning" />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField id="op-reg-val" label={tAdmin("regValidityMonths")} className="min-w-0">
              <Input
                id="op-reg-val"
                type="number"
                min={1}
                value={regValidityMonths}
                disabled={!canSettings}
                onChange={(e) => setRegValidityMonths(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-slot-hold" label={tAdmin("slotHoldMinutes")} className="min-w-0">
              <Input
                id="op-slot-hold"
                type="number"
                min={1}
                value={slotHoldMinutes}
                disabled={!canSettings}
                onChange={(e) => setSlotHoldMinutes(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-aging-step" label={tAdmin("queueAgingStepMinutes")} className="min-w-0">
              <Input
                id="op-aging-step"
                type="number"
                min={1}
                value={queueAgingStepMinutes}
                disabled={!canSettings}
                onChange={(e) => setQueueAgingStepMinutes(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-max-boost" label={tAdmin("queueMaxBoost")} className="min-w-0">
              <Input
                id="op-max-boost"
                type="number"
                min={0}
                value={queueMaxBoost}
                disabled={!canSettings}
                onChange={(e) => setQueueMaxBoost(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-avg-consult" label={tAdmin("avgConsultMinutes")} className="min-w-0">
              <Input
                id="op-avg-consult"
                type="number"
                min={1}
                value={avgConsultMinutes}
                disabled={!canSettings}
                onChange={(e) => setAvgConsultMinutes(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-icu-esc" label={tAdmin("icuEscalationSeconds")} className="min-w-0">
              <Input
                id="op-icu-esc"
                type="number"
                min={10}
                value={icuEscalationSeconds}
                disabled={!canSettings}
                onChange={(e) => setIcuEscalationSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-icu-rep" label={tAdmin("icuRepeatSeconds")} className="min-w-0">
              <Input
                id="op-icu-rep"
                type="number"
                min={10}
                value={icuRepeatSeconds}
                disabled={!canSettings}
                onChange={(e) => setIcuRepeatSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-icu-stale" label={tAdmin("icuStaleSeconds")} className="min-w-0">
              <Input
                id="op-icu-stale"
                type="number"
                min={10}
                value={icuStaleSeconds}
                disabled={!canSettings}
                onChange={(e) => setIcuStaleSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="op-icu-fallback" label={tAdmin("icuFallbackCount")} className="min-w-0">
              <Input
                id="op-icu-fallback"
                type="number"
                min={1}
                value={icuFallbackCount}
                disabled={!canSettings}
                onChange={(e) => setIcuFallbackCount(Number(e.target.value))}
              />
            </FormField>
          </div>
          <Button
            type="submit"
            loading={savingOperational}
            disabled={!canSettings || savingOperational}
          >
            {tAdmin("saveOperationalBtn")}
          </Button>
        </form>

        <form
          onSubmit={(e) => void handleSaveIcuThresholds(e)}
          className="min-w-0 space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-foreground">
              {tAdmin("icuThresholdsTitle")}
            </h3>
            <StatusBadge label={tAdmin("clinicalSignOffRequired")} tone="warning" />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <FormField id="th-hr-min" label={`${tIcu("hrLabel")} (≥)`} className="min-w-0">
              <Input
                id="th-hr-min"
                type="number"
                value={hrMin}
                disabled={!canSettings}
                onChange={(e) => setHrMin(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-hr-max" label={`${tIcu("hrLabel")} (≤)`} className="min-w-0">
              <Input
                id="th-hr-max"
                type="number"
                value={hrMax}
                disabled={!canSettings}
                onChange={(e) => setHrMax(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-spo2-min" label={`${tIcu("spo2Label")} (≥)`} className="min-w-0">
              <Input
                id="th-spo2-min"
                type="number"
                value={spo2Min}
                disabled={!canSettings}
                onChange={(e) => setSpo2Min(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-bp-min" label={`${tIcu("bpSysLabel")} (≥)`} className="min-w-0">
              <Input
                id="th-bp-min"
                type="number"
                value={bpSysMin}
                disabled={!canSettings}
                onChange={(e) => setBpSysMin(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-bp-max" label={`${tIcu("bpSysLabel")} (≤)`} className="min-w-0">
              <Input
                id="th-bp-max"
                type="number"
                value={bpSysMax}
                disabled={!canSettings}
                onChange={(e) => setBpSysMax(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-rr-min" label={`${tIcu("rrLabel")} (≥)`} className="min-w-0">
              <Input
                id="th-rr-min"
                type="number"
                value={rrMin}
                disabled={!canSettings}
                onChange={(e) => setRrMin(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-rr-max" label={`${tIcu("rrLabel")} (≤)`} className="min-w-0">
              <Input
                id="th-rr-max"
                type="number"
                value={rrMax}
                disabled={!canSettings}
                onChange={(e) => setRrMax(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-temp-max" label={`${tIcu("tempLabel")} (≤)`} className="min-w-0">
              <Input
                id="th-temp-max"
                value={tempMax}
                disabled={!canSettings}
                onChange={(e) => setTempMax(e.target.value)}
              />
            </FormField>
            <FormField id="th-esc" label={tAdmin("icuEscalationSeconds")} className="min-w-0">
              <Input
                id="th-esc"
                type="number"
                value={thEscalationSeconds}
                disabled={!canSettings}
                onChange={(e) => setThEscalationSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-rep" label={tAdmin("icuRepeatSeconds")} className="min-w-0">
              <Input
                id="th-rep"
                type="number"
                value={thRepeatSeconds}
                disabled={!canSettings}
                onChange={(e) => setThRepeatSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-stale" label={tAdmin("icuStaleSeconds")} className="min-w-0">
              <Input
                id="th-stale"
                type="number"
                value={thStaleSeconds}
                disabled={!canSettings}
                onChange={(e) => setThStaleSeconds(Number(e.target.value))}
              />
            </FormField>
            <FormField id="th-fb" label={tAdmin("icuFallbackCount")} className="min-w-0">
              <Input
                id="th-fb"
                type="number"
                value={thFallbackCount}
                disabled={!canSettings}
                onChange={(e) => setThFallbackCount(Number(e.target.value))}
              />
            </FormField>
          </div>
          <Button
            type="submit"
            loading={savingThresholds}
            disabled={!canSettings || savingThresholds}
          >
            {tCommon("save")}
          </Button>
        </form>
      </div>

      {/* Roles & Permissions Matrix */}
      <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Shield className="h-4 w-4 text-primary" aria-hidden="true" />
            <h2 className="text-base font-semibold text-foreground">{t("rolesTitle")}</h2>
          </div>
          {selectedRole ? (
            <Badge tone="brand">
              {selectedRole.name.replace(/_/g, " ")} ({selectedRolePerms.length})
            </Badge>
          ) : null}
        </div>

        {!canReadRoles ? (
          <EmptyState title={tCommon("accessDeniedTitle")} />
        ) : roles.length === 0 ? (
          <EmptyState title={tCommon("noData")} />
        ) : (
          <div className="space-y-4">
            <div className="max-w-sm">
              <FormField id="rbac-role-select" label={t("rolesTitle")}>
                <Select
                  id="rbac-role-select"
                  value={selectedRoleId}
                  onChange={(e) => handleSelectRole(e.target.value)}
                >
                  {roles.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name.replace(/_/g, " ")} — {r.permissions.length}
                    </option>
                  ))}
                </Select>
              </FormField>
            </div>

            <div className="space-y-2">
              <p className="text-sm font-medium text-foreground">{t("permissionsLabel")}</p>
              <div className="flex flex-wrap gap-2">
                {allPermissionCodes.map((code) => {
                  const checked = selectedRolePerms.includes(code);
                  return (
                    <Button
                      key={code}
                      type="button"
                      role="checkbox"
                      aria-checked={checked}
                      size="sm"
                      variant={checked ? "primary" : "outline"}
                      disabled={!canWriteRoles || savingPermissions}
                      onClick={() => handleTogglePermission(code)}
                      leftIcon={
                        checked ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : undefined
                      }
                      className="font-mono text-xs"
                    >
                      {code}
                    </Button>
                  );
                })}
              </div>
            </div>

            <Button
              type="button"
              loading={savingPermissions}
              disabled={!canWriteRoles || !selectedRoleId || savingPermissions}
              onClick={() => void handleSavePermissions()}
            >
              {t("savePermissionsBtn")}
            </Button>
          </div>
        )}
      </section>

      {/* Notification Templates & Manual Send */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="min-w-0 space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">{t("templatesTitle")}</h2>
          {!canSettings ? (
            <EmptyState title={tCommon("accessDeniedTitle")} />
          ) : (
            <>
              <form
                onSubmit={(e) => void handleSaveTemplate(e)}
                className="grid grid-cols-1 gap-3 sm:grid-cols-3"
              >
                <FormField id="tpl-key" label={t("templateKeyLabel")} required className="min-w-0">
                  <Input
                    id="tpl-key"
                    required
                    minLength={2}
                    value={tplEventKey}
                    onChange={(e) => setTplEventKey(e.target.value)}
                  />
                </FormField>
                <FormField id="tpl-channel" label={t("templateChannelLabel")} className="min-w-0">
                  <Select
                    id="tpl-channel"
                    value={tplChannel}
                    onChange={(e) => setTplChannel(e.target.value as (typeof CHANNELS)[number])}
                  >
                    {CHANNELS.map((ch) => (
                      <option key={ch} value={ch}>
                        {ch}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField id="tpl-lang" label="Language" className="min-w-0">
                  <Select
                    id="tpl-lang"
                    value={tplLanguage}
                    onChange={(e) => setTplLanguage(e.target.value as (typeof LANGUAGES)[number])}
                  >
                    {LANGUAGES.map((lang) => (
                      <option key={lang} value={lang}>
                        {lang.toUpperCase()}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField
                  id="tpl-subject"
                  label={t("templateTitleLabel")}
                  className="min-w-0 sm:col-span-3"
                >
                  <Input
                    id="tpl-subject"
                    value={tplSubject}
                    onChange={(e) => setTplSubject(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="tpl-body"
                  label={t("templateBodyLabel")}
                  required
                  className="min-w-0 sm:col-span-3"
                >
                  <Textarea
                    id="tpl-body"
                    required
                    minLength={2}
                    value={tplBody}
                    onChange={(e) => setTplBody(e.target.value)}
                  />
                </FormField>
                <div className="min-w-0 sm:col-span-3">
                  <Button
                    type="submit"
                    loading={savingTemplate}
                    disabled={
                      savingTemplate || tplEventKey.trim().length < 2 || tplBody.trim().length < 2
                    }
                  >
                    {t("saveTemplateBtn")}
                  </Button>
                </div>
              </form>

              <DataTable
                rows={templates}
                columns={templateColumns}
                rowKey={(row) => row.id}
                pageSize={4}
              />
            </>
          )}
        </section>

        <section className="min-w-0 space-y-5 rounded-xl border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">{t("sendNotifyTitle")}</h2>
          {!canSendNotify ? (
            <EmptyState title={tCommon("accessDeniedTitle")} />
          ) : (
            <div className="space-y-5">
              {/* Email Dispatch */}
              <form
                onSubmit={(e) => void handleSendEmail(e)}
                className="space-y-3 rounded-lg border border-border bg-surface-subtle p-4"
              >
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <FormField
                    id="notify-email-to"
                    label={t("recipientLabel")}
                    required
                    className="min-w-0 sm:col-span-2"
                  >
                    <Input
                      id="notify-email-to"
                      type="email"
                      required
                      placeholder="patient@example.com"
                      value={emailTo}
                      onChange={(e) => setEmailTo(e.target.value)}
                    />
                  </FormField>
                  <FormField id="notify-email-lang" label="Language" className="min-w-0">
                    <Select
                      id="notify-email-lang"
                      value={emailLang}
                      onChange={(e) => setEmailLang(e.target.value as (typeof LANGUAGES)[number])}
                    >
                      {LANGUAGES.map((lang) => (
                        <option key={lang} value={lang}>
                          {lang.toUpperCase()}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                </div>
                <FormField id="notify-email-subj" label={t("templateTitleLabel")} required>
                  <Input
                    id="notify-email-subj"
                    required
                    minLength={2}
                    value={emailSubject}
                    onChange={(e) => setEmailSubject(e.target.value)}
                  />
                </FormField>
                <FormField id="notify-email-body" label={t("templateBodyLabel")} required>
                  <Textarea
                    id="notify-email-body"
                    required
                    minLength={2}
                    value={emailBody}
                    onChange={(e) => setEmailBody(e.target.value)}
                  />
                </FormField>
                <Button
                  type="submit"
                  variant="primary"
                  loading={sendingEmail}
                  disabled={
                    sendingEmail ||
                    !emailTo.trim() ||
                    emailSubject.trim().length < 2 ||
                    emailBody.trim().length < 2
                  }
                  leftIcon={<Mail className="h-4 w-4" aria-hidden="true" />}
                >
                  {t("notifyEmailBtn")}
                </Button>
              </form>

              {/* WhatsApp Dispatch */}
              <form
                onSubmit={(e) => void handleSendWhatsapp(e)}
                className="space-y-3 rounded-lg border border-border bg-surface-subtle p-4"
              >
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <FormField
                    id="notify-wa-phone"
                    label={t("recipientLabel")}
                    required
                    className="min-w-0 sm:col-span-2"
                  >
                    <Input
                      id="notify-wa-phone"
                      required
                      minLength={6}
                      placeholder="+919800000014"
                      value={waPhone}
                      onChange={(e) => setWaPhone(e.target.value)}
                    />
                  </FormField>
                  <FormField id="notify-wa-lang" label="Language" className="min-w-0">
                    <Select
                      id="notify-wa-lang"
                      value={waLang}
                      onChange={(e) => setWaLang(e.target.value as (typeof LANGUAGES)[number])}
                    >
                      {LANGUAGES.map((lang) => (
                        <option key={lang} value={lang}>
                          {lang.toUpperCase()}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                </div>
                <FormField id="notify-wa-tpl" label={t("templateKeyLabel")} required>
                  <Input
                    id="notify-wa-tpl"
                    required
                    minLength={2}
                    placeholder="appointment_confirmed"
                    value={waTemplateName}
                    onChange={(e) => setWaTemplateName(e.target.value)}
                  />
                </FormField>
                <Button
                  type="submit"
                  variant="secondary"
                  loading={sendingWhatsapp}
                  disabled={
                    sendingWhatsapp ||
                    waPhone.trim().length < 6 ||
                    waTemplateName.trim().length < 2
                  }
                  leftIcon={<MessageSquare className="h-4 w-4" aria-hidden="true" />}
                >
                  {t("notifyWhatsappBtn")}
                </Button>
              </form>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
