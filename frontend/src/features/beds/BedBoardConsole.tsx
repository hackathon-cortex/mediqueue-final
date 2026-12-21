"use client";

import { FileDown, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useWebSocket } from "@/lib/ws";

type BedRead = components["schemas"]["BedRead"];
type AdmissionRead = components["schemas"]["AdmissionRead"];
type BedMetricsResponse = components["schemas"]["BedMetricsResponse"];

const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/api\/v1\/?$/, "");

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
  const { pushToast } = useToast();

  const [beds, setBeds] = useState<BedRead[]>([]);
  const [admissions, setAdmissions] = useState<AdmissionRead[]>([]);
  const [suggestedBeds, setSuggestedBeds] = useState<BedRead[]>([]);
  const [metrics, setMetrics] = useState<BedMetricsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const [visitId, setVisitId] = useState("");
  const [bedType, setBedType] = useState<"general" | "semi_private" | "private" | "icu" | "hdu" | "isolation" | "emergency">("general");
  const [equipmentInput, setEquipmentInput] = useState("");

  const [monitorByAdm, setMonitorByAdm] = useState<Record<string, string>>({});
  const [transferAdmId, setTransferAdmId] = useState("");
  const [transferTargetBedId, setTransferTargetBedId] = useState("");
  const [dischargeAdmId, setDischargeAdmId] = useState("");
  const [dischargeSummary, setDischargeSummary] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    const [bRes, aRes, mRes] = await Promise.all([
      apiClient.GET("/api/v1/beds"),
      apiClient.GET("/api/v1/admissions"),
      apiClient.GET("/api/v1/beds/metrics")
    ]);
    const bedList = bRes.data ?? [];
    setBeds(bedList);
    const admList = aRes.data ?? [];
    setAdmissions(admList);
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
    setLoading(false);
  }, []);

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

  const handleSuggestAndAdmit = async (e: FormEvent) => {
    e.preventDefault();
    const eqArr = equipmentInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const sugRes = await apiClient.GET("/api/v1/beds/suggest", {
      params: { query: { bed_type: bedType, equipment: eqArr.join(",") } }
    });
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
        pushToast({ title: tCommon("errorGeneric"), variant: "error" });
        return;
      }
      pushToast({ title: t("admissionCreated"), variant: "success" });
      setVisitId("");
      await loadAll();
    }
  };

  const handleReserve = async (adm: AdmissionRead) => {
    const sugRes = await apiClient.GET("/api/v1/beds/suggest", {
      params: {
        query: {
          bed_type: adm.requested_bed_type,
          equipment: adm.required_equipment.join(",")
        }
      }
    });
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleCheckIn = async (adm: AdmissionRead) => {
    const targetBed = adm.bed_id ?? beds.find((b) => b.status === "available")?.id;
    if (!targetBed) return;
    const { error } = await apiClient.POST("/api/v1/beds/{bed_id}/check-in", {
      params: { path: { bed_id: targetBed } },
      body: {
        admission_id: adm.id,
        monitor_id: monitorByAdm[adm.id]?.trim() || undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleVerifyClean = async (bedId: string) => {
    const { error } = await apiClient.PUT("/api/v1/beds/{bed_id}/status", {
      params: { path: { bed_id: bedId } },
      body: { status: "available", verify_cleaning: true }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleTransfer = async (e: FormEvent) => {
    e.preventDefault();
    if (!transferAdmId || !transferTargetBedId) return;
    const { error } = await apiClient.POST("/api/v1/beds/transfer", {
      body: { admission_id: transferAdmId, target_bed_id: transferTargetBedId }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleDischarge = async (e: FormEvent) => {
    e.preventDefault();
    if (!dischargeAdmId || !dischargeSummary.trim()) return;
    const { error } = await apiClient.POST("/api/v1/admissions/{admission_id}/discharge", {
      params: { path: { admission_id: dischargeAdmId } },
      body: {
        discharge_summary: dischargeSummary.trim(),
        skip_billing_clearance: false
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    setDischargeSummary("");
    await loadAll();
  };

  const handleDischargePdf = async (admId: string) => {
    const tokens = getStoredTokens();
    const res = await fetch(`${API_BASE}/api/v1/admissions/${admId}/discharge-pdf`, {
      headers: tokens?.accessToken ? { Authorization: `Bearer ${tokens.accessToken}` } : {}
    });
    if (!res.ok) return;
    const url = URL.createObjectURL(await res.blob());
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const waitingOrReserved = admissions.filter(
    (a) => a.status === "waiting" || a.status === "reserved"
  );
  const admittedList = admissions.filter((a) => a.status === "admitted");
  const dischargedList = admissions.filter((a) => a.status === "discharged");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            {tCommon("refresh")}
          </button>
        }
      />

      <WsStatusBanner status={wsStatus} />

      {metrics ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-xs text-slate-500">{t("metricsOccupancy")}</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">{metrics.occupancy_rate_pct}%</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-xs text-slate-500">{t("metricsAvailable")}</p>
            <p className="mt-1 text-2xl font-bold text-emerald-600">
              {metrics.available_beds} / {metrics.total_beds}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-xs text-slate-500">{t("metricsAlos")}</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">{metrics.average_los_days}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-xs text-slate-500">{t("metricsCleanTurn")}</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {metrics.avg_cleaning_turnaround_minutes}
            </p>
          </div>
        </div>
      ) : null}

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">{t("liveBoardTitle")}</h2>
        {loading ? (
          <p className="text-sm text-slate-500">{tCommon("loading")}</p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {beds.map((bed) => (
              <div key={bed.id} className="rounded-lg border border-slate-200 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-bold text-slate-900">{bed.bed_code}</span>
                  <StatusBadge label={bed.status} tone={bedTone(bed.status)} />
                </div>
                <p className="mt-1 text-xs text-slate-600">
                  {bed.ward_name} · INR {bed.daily_charge}/d
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  {bed.equipment.join(", ") || "—"} {bed.monitor_id ? `· ${bed.monitor_id}` : ""}
                </p>
                {bed.status === "cleaning" ? (
                  <button
                    type="button"
                    onClick={() => void handleVerifyClean(bed.id)}
                    className="mt-2 w-full rounded bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    {t("verifyCleanBtn")}
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSuggestAndAdmit(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <h3 className="text-sm font-semibold text-slate-900">{t("suggestTitle")}</h3>
          <FormField id="adm-visit" label={t("visitId")}>
            <input
              id="adm-visit"
              value={visitId}
              onChange={(e) => setVisitId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField id="adm-type" label={t("bedType")}>
              <select
                id="adm-type"
                value={bedType}
                onChange={(e) => setBedType(e.target.value as typeof bedType)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="general">general</option>
                <option value="semi_private">semi_private</option>
                <option value="private">private</option>
                <option value="icu">icu</option>
                <option value="hdu">hdu</option>
                <option value="isolation">isolation</option>
                <option value="emergency">emergency</option>
              </select>
            </FormField>
            <FormField id="adm-eq" label={t("equipment")}>
              <input
                id="adm-eq"
                value={equipmentInput}
                onChange={(e) => setEquipmentInput(e.target.value)}
                placeholder="oxygen, ventilator"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </FormField>
          </div>
          <button
            type="submit"
            className="w-full rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700"
          >
            {t("admitBtn")}
          </button>
          {suggestedBeds.length > 0 ? (
            <p className="text-xs text-slate-600">
              Best-fit: {suggestedBeds.map((s) => s.bed_code).join(", ")}
            </p>
          ) : null}
        </form>

        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">{t("waitingListTitle")}</h3>
          {waitingOrReserved.length === 0 ? (
            <p className="text-xs text-slate-500">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2">
              {waitingOrReserved.map((adm) => (
                <li key={adm.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold">
                      {adm.admission_code} · {adm.patient_code} ({adm.requested_bed_type})
                    </span>
                    <StatusBadge label={adm.status} tone="warning" />
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {adm.status === "waiting" ? (
                      <button
                        type="button"
                        onClick={() => void handleReserve(adm)}
                        className="rounded bg-indigo-600 px-2.5 py-1 font-semibold text-white"
                      >
                        {t("reserveBtn")}
                      </button>
                    ) : null}
                    <input
                      value={monitorByAdm[adm.id] ?? ""}
                      onChange={(e) =>
                        setMonitorByAdm((prev) => ({ ...prev, [adm.id]: e.target.value }))
                      }
                      placeholder={t("monitorId")}
                      className="rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => void handleCheckIn(adm)}
                      className="rounded bg-slate-900 px-2.5 py-1 font-semibold text-white"
                    >
                      {t("checkInBtn")}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleTransfer(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <h3 className="text-sm font-semibold text-slate-900">{t("transferTitle")}</h3>
          <select
            value={transferAdmId}
            onChange={(e) => setTransferAdmId(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            {admittedList.map((a) => (
              <option key={a.id} value={a.id}>
                {a.admission_code} · {a.patient_code}
              </option>
            ))}
          </select>
          <FormField id="trf-bed" label={t("targetBed")}>
            <select
              id="trf-bed"
              value={transferTargetBedId}
              onChange={(e) => setTransferTargetBedId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              {beds
                .filter((b) => b.status === "available")
                .map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.bed_code} ({b.ward_name})
                  </option>
                ))}
            </select>
          </FormField>
          <button
            type="submit"
            className="w-full rounded-lg bg-amber-600 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-700"
          >
            {t("transferBtn")}
          </button>
        </form>

        <form
          onSubmit={(e) => void handleDischarge(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <h3 className="text-sm font-semibold text-slate-900">{t("dischargeTitle")}</h3>
          <select
            value={dischargeAdmId}
            onChange={(e) => setDischargeAdmId(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            {admittedList.map((a) => (
              <option key={a.id} value={a.id}>
                {a.admission_code} · {a.patient_code}
              </option>
            ))}
          </select>
          <FormField id="dc-summary" label={t("dischargeSummary")}>
            <textarea
              id="dc-summary"
              rows={2}
              value={dischargeSummary}
              onChange={(e) => setDischargeSummary(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              required
            />
          </FormField>
          <button
            type="submit"
            className="w-full rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
          >
            {t("dischargeBtn")}
          </button>
          {dischargedList.length > 0 ? (
            <div className="flex flex-wrap gap-2 pt-2">
              {dischargedList.slice(0, 4).map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => void handleDischargePdf(d.id)}
                  className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 text-xs"
                >
                  <FileDown className="h-3.5 w-3.5" />
                  {d.admission_code} · {t("dischargePdfBtn")}
                </button>
              ))}
            </div>
          ) : null}
        </form>
      </div>
    </div>
  );
}
