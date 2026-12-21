"use client";

import { BedDouble, FileDown, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, downloadApiBlob, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type BedRead = components["schemas"]["BedRead"];
type AdmissionRead = components["schemas"]["AdmissionRead"];
type BedMetricsResponse = components["schemas"]["BedMetricsResponse"];
type BedType =
  | "general"
  | "semi_private"
  | "private"
  | "icu"
  | "hdu"
  | "isolation"
  | "emergency";

function bedTone(st: string): StatusTone {
  switch (st) {
    case "available":
      return "success";
    case "occupied":
      return "danger";
    case "reserved":
    case "cleaning":
    case "pending_discharge":
      return "warning";
    default:
      return "neutral";
  }
}

export function BedBoardConsole() {
  const t = useTranslations("beds");
  const tMod = useTranslations("modules.beds");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canManageBeds = hasPermission("beds:manage");
  const canAdmit = hasPermission("beds:manage") || hasPermission("clinical:write");
  const canCheckIn = hasPermission("beds:manage") || hasPermission("icu:write");
  const canVerifyClean =
    hasPermission("beds:manage") ||
    hasPermission("icu:write") ||
    hasPermission("housekeeping:tasks");
  const canDischarge = hasPermission("beds:manage") || hasPermission("clinical:write");
  const canRunDailyCharges =
    hasPermission("beds:manage") || hasPermission("admin:settings");

  const [beds, setBeds] = useState<BedRead[]>([]);
  const [admissions, setAdmissions] = useState<AdmissionRead[]>([]);
  const [waitingList, setWaitingList] = useState<AdmissionRead[]>([]);
  const [suggestedBeds, setSuggestedBeds] = useState<BedRead[]>([]);
  const [metrics, setMetrics] = useState<BedMetricsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const [newBedCode, setNewBedCode] = useState("");
  const [newWardName, setNewWardName] = useState("");
  const [newBedType, setNewBedType] = useState<BedType>("general");
  const [newBedEquipment, setNewBedEquipment] = useState("");
  const [creatingBed, setCreatingBed] = useState(false);

  const [visitId, setVisitId] = useState("");
  const [bedType, setBedType] = useState<BedType>("general");
  const [equipmentInput, setEquipmentInput] = useState("");
  const [submittingAdmission, setSubmittingAdmission] = useState(false);

  const [monitorByAdm, setMonitorByAdm] = useState<Record<string, string>>({});
  const [transferAdmId, setTransferAdmId] = useState("");
  const [transferTargetBedId, setTransferTargetBedId] = useState("");
  const [transferring, setTransferring] = useState(false);

  const [dischargeAdmId, setDischargeAdmId] = useState("");
  const [dischargeSummary, setDischargeSummary] = useState("");
  const [discharging, setDischarging] = useState(false);

  const [runningDailyCharges, setRunningDailyCharges] = useState(false);
  const [verifyingBedId, setVerifyingBedId] = useState<string | null>(null);
  const [reservingAdmId, setReservingAdmId] = useState<string | null>(null);
  const [checkingInAdmId, setCheckingInAdmId] = useState<string | null>(null);
  const [downloadingPdfId, setDownloadingPdfId] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [bRes, aRes, wRes, mRes] = await Promise.all([
        apiClient.GET("/api/v1/beds"),
        apiClient.GET("/api/v1/admissions"),
        apiClient.GET("/api/v1/beds/waiting-list"),
        apiClient.GET("/api/v1/beds/metrics")
      ]);
      const firstErr = bRes.error ?? aRes.error ?? wRes.error ?? mRes.error;
      if (firstErr) {
        pushToast({
          title: extractApiError(firstErr, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      const bedList = bRes.data ?? [];
      setBeds(bedList);
      const admList = aRes.data ?? [];
      setAdmissions(admList);
      setWaitingList(wRes.data ?? []);
      setMetrics(mRes.data ?? null);
      const activeAdms = admList.filter((a) => a.status === "admitted");
      if (activeAdms.length > 0) {
        setTransferAdmId((prev) => prev || activeAdms[0].id);
        setDischargeAdmId((prev) => prev || activeAdms[0].id);
      }
      const availBeds = bedList.filter((b) => b.status === "available");
      if (availBeds.length > 0) {
        setTransferTargetBedId((prev) => prev || availBeds[0].id);
      }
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

  const { status: wsStatus } = useWebSocket<{ beds?: BedRead[] }>("/ws/beds", {
    onMessage: (msg) => {
      if (msg?.beds) {
        setBeds(msg.beds);
      }
    },
    onReconnect: () => {
      void loadAll();
    }
  });

  const handleCreateBed = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageBeds || creatingBed) return;
    setCreatingBed(true);
    try {
      const eqArr = newBedEquipment
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const { error } = await apiClient.POST("/api/v1/beds", {
        body: {
          bed_code: newBedCode.trim(),
          ward_name: newWardName.trim(),
          bed_type: newBedType,
          floor_number: 1,
          equipment: eqArr,
          daily_charge: "1500.00"
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("bedCreatedToast"), variant: "success" });
      setNewBedCode("");
      setNewWardName("");
      setNewBedEquipment("");
      await loadAll();
    } finally {
      setCreatingBed(false);
    }
  };

  const handleRunDailyCharges = async () => {
    if (!canRunDailyCharges || runningDailyCharges) return;
    setRunningDailyCharges(true);
    try {
      const { error } = await apiClient.POST("/api/v1/beds/run-daily-charges");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("dailyChargesDoneToast"), variant: "success" });
      await loadAll();
    } finally {
      setRunningDailyCharges(false);
    }
  };

  const handleSuggestAndAdmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canAdmit || submittingAdmission) return;
    setSubmittingAdmission(true);
    try {
      const eqArr = equipmentInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const sugRes = await apiClient.GET("/api/v1/beds/suggest", {
        params: { query: { bed_type: bedType, equipment: eqArr.join(",") } }
      });
      if (sugRes.error) {
        pushToast({
          title: extractApiError(sugRes.error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setSuggestedBeds(sugRes.data ?? []);

      if (visitId.trim()) {
        const { error } = await apiClient.POST("/api/v1/admissions", {
          body: {
            visit_id: visitId.trim(),
            requested_bed_type: bedType,
            required_equipment: eqArr,
            waiting_priority: "normal"
          }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        pushToast({ title: t("admissionCreated"), variant: "success" });
        setVisitId("");
        await loadAll();
      }
    } finally {
      setSubmittingAdmission(false);
    }
  };

  const handleReserve = async (adm: AdmissionRead) => {
    if (!canManageBeds || reservingAdmId) return;
    setReservingAdmId(adm.id);
    try {
      const sugRes = await apiClient.GET("/api/v1/beds/suggest", {
        params: {
          query: {
            bed_type: adm.requested_bed_type,
            equipment: adm.required_equipment.join(",")
          }
        }
      });
      if (sugRes.error) {
        pushToast({
          title: extractApiError(sugRes.error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      const best = sugRes.data?.[0];
      if (!best) {
        pushToast({ title: tCommon("noData"), variant: "error" });
        return;
      }
      const { error } = await apiClient.POST("/api/v1/beds/{bed_id}/reserve", {
        params: { path: { bed_id: best.id } },
        body: { admission_id: adm.id }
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
      setReservingAdmId(null);
    }
  };

  const handleCheckIn = async (adm: AdmissionRead) => {
    if (!canCheckIn || checkingInAdmId) return;
    const targetBed = adm.bed_id ?? beds.find((b) => b.status === "available")?.id;
    if (!targetBed) {
      pushToast({ title: tCommon("noData"), variant: "error" });
      return;
    }
    setCheckingInAdmId(adm.id);
    try {
      const { error } = await apiClient.POST("/api/v1/beds/{bed_id}/check-in", {
        params: { path: { bed_id: targetBed } },
        body: {
          admission_id: adm.id,
          monitor_id: monitorByAdm[adm.id]?.trim() || undefined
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
      setCheckingInAdmId(null);
    }
  };

  const handleVerifyClean = async (bedId: string) => {
    if (!canVerifyClean || verifyingBedId) return;
    setVerifyingBedId(bedId);
    try {
      const { error } = await apiClient.PUT("/api/v1/beds/{bed_id}/status", {
        params: { path: { bed_id: bedId } },
        body: { status: "available", verify_cleaning: true }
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
      setVerifyingBedId(null);
    }
  };

  const handleTransfer = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageBeds || transferring || !transferAdmId || !transferTargetBedId) return;
    setTransferring(true);
    try {
      const { error } = await apiClient.POST("/api/v1/beds/transfer", {
        body: { admission_id: transferAdmId, target_bed_id: transferTargetBedId }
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
      setTransferring(false);
    }
  };

  const handleDischarge = async (e: FormEvent) => {
    e.preventDefault();
    if (!canDischarge || discharging || !dischargeAdmId || !dischargeSummary.trim()) return;
    setDischarging(true);
    try {
      const { error } = await apiClient.POST("/api/v1/admissions/{admission_id}/discharge", {
        params: { path: { admission_id: dischargeAdmId } },
        body: {
          discharge_summary: dischargeSummary.trim(),
          skip_billing_clearance: false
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
      setDischargeSummary("");
      await loadAll();
    } finally {
      setDischarging(false);
    }
  };

  const handleDischargePdf = async (admId: string, admCode: string) => {
    if (downloadingPdfId) return;
    setDownloadingPdfId(admId);
    try {
      const blob = await downloadApiBlob(`/api/v1/admissions/${admId}/discharge-pdf`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${admCode}-discharge.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setDownloadingPdfId(null);
    }
  };

  const waitingOrReserved = useMemo(() => {
    const map = new Map<string, AdmissionRead>();
    for (const adm of waitingList) {
      map.set(adm.id, adm);
    }
    for (const adm of admissions) {
      if (adm.status === "reserved" && !map.has(adm.id)) {
        map.set(adm.id, adm);
      }
    }
    return Array.from(map.values());
  }, [waitingList, admissions]);

  const admittedList = admissions.filter((a) => a.status === "admitted");
  const dischargedList = admissions.filter((a) => a.status === "discharged");
  const availableBeds = beds.filter((b) => b.status === "available");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canRunDailyCharges ? (
              <Button
                variant="secondary"
                loading={runningDailyCharges}
                onClick={() => void handleRunDailyCharges()}
              >
                {t("runDailyChargesBtn")}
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

      {metrics ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <div className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-subtle">
            <p className="text-xs text-tertiary">{t("metricsOccupancy")}</p>
            <p className="mt-1 text-2xl font-bold text-foreground">
              {metrics.occupancy_rate_pct}%
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-subtle">
            <p className="text-xs text-tertiary">{t("metricsAvailable")}</p>
            <p className="mt-1 text-2xl font-bold text-status-success-fg">
              {metrics.available_beds} / {metrics.total_beds}
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-subtle">
            <p className="text-xs text-tertiary">{t("metricsAlos")}</p>
            <p className="mt-1 text-2xl font-bold text-foreground">
              {metrics.average_los_days}
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-subtle">
            <p className="text-xs text-tertiary">{t("metricsCleanTurn")}</p>
            <p className="mt-1 text-2xl font-bold text-foreground">
              {metrics.avg_cleaning_turnaround_minutes}
            </p>
          </div>
        </div>
      ) : null}

      <div className="rounded-xl border border-border bg-card p-4 shadow-subtle">
        <h2 className="mb-3 text-sm font-semibold text-foreground">{t("liveBoardTitle")}</h2>
        {loading ? (
          <p className="text-sm text-tertiary">{tCommon("loading")}</p>
        ) : beds.length === 0 ? (
          <EmptyState
            icon={<BedDouble className="h-5 w-5" aria-hidden="true" />}
            title={tCommon("noData")}
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {beds.map((bed) => (
              <div key={bed.id} className="min-w-0 rounded-lg border border-border bg-surface-subtle/40 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-bold text-foreground">
                    {bed.bed_code}
                  </span>
                  <StatusBadge label={bed.status} tone={bedTone(bed.status)} />
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  {bed.ward_name} · INR {bed.daily_charge}/d
                </p>
                <p className="mt-1 text-[11px] text-tertiary">
                  {bed.equipment.join(", ") || "—"} {bed.monitor_id ? `· ${bed.monitor_id}` : ""}
                </p>
                {bed.status === "cleaning" && canVerifyClean ? (
                  <Button
                    variant="primary"
                    size="sm"
                    fullWidth
                    loading={verifyingBedId === bed.id}
                    disabled={verifyingBedId !== null}
                    onClick={() => void handleVerifyClean(bed.id)}
                    className="mt-2"
                  >
                    {t("verifyCleanBtn")}
                  </Button>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>

      {canManageBeds ? (
        <form
          onSubmit={(e) => void handleCreateBed(e)}
          className="space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle"
        >
          <h3 className="text-sm font-semibold text-foreground">{t("createBedTitle")}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <FormField id="new-bed-code" label={t("bedCodeLabel")} required className="min-w-0">
              <Input
                id="new-bed-code"
                required
                minLength={2}
                maxLength={32}
                value={newBedCode}
                onChange={(e) => setNewBedCode(e.target.value)}
              />
            </FormField>
            <FormField id="new-ward-name" label={t("wardNameLabel")} required className="min-w-0">
              <Input
                id="new-ward-name"
                required
                minLength={2}
                maxLength={64}
                value={newWardName}
                onChange={(e) => setNewWardName(e.target.value)}
              />
            </FormField>
            <FormField id="new-bed-type" label={t("bedType")} className="min-w-0">
              <Select
                id="new-bed-type"
                value={newBedType}
                onChange={(e) => setNewBedType(e.target.value as BedType)}
              >
                <option value="general">general</option>
                <option value="semi_private">semi_private</option>
                <option value="private">private</option>
                <option value="icu">icu</option>
                <option value="hdu">hdu</option>
                <option value="isolation">isolation</option>
                <option value="emergency">emergency</option>
              </Select>
            </FormField>
            <FormField id="new-bed-eq" label={t("equipment")} className="min-w-0">
              <Input
                id="new-bed-eq"
                value={newBedEquipment}
                onChange={(e) => setNewBedEquipment(e.target.value)}
                placeholder="oxygen, ventilator"
              />
            </FormField>
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="submit" loading={creatingBed}>
              {t("createBedBtn")}
            </Button>
          </div>
        </form>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {canAdmit ? (
          <form
            onSubmit={(e) => void handleSuggestAndAdmit(e)}
            className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle"
          >
            <h3 className="text-sm font-semibold text-foreground">{t("suggestTitle")}</h3>
            <FormField id="adm-visit" label={t("visitId")}>
              <Input
                id="adm-visit"
                value={visitId}
                onChange={(e) => setVisitId(e.target.value)}
              />
            </FormField>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField id="adm-type" label={t("bedType")} className="min-w-0">
                <Select
                  id="adm-type"
                  value={bedType}
                  onChange={(e) => setBedType(e.target.value as BedType)}
                >
                  <option value="general">general</option>
                  <option value="semi_private">semi_private</option>
                  <option value="private">private</option>
                  <option value="icu">icu</option>
                  <option value="hdu">hdu</option>
                  <option value="isolation">isolation</option>
                  <option value="emergency">emergency</option>
                </Select>
              </FormField>
              <FormField id="adm-eq" label={t("equipment")} className="min-w-0">
                <Input
                  id="adm-eq"
                  value={equipmentInput}
                  onChange={(e) => setEquipmentInput(e.target.value)}
                  placeholder="oxygen, ventilator"
                />
              </FormField>
            </div>
            <Button type="submit" fullWidth loading={submittingAdmission}>
              {t("admitBtn")}
            </Button>
            {suggestedBeds.length > 0 ? (
              <p className="text-xs text-muted-foreground">
                Best-fit: {suggestedBeds.map((s) => s.bed_code).join(", ")}
              </p>
            ) : null}
          </form>
        ) : null}

        <div
          className={`min-w-0 space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle ${
            canAdmit ? "" : "lg:col-span-2"
          }`}
        >
          <h3 className="text-sm font-semibold text-foreground">{t("waitingListTitle")}</h3>
          {waitingOrReserved.length === 0 ? (
            <EmptyState title={t("noWaitingList")} className="py-6" />
          ) : (
            <ul className="space-y-2">
              {waitingOrReserved.map((adm) => (
                <li
                  key={adm.id}
                  className="rounded-lg border border-border bg-surface-subtle/40 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-bold text-foreground">
                      {adm.admission_code} · {adm.patient_code} ({adm.requested_bed_type})
                    </span>
                    <StatusBadge label={adm.status} tone="warning" />
                  </div>
                  {(canManageBeds || canCheckIn) && (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      {adm.status === "waiting" && canManageBeds ? (
                        <Button
                          variant="secondary"
                          size="sm"
                          loading={reservingAdmId === adm.id}
                          disabled={reservingAdmId !== null}
                          onClick={() => void handleReserve(adm)}
                        >
                          {t("reserveBtn")}
                        </Button>
                      ) : null}
                      {canCheckIn ? (
                        <>
                          <Input
                            value={monitorByAdm[adm.id] ?? ""}
                            onChange={(e) =>
                              setMonitorByAdm((prev) => ({
                                ...prev,
                                [adm.id]: e.target.value
                              }))
                            }
                            placeholder={t("monitorId")}
                            className="w-full sm:w-40"
                          />
                          <Button
                            variant="primary"
                            size="sm"
                            loading={checkingInAdmId === adm.id}
                            disabled={checkingInAdmId !== null}
                            onClick={() => void handleCheckIn(adm)}
                          >
                            {t("checkInBtn")}
                          </Button>
                        </>
                      ) : null}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {canManageBeds ? (
          <form
            onSubmit={(e) => void handleTransfer(e)}
            className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle"
          >
            <h3 className="text-sm font-semibold text-foreground">{t("transferTitle")}</h3>
            <Select
              aria-label={t("transferTitle")}
              value={transferAdmId}
              onChange={(e) => setTransferAdmId(e.target.value)}
            >
              {admittedList.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.admission_code} · {a.patient_code}
                </option>
              ))}
            </Select>
            <FormField id="trf-bed" label={t("targetBed")}>
              <Select
                id="trf-bed"
                value={transferTargetBedId}
                onChange={(e) => setTransferTargetBedId(e.target.value)}
              >
                {availableBeds.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.bed_code} ({b.ward_name})
                  </option>
                ))}
              </Select>
            </FormField>
            <Button
              type="submit"
              variant="warning"
              fullWidth
              loading={transferring}
              disabled={!transferAdmId || !transferTargetBedId}
            >
              {t("transferBtn")}
            </Button>
          </form>
        ) : null}

        <div
          className={`min-w-0 space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle ${
            canManageBeds ? "" : "lg:col-span-2"
          }`}
        >
          <h3 className="text-sm font-semibold text-foreground">{t("dischargeTitle")}</h3>
          {canDischarge ? (
            <form onSubmit={(e) => void handleDischarge(e)} className="space-y-3">
              <Select
                aria-label={t("dischargeTitle")}
                value={dischargeAdmId}
                onChange={(e) => setDischargeAdmId(e.target.value)}
              >
                {admittedList.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.admission_code} · {a.patient_code}
                  </option>
                ))}
              </Select>
              <FormField id="dc-summary" label={t("dischargeSummary")} required>
                <Textarea
                  id="dc-summary"
                  rows={2}
                  value={dischargeSummary}
                  onChange={(e) => setDischargeSummary(e.target.value)}
                  required
                />
              </FormField>
              <Button
                type="submit"
                variant="primary"
                fullWidth
                loading={discharging}
                disabled={!dischargeAdmId || !dischargeSummary.trim()}
              >
                {t("dischargeBtn")}
              </Button>
            </form>
          ) : null}
          {dischargedList.length > 0 ? (
            <div className="flex flex-wrap gap-2 pt-2">
              {dischargedList.slice(0, 4).map((d) => (
                <Button
                  key={d.id}
                  variant="outline"
                  size="sm"
                  loading={downloadingPdfId === d.id}
                  disabled={downloadingPdfId !== null}
                  leftIcon={<FileDown className="h-3.5 w-3.5" aria-hidden="true" />}
                  onClick={() => void handleDischargePdf(d.id, d.admission_code)}
                >
                  {d.admission_code} · {t("dischargePdfBtn")}
                </Button>
              ))}
            </div>
          ) : !canDischarge ? (
            <EmptyState title={tCommon("noData")} className="py-6" />
          ) : null}
        </div>
      </div>
    </div>
  );
}
