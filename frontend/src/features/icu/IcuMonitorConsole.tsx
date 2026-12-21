"use client";

import { AlertTriangle, RefreshCw, ScanBarcode, Siren } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useWebSocket } from "@/lib/ws";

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
  const { pushToast } = useToast();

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

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    const [rRes, aRes, tRes, nRes, hRes] = await Promise.all([
      apiClient.GET("/api/v1/icu/rounds"),
      apiClient.GET("/api/v1/icu/alerts"),
      apiClient.GET("/api/v1/icu/thresholds"),
      apiClient.GET("/api/v1/nursing/reports"),
      apiClient.GET("/api/v1/handover")
    ]);
    const roundRows = (rRes.data as IcuRoundRow[] | undefined) ?? [];
    setRounds(roundRows);
    if (roundRows.length > 0) {
      setBedId((prev) => prev || roundRows[0].bed_id);
    }
    setAlarms(aRes.data ?? []);
    setThresholds(tRes.data ?? null);
    setReports(nRes.data ?? []);
    setHandovers(hRes.data ?? []);
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const { status: wsStatus } = useWebSocket<{ alarms?: IcuAlarmRead[] }>("/ws/alarms", {
    onMessage: (msg) => {
      if (msg?.alarms) {
        setAlarms(msg.alarms);
      }
      void loadAll();
    },
    onReconnect: () => {
      void loadAll();
    }
  });

  const handleRecordReading = async (e: FormEvent) => {
    e.preventDefault();
    if (!bedId) return;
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleAckAlarm = async (alarmId: string) => {
    const { error } = await apiClient.POST("/api/v1/icu/alerts/{alarm_id}/ack", {
      params: { path: { alarm_id: alarmId } },
      body: { note: "Bedside nurse attended" }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleCodeBlue = async () => {
    if (!bedId) return;
    const { error } = await apiClient.POST("/api/v1/icu/emergency-codes", {
      body: { bed_id: bedId, code_name: "CODE BLUE", notes: "Bedside emergency triggered" }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: "CODE BLUE", variant: "error" });
    await loadAll();
  };

  const handleSaveNursing = async (e: FormEvent) => {
    e.preventDefault();
    if (!bedId || !nursingNotes.trim()) return;
    const { error } = await apiClient.POST("/api/v1/nursing/reports", {
      body: {
        bed_id: bedId,
        shift: "morning",
        assessment_notes: nursingNotes.trim(),
        medication_log: []
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setNursingNotes("");
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleCreateHandover = async (e: FormEvent) => {
    e.preventDefault();
    if (!bedId || !sbarSummary.trim()) return;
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setSbarSummary("");
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleAckHandover = async (id: string) => {
    const { error } = await apiClient.POST("/api/v1/handover/{handover_id}/ack", {
      params: { path: { handover_id: id } }
    });
    if (!error) {
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadAll();
    }
  };

  const handleLogWardDose = async (e: FormEvent) => {
    e.preventDefault();
    if (
      !wardOrderId.trim() ||
      !scannedPatientCode.trim() ||
      !scannedMedicineCode.trim()
    ) {
      return;
    }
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("wardDoseLogged"), variant: "success" });
    setWardOrderId("");
    setScannedPatientCode("");
    setScannedMedicineCode("");
    setWardDoseQty(1);
    await loadAll();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleCodeBlue()}
              disabled={!bedId}
              className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              <Siren className="h-4 w-4" />
              {t("codeBlueBtn")}
            </button>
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

      <WsStatusBanner status={wsStatus} />

      {thresholds ? (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          {t("thresholdsSignOff")}: HR {thresholds.hr_min}-{thresholds.hr_max} · SpO2 &ge;{" "}
          {thresholds.spo2_min}% · BP {thresholds.bp_sys_min}-{thresholds.bp_sys_max} · Escalation{" "}
          {thresholds.escalation_seconds}s
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">{t("roundsTitle")}</h2>
            {loading ? (
              <p className="text-sm text-slate-500">{tCommon("loading")}</p>
            ) : rounds.length === 0 ? (
              <p className="text-sm text-slate-500">{tCommon("noData")}</p>
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {rounds.map((r) => (
                  <button
                    key={r.bed_id}
                    type="button"
                    onClick={() => setBedId(r.bed_id)}
                    className={`rounded-lg border p-3 text-left ${
                      r.bed_id === bedId ? "border-teal-500 bg-teal-50/50" : "border-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-sm font-bold">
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
                    <p className="mt-1 text-xs text-slate-600">
                      {r.latest_vitals
                        ? `HR ${r.latest_vitals.hr} · BP ${r.latest_vitals.bp} · SpO2 ${r.latest_vitals.spo2}%`
                        : "—"}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-900">
              <AlertTriangle className="h-4 w-4 text-rose-600" />
              {t("alarmsTitle")}
            </h2>
            {alarms.length === 0 ? (
              <p className="text-xs text-slate-500">{t("noAlarms")}</p>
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
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-bold text-slate-900">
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
                        <p className="text-slate-600">{al.trigger_reason}</p>
                        <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px]">
                          {al.status === "active" ? (
                            <span className="font-mono text-rose-600">L1 in {remSec}s</span>
                          ) : null}
                          <span className="text-slate-500">
                            {t("escalationRepeatsLabel")}: {al.escalation_repeat_count}
                          </span>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge label={al.status} tone={alarmTone(al.status)} />
                        {al.status !== "acknowledged" ? (
                          <button
                            type="button"
                            onClick={() => void handleAckAlarm(al.id)}
                            className="rounded bg-slate-900 px-2.5 py-1 font-semibold text-white"
                          >
                            {t("ackBtn")}
                          </button>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <form
            onSubmit={(e) => void handleRecordReading(e)}
            className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <h3 className="text-sm font-semibold text-slate-900">{t("recordTitle")}</h3>
            <FormField id="icu-bed" label={t("bedSelect")}>
              <select
                id="icu-bed"
                value={bedId}
                onChange={(e) => setBedId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                {rounds.map((r) => (
                  <option key={r.bed_id} value={r.bed_id}>
                    {r.bed_code} ({r.patient_code ?? "—"})
                  </option>
                ))}
              </select>
            </FormField>
            <div className="grid grid-cols-3 gap-2">
              <FormField id="icu-hr" label={t("hrLabel")}>
                <input
                  id="icu-hr"
                  type="number"
                  value={hr}
                  onChange={(e) => setHr(Number(e.target.value))}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
              <FormField id="icu-sys" label={t("bpSysLabel")}>
                <input
                  id="icu-sys"
                  type="number"
                  value={bpSys}
                  onChange={(e) => setBpSys(Number(e.target.value))}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
              <FormField id="icu-dia" label={t("bpDiaLabel")}>
                <input
                  id="icu-dia"
                  type="number"
                  value={bpDia}
                  onChange={(e) => setBpDia(Number(e.target.value))}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
              <FormField id="icu-spo2" label={t("spo2Label")}>
                <input
                  id="icu-spo2"
                  type="number"
                  value={spo2}
                  onChange={(e) => setSpo2(Number(e.target.value))}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
              <FormField id="icu-rr" label={t("rrLabel")}>
                <input
                  id="icu-rr"
                  type="number"
                  value={rr}
                  onChange={(e) => setRr(Number(e.target.value))}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
              <FormField id="icu-temp" label={t("tempLabel")}>
                <input
                  id="icu-temp"
                  value={temp}
                  onChange={(e) => setTemp(e.target.value)}
                  className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                />
              </FormField>
            </div>
            <button
              type="submit"
              disabled={!bedId}
              className="w-full rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
            >
              {t("recordBtn")}
            </button>
          </form>

          <form
            onSubmit={(e) => void handleSaveNursing(e)}
            className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <h3 className="text-sm font-semibold text-slate-900">
              {t("nursingTitle")} ({reports.length})
            </h3>
            <FormField id="icu-nnotes" label={t("nursingNotes")}>
              <textarea
                id="icu-nnotes"
                rows={2}
                value={nursingNotes}
                onChange={(e) => setNursingNotes(e.target.value)}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </FormField>
            <button
              type="submit"
              disabled={!bedId}
              className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              {t("saveNursingBtn")}
            </button>
          </form>

          <form
            onSubmit={(e) => void handleCreateHandover(e)}
            className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <h3 className="text-sm font-semibold text-slate-900">
              {t("handoverTitle")} ({handovers.length})
            </h3>
            <FormField id="icu-sbar" label={t("sbarSummary")}>
              <textarea
                id="icu-sbar"
                rows={2}
                value={sbarSummary}
                onChange={(e) => setSbarSummary(e.target.value)}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </FormField>
            <button
              type="submit"
              disabled={!bedId}
              className="w-full rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              {t("createHandoverBtn")}
            </button>
            {handovers
              .filter((h) => h.status === "pending")
              .slice(0, 3)
              .map((h) => (
                <div
                  key={h.id}
                  className="flex items-center justify-between gap-2 rounded border border-slate-200 p-2 text-xs"
                >
                  <span className="truncate">{h.sbar_summary}</span>
                  <button
                    type="button"
                    onClick={() => void handleAckHandover(h.id)}
                    className="shrink-0 rounded bg-emerald-600 px-2 py-1 text-white"
                  >
                    {t("ackHandoverBtn")}
                  </button>
                </div>
              ))}
          </form>

          <form
            onSubmit={(e) => void handleLogWardDose(e)}
            className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <ScanBarcode className="h-4 w-4 text-teal-600" />
              {t("wardScanTitle")}
            </h3>
            <FormField id="icu-ward-order" label={t("wardOrderIdLabel")} required>
              <input
                id="icu-ward-order"
                required
                value={wardOrderId}
                onChange={(e) => setWardOrderId(e.target.value)}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
              />
            </FormField>
            <FormField id="icu-scan-patient" label={t("scanPatientLabel")} required>
              <input
                id="icu-scan-patient"
                required
                value={scannedPatientCode}
                onChange={(e) => setScannedPatientCode(e.target.value)}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
              />
            </FormField>
            <FormField id="icu-scan-med" label={t("scanMedicineLabel")} required>
              <input
                id="icu-scan-med"
                required
                value={scannedMedicineCode}
                onChange={(e) => setScannedMedicineCode(e.target.value)}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
              />
            </FormField>
            <FormField id="icu-dose-qty" label={t("wardDoseQtyLabel")} required>
              <input
                id="icu-dose-qty"
                type="number"
                min={1}
                required
                value={wardDoseQty}
                onChange={(e) => setWardDoseQty(Number(e.target.value))}
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </FormField>
            <button
              type="submit"
              className="w-full rounded-lg bg-teal-600 px-3 py-2 text-xs font-semibold text-white hover:bg-teal-700"
            >
              {t("wardDoseSubmit")}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
