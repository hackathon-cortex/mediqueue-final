"use client";

import {
  Activity,
  AlertTriangle,
  RefreshCw,
  ScanBarcode,
  ShieldAlert,
  Siren
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";
import { cn } from "@/lib/utils";

type IcuAlarmRead = components["schemas"]["IcuAlarmRead"];
type IcuThresholdRead = components["schemas"]["IcuThresholdRead"];
type NursingReportRead = components["schemas"]["NursingReportRead"];
type HandoverRead = components["schemas"]["HandoverRead"];

interface IcuRoundRow {
  bed_id: string;
  bed_code: string;
  ward_name: string;
  monitor_id: string | null;
  admission_code: string | null;
  patient_code: string | null;
  diagnosis: string | null;
  latest_news2: number | null;
  latest_risk: string | null;
  latest_vitals: { hr: number; bp: string; spo2: number } | null;
  active_alarms_count: number;
}

function alarmTone(status: string): StatusTone {
  if (status === "acknowledged") return "success";
  if (status === "escalated_l2") return "danger";
  return "warning";
}

export function IcuMonitorConsole() {
  const t = useTranslations("icu");
  const tMod = useTranslations("modules.icu");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteIcu = hasPermission("icu:write");
  const canAckOrCodeBlue =
    hasPermission("icu:write") || hasPermission("clinical:write");
  const canCheckEscalations =
    hasPermission("icu:write") ||
    hasPermission("admin:settings") ||
    hasPermission("clinical:write");
  const canCheckStale = hasPermission("icu:write");
  const canLogWardDose = hasPermission("pharmacy:dispense");

  const [rounds, setRounds] = useState<IcuRoundRow[]>([]);
  const [alarms, setAlarms] = useState<IcuAlarmRead[]>([]);
  const [thresholds, setThresholds] = useState<IcuThresholdRead | null>(null);
  const [reports, setReports] = useState<NursingReportRead[]>([]);
  const [handovers, setHandovers] = useState<HandoverRead[]>([]);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [loading, setLoading] = useState(true);

  const [bedId, setBedId] = useState("");
  const [hr, setHr] = useState(88);
  const [bpSys, setBpSys] = useState(118);
  const [bpDia, setBpDia] = useState(74);
  const [spo2, setSpo2] = useState(97);
  const [rr, setRr] = useState(16);
  const [temp, setTemp] = useState("37.0");

  const [nursingNotes, setNursingNotes] = useState("");
  const [sbarSummary, setSbarSummary] = useState("");
  const [wardOrderId, setWardOrderId] = useState("");
  const [scannedPatientCode, setScannedPatientCode] = useState("");
  const [scannedMedicineCode, setScannedMedicineCode] = useState("");
  const [wardDoseQty, setWardDoseQty] = useState(1);

  const [triggeringCodeBlue, setTriggeringCodeBlue] = useState(false);
  const [checkingEscalations, setCheckingEscalations] = useState(false);
  const [checkingStale, setCheckingStale] = useState(false);
  const [ackingAlarmId, setAckingAlarmId] = useState<string | null>(null);
  const [recordingReading, setRecordingReading] = useState(false);
  const [savingNursing, setSavingNursing] = useState(false);
  const [creatingHandover, setCreatingHandover] = useState(false);
  const [ackingHandoverId, setAckingHandoverId] = useState<string | null>(null);
  const [loggingWardDose, setLoggingWardDose] = useState(false);

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [rRes, aRes, tRes, nRes, hRes] = await Promise.all([
        apiClient.GET("/api/v1/icu/rounds"),
        apiClient.GET("/api/v1/icu/alerts"),
        apiClient.GET("/api/v1/icu/thresholds"),
        apiClient.GET("/api/v1/nursing/reports"),
        apiClient.GET("/api/v1/handover")
      ]);
      const firstErr =
        rRes.error ?? aRes.error ?? tRes.error ?? nRes.error ?? hRes.error;
      if (firstErr) {
        pushToast({
          title: extractApiError(firstErr, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      const roundRows = (rRes.data as IcuRoundRow[] | undefined) ?? [];
      setRounds(roundRows);
      if (roundRows.length > 0) {
        setBedId((prev) => prev || roundRows[0].bed_id);
      }
      setAlarms(aRes.data ?? []);
      setThresholds(tRes.data ?? null);
      setReports(nRes.data ?? []);
      setHandovers(hRes.data ?? []);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setLoading(false);
    }
  }, [pushToast, tCommon]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const { status: wsStatus } = useWebSocket<{ alarms?: IcuAlarmRead[] }>(
    "/ws/alarms",
    {
      onMessage: (msg) => {
        if (msg?.alarms) {
          setAlarms(msg.alarms);
        }
        void loadAll();
      },
      onReconnect: () => {
        void loadAll();
      }
    }
  );

  const handleRecordReading = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteIcu || !bedId || recordingReading) return;
    setRecordingReading(true);
    try {
      const { error } = await apiClient.POST("/api/v1/icu/readings", {
        body: {
          bed_id: bedId,
          source: "manual",
          hr_bpm: Number(hr),
          bp_sys: Number(bpSys),
          bp_dia: Number(bpDia),
          spo2_pct: Number(spo2),
          resp_rate: Number(rr),
          temp_c: temp,
          consciousness: "alert",
          on_supplemental_o2: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    } finally {
      setRecordingReading(false);
    }
  };

  const handleAckAlarm = async (alarmId: string) => {
    if (!canAckOrCodeBlue || ackingAlarmId) return;
    setAckingAlarmId(alarmId);
    try {
      const { error } = await apiClient.POST("/api/v1/icu/alerts/{alarm_id}/ack", {
        params: { path: { alarm_id: alarmId } },
        body: { note: "Bedside nurse attended" }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    } finally {
      setAckingAlarmId(null);
    }
  };

  const handleCodeBlue = async () => {
    if (!canAckOrCodeBlue || !bedId || triggeringCodeBlue) return;
    setTriggeringCodeBlue(true);
    try {
      const { error } = await apiClient.POST("/api/v1/icu/emergency-codes", {
        body: {
          bed_id: bedId,
          code_name: "CODE BLUE",
          notes: "Bedside emergency triggered"
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: "CODE BLUE", variant: "error" });
      await loadAll();
    } finally {
      setTriggeringCodeBlue(false);
    }
  };

  const handleCheckEscalations = async () => {
    if (!canCheckEscalations || checkingEscalations) return;
    setCheckingEscalations(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/icu/alarms/check-escalations"
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("checksCompletedToast"), variant: "success" });
      await loadAll();
    } finally {
      setCheckingEscalations(false);
    }
  };

  const handleCheckStale = async () => {
    if (!canCheckStale || checkingStale) return;
    setCheckingStale(true);
    try {
      const { error } = await apiClient.POST("/api/v1/icu/monitors/check-stale");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("checksCompletedToast"), variant: "success" });
      await loadAll();
    } finally {
      setCheckingStale(false);
    }
  };

  const handleSaveNursing = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteIcu || !bedId || !nursingNotes.trim() || savingNursing) return;
    setSavingNursing(true);
    try {
      const { error } = await apiClient.POST("/api/v1/nursing/reports", {
        body: {
          bed_id: bedId,
          shift: "morning",
          assessment_notes: nursingNotes.trim(),
          medication_log: []
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setNursingNotes("");
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    } finally {
      setSavingNursing(false);
    }
  };

  const handleCreateHandover = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteIcu || !bedId || !sbarSummary.trim() || creatingHandover) return;
    setCreatingHandover(true);
    try {
      const { error } = await apiClient.POST("/api/v1/handover", {
        body: {
          bed_id: bedId,
          shift_from: "morning",
          shift_to: "evening",
          sbar_summary: sbarSummary.trim(),
          pending_tasks: []
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setSbarSummary("");
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    } finally {
      setCreatingHandover(false);
    }
  };

  const handleAckHandover = async (id: string) => {
    if (!canWriteIcu || ackingHandoverId) return;
    setAckingHandoverId(id);
    try {
      const { error } = await apiClient.POST("/api/v1/handover/{handover_id}/ack", {
        params: { path: { handover_id: id } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    } finally {
      setAckingHandoverId(null);
    }
  };

  const handleLogWardDose = async (e: FormEvent) => {
    e.preventDefault();
    if (
      !canLogWardDose ||
      loggingWardDose ||
      !wardOrderId.trim() ||
      !scannedPatientCode.trim() ||
      !scannedMedicineCode.trim()
    ) {
      return;
    }
    setLoggingWardDose(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/pharmacy/ward-orders/{order_id}/dose",
        {
          params: { path: { order_id: wardOrderId.trim() } },
          body: {
            quantity: Number(wardDoseQty) || 1,
            scanned_patient_code: scannedPatientCode.trim(),
            scanned_medicine_code: scannedMedicineCode.trim()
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
      pushToast({ title: t("wardDoseLogged"), variant: "success" });
      setWardOrderId("");
      setScannedPatientCode("");
      setScannedMedicineCode("");
      setWardDoseQty(1);
      await loadAll();
    } finally {
      setLoggingWardDose(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canAckOrCodeBlue ? (
              <Button
                variant="danger"
                size="sm"
                loading={triggeringCodeBlue}
                disabled={!bedId}
                leftIcon={<Siren className="h-4 w-4" aria-hidden="true" />}
                onClick={() => void handleCodeBlue()}
              >
                {t("codeBlueBtn")}
              </Button>
            ) : null}
            {canCheckEscalations ? (
              <Button
                variant="warning"
                size="sm"
                loading={checkingEscalations}
                leftIcon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
                onClick={() => void handleCheckEscalations()}
              >
                {t("checkEscalationsBtn")}
              </Button>
            ) : null}
            {canCheckStale ? (
              <Button
                variant="secondary"
                size="sm"
                loading={checkingStale}
                leftIcon={<Activity className="h-4 w-4" aria-hidden="true" />}
                onClick={() => void handleCheckStale()}
              >
                {t("checkStaleBtn")}
              </Button>
            ) : null}
            <Button
              variant="outline"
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

      {thresholds ? (
        <div className="rounded-xl border border-status-warning-border bg-status-warning-bg px-4 py-2.5 text-xs text-status-warning-fg">
          {t("thresholdsSignOff")}: HR {thresholds.hr_min}-{thresholds.hr_max} · SpO2 &ge;{" "}
          {thresholds.spo2_min}% · BP {thresholds.bp_sys_min}-{thresholds.bp_sys_max} · Escalation{" "}
          {thresholds.escalation_seconds}s
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-4 lg:col-span-7">
          <div className="rounded-xl border border-border bg-card p-4 shadow-subtle">
            <h2 className="mb-3 text-sm font-semibold text-foreground">{t("roundsTitle")}</h2>
            {loading ? (
              <p className="text-sm text-tertiary">{tCommon("loading")}</p>
            ) : rounds.length === 0 ? (
              <EmptyState title={tCommon("noData")} className="py-6" />
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {rounds.map((r) => (
                  <Button
                    key={r.bed_id}
                    variant="outline"
                    onClick={() => setBedId(r.bed_id)}
                    className={cn(
                      "h-auto min-w-0 flex-col items-stretch justify-start gap-1 p-3 text-left font-normal",
                      r.bed_id === bedId
                        ? "border-primary bg-accent"
                        : "border-border bg-card hover:bg-surface-subtle"
                    )}
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span className="font-mono text-sm font-bold text-foreground">
                        {r.bed_code} · {r.patient_code ?? "—"}
                      </span>
                      <StatusBadge
                        label={`NEWS2 ${r.latest_news2 ?? 0}`}
                        tone={
                          r.latest_risk === "high"
                            ? "danger"
                            : r.latest_risk === "medium"
                              ? "warning"
                              : "success"
                        }
                      />
                    </div>
                    <p className="w-full text-xs text-muted-foreground">
                      {r.latest_vitals
                        ? `HR ${r.latest_vitals.hr} · BP ${r.latest_vitals.bp} · SpO2 ${r.latest_vitals.spo2}%`
                        : "—"}
                    </p>
                  </Button>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-border bg-card p-4 shadow-subtle">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-foreground">
              <AlertTriangle className="h-4 w-4 text-status-danger-fg" aria-hidden="true" />
              <span>{t("alarmsTitle")}</span>
            </h2>
            {alarms.length === 0 ? (
              <EmptyState title={t("noAlarms")} className="py-6" />
            ) : (
              <ul className="space-y-2">
                {alarms.map((al) => {
                  const trigMs = new Date(al.triggered_at).getTime();
                  const remSec = Math.max(
                    0,
                    al.escalation_seconds - Math.floor((nowMs - trigMs) / 1000)
                  );
                  return (
                    <li
                      key={al.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface-subtle/40 p-3 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-bold text-foreground">
                            {al.bed_code} · {al.patient_code}{" "}
                            {al.emergency_code ? `[${al.emergency_code}]` : ""}
                          </span>
                          {al.alarm_type === "monitor_offline" ? (
                            <StatusBadge label={t("monitorOfflineBadge")} tone="danger" />
                          ) : null}
                          {al.fallback_dispatched_at ? (
                            <StatusBadge label={t("fallbackDispatched")} tone="danger" />
                          ) : null}
                        </div>
                        <p className="text-muted-foreground">{al.trigger_reason}</p>
                        <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px]">
                          {al.status === "active" ? (
                            <span className="font-mono font-semibold text-status-danger-fg">
                              L1 in {remSec}s
                            </span>
                          ) : null}
                          <span className="text-tertiary">
                            {t("escalationRepeatsLabel")}: {al.escalation_repeat_count}
                          </span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge label={al.status} tone={alarmTone(al.status)} />
                        {al.status !== "acknowledged" && canAckOrCodeBlue ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            loading={ackingAlarmId === al.id}
                            disabled={ackingAlarmId !== null}
                            onClick={() => void handleAckAlarm(al.id)}
                          >
                            {t("ackBtn")}
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="min-w-0 space-y-4 lg:col-span-5">
          {canWriteIcu ? (
            <form
              onSubmit={(e) => void handleRecordReading(e)}
              className="space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle"
            >
              <h3 className="text-sm font-semibold text-foreground">{t("recordTitle")}</h3>
              <FormField id="icu-bed" label={t("bedSelect")}>
                <Select
                  id="icu-bed"
                  value={bedId}
                  onChange={(e) => setBedId(e.target.value)}
                >
                  {rounds.map((r) => (
                    <option key={r.bed_id} value={r.bed_id}>
                      {r.bed_code} ({r.patient_code ?? "—"})
                    </option>
                  ))}
                </Select>
              </FormField>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-3">
                <FormField id="icu-hr" label={t("hrLabel")} className="min-w-0">
                  <Input
                    id="icu-hr"
                    type="number"
                    value={hr}
                    onChange={(e) => setHr(Number(e.target.value))}
                  />
                </FormField>
                <FormField id="icu-sys" label={t("bpSysLabel")} className="min-w-0">
                  <Input
                    id="icu-sys"
                    type="number"
                    value={bpSys}
                    onChange={(e) => setBpSys(Number(e.target.value))}
                  />
                </FormField>
                <FormField id="icu-dia" label={t("bpDiaLabel")} className="min-w-0">
                  <Input
                    id="icu-dia"
                    type="number"
                    value={bpDia}
                    onChange={(e) => setBpDia(Number(e.target.value))}
                  />
                </FormField>
                <FormField id="icu-spo2" label={t("spo2Label")} className="min-w-0">
                  <Input
                    id="icu-spo2"
                    type="number"
                    value={spo2}
                    onChange={(e) => setSpo2(Number(e.target.value))}
                  />
                </FormField>
                <FormField id="icu-rr" label={t("rrLabel")} className="min-w-0">
                  <Input
                    id="icu-rr"
                    type="number"
                    value={rr}
                    onChange={(e) => setRr(Number(e.target.value))}
                  />
                </FormField>
                <FormField id="icu-temp" label={t("tempLabel")} className="min-w-0">
                  <Input
                    id="icu-temp"
                    value={temp}
                    onChange={(e) => setTemp(e.target.value)}
                  />
                </FormField>
              </div>
              <Button
                type="submit"
                fullWidth
                loading={recordingReading}
                disabled={!bedId}
              >
                {t("recordBtn")}
              </Button>
            </form>
          ) : null}

          {canWriteIcu ? (
            <form
              onSubmit={(e) => void handleSaveNursing(e)}
              className="space-y-2.5 rounded-xl border border-border bg-card p-4 shadow-subtle"
            >
              <h3 className="text-sm font-semibold text-foreground">
                {t("nursingTitle")} ({reports.length})
              </h3>
              <FormField id="icu-nnotes" label={t("nursingNotes")}>
                <Textarea
                  id="icu-nnotes"
                  rows={2}
                  value={nursingNotes}
                  onChange={(e) => setNursingNotes(e.target.value)}
                />
              </FormField>
              <Button
                type="submit"
                variant="secondary"
                fullWidth
                loading={savingNursing}
                disabled={!bedId || !nursingNotes.trim()}
              >
                {t("saveNursingBtn")}
              </Button>
            </form>
          ) : null}

          {canWriteIcu ? (
            <form
              onSubmit={(e) => void handleCreateHandover(e)}
              className="space-y-2.5 rounded-xl border border-border bg-card p-4 shadow-subtle"
            >
              <h3 className="text-sm font-semibold text-foreground">
                {t("handoverTitle")} ({handovers.length})
              </h3>
              <FormField id="icu-sbar" label={t("sbarSummary")}>
                <Textarea
                  id="icu-sbar"
                  rows={2}
                  value={sbarSummary}
                  onChange={(e) => setSbarSummary(e.target.value)}
                />
              </FormField>
              <Button
                type="submit"
                fullWidth
                loading={creatingHandover}
                disabled={!bedId || !sbarSummary.trim()}
              >
                {t("createHandoverBtn")}
              </Button>
              {handovers
                .filter((h) => h.status === "pending")
                .slice(0, 3)
                .map((h) => (
                  <div
                    key={h.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-2 text-xs"
                  >
                    <span className="min-w-0 flex-1 truncate text-foreground">
                      {h.sbar_summary}
                    </span>
                    <Button
                      variant="primary"
                      size="sm"
                      loading={ackingHandoverId === h.id}
                      disabled={ackingHandoverId !== null}
                      onClick={() => void handleAckHandover(h.id)}
                    >
                      {t("ackHandoverBtn")}
                    </Button>
                  </div>
                ))}
            </form>
          ) : null}

          {canLogWardDose ? (
            <form
              onSubmit={(e) => void handleLogWardDose(e)}
              className="space-y-2.5 rounded-xl border border-border bg-card p-4 shadow-subtle"
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <ScanBarcode className="h-4 w-4 text-primary" aria-hidden="true" />
                <span>{t("wardScanTitle")}</span>
              </h3>
              <FormField id="icu-ward-order" label={t("wardOrderIdLabel")} required>
                <Input
                  id="icu-ward-order"
                  required
                  value={wardOrderId}
                  onChange={(e) => setWardOrderId(e.target.value)}
                  className="font-mono"
                />
              </FormField>
              <FormField id="icu-scan-patient" label={t("scanPatientLabel")} required>
                <Input
                  id="icu-scan-patient"
                  required
                  value={scannedPatientCode}
                  onChange={(e) => setScannedPatientCode(e.target.value)}
                  className="font-mono"
                />
              </FormField>
              <FormField id="icu-scan-med" label={t("scanMedicineLabel")} required>
                <Input
                  id="icu-scan-med"
                  required
                  value={scannedMedicineCode}
                  onChange={(e) => setScannedMedicineCode(e.target.value)}
                  className="font-mono"
                />
              </FormField>
              <FormField id="icu-dose-qty" label={t("wardDoseQtyLabel")} required>
                <Input
                  id="icu-dose-qty"
                  type="number"
                  min={1}
                  required
                  value={wardDoseQty}
                  onChange={(e) => setWardDoseQty(Number(e.target.value))}
                />
              </FormField>
              <Button type="submit" fullWidth loading={loggingWardDose}>
                {t("wardDoseSubmit")}
              </Button>
            </form>
          ) : null}
        </div>
      </div>
    </div>
  );
}
