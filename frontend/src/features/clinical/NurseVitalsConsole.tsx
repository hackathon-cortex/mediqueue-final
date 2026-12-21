"use client";

import { Activity, AlertTriangle, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type VisitRead = components["schemas"]["VisitRead"];
type VitalRead = components["schemas"]["VitalRead"];

export function NurseVitalsConsole() {
  const t = useTranslations("clinical");
  const tMod = useTranslations("modules.nurse");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteClinical = hasPermission("clinical:write");

  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [vitalsList, setVitalsList] = useState<VitalRead[]>([]);
  const [loadingVitals, setLoadingVitals] = useState(false);
  const [lastCritical, setLastCritical] = useState<string[]>([]);

  const [bpSys, setBpSys] = useState("120");
  const [bpDia, setBpDia] = useState("80");
  const [pulse, setPulse] = useState("78");
  const [temp, setTemp] = useState("36.8");
  const [spo2, setSpo2] = useState("98");
  const [weight, setWeight] = useState("68.0");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadVisits = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    const { data, error } = await apiClient.GET("/api/v1/visits");
    if (error) {
      const msg = extractApiError(error, tCommon("errorGeneric"));
      setErrorMsg(msg);
      pushToast({ title: msg, variant: "error" });
    }
    const rows = data ?? [];
    setVisits(rows);
    setSelectedVisitId((prev) =>
      prev && rows.some((v) => v.id === prev) ? prev : (rows[0]?.id ?? "")
    );
    setLoading(false);
  }, [pushToast, tCommon]);

  const loadVitals = useCallback(
    async (visitId: string) => {
      if (!visitId) return;
      setLoadingVitals(true);
      const { data, error } = await apiClient.GET(
        "/api/v1/visits/{visit_id}/vitals",
        {
          params: { path: { visit_id: visitId } }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      setVitalsList(data ?? []);
      setLoadingVitals(false);
    },
    [pushToast, tCommon]
  );

  useEffect(() => {
    void loadVisits();
  }, [loadVisits]);

  useEffect(() => {
    if (selectedVisitId) {
      void loadVitals(selectedVisitId);
    } else {
      setVitalsList([]);
    }
  }, [selectedVisitId, loadVitals]);

  const { status: wsStatus } = useWebSocket("/ws/queue", {
    onMessage: () => {
      void loadVisits();
      if (selectedVisitId) {
        void loadVitals(selectedVisitId);
      }
    },
    onReconnect: () => {
      void loadVisits();
      if (selectedVisitId) {
        void loadVitals(selectedVisitId);
      }
    }
  });

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteClinical || !selectedVisitId || submitting) return;
    setSubmitting(true);
    const { data, error } = await apiClient.POST(
      "/api/v1/visits/{visit_id}/vitals",
      {
        params: { path: { visit_id: selectedVisitId } },
        body: {
          bp_systolic: Number(bpSys),
          bp_diastolic: Number(bpDia),
          pulse_bpm: Number(pulse),
          temperature_c: temp,
          spo2_pct: Number(spo2),
          weight_kg: weight ? weight : null,
          notes: notes.trim() || null
        }
      }
    );
    setSubmitting(false);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setLastCritical(data.is_critical ? (data.critical_flags ?? []) : []);
    pushToast({
      title: t("vitalsSaved"),
      variant: data.is_critical ? "error" : "success"
    });
    setNotes("");
    await Promise.all([loadVitals(selectedVisitId), loadVisits()]);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        badge={<StatusBadge label={t("thresholdSignOff")} tone="warning" />}
        actions={
          <Button
            variant="outline"
            size="sm"
            loading={loading}
            onClick={() => void loadVisits()}
            leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
          >
            {tCommon("refresh")}
          </Button>
        }
      />

      <WsStatusBanner status={wsStatus} />

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          {errorMsg}
        </div>
      )}

      {lastCritical.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-lg border border-status-danger-border bg-status-danger-bg p-4 text-sm text-status-danger-fg"
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <p className="font-bold">{t("criticalBanner")}</p>
            <p className="mt-1 text-xs">{lastCritical.join(" · ")}</p>
          </div>
        </div>
      )}

      {loading && visits.length === 0 ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : visits.length === 0 ? (
        <EmptyState
          icon={<Activity className="h-5 w-5" aria-hidden="true" />}
          title={tCommon("noData")}
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {canWriteClinical && (
            <form
              onSubmit={(e) => void handleSubmit(e)}
              className="grid min-w-0 gap-4 rounded-lg border border-border bg-card p-5 shadow-subtle sm:grid-cols-2"
            >
              <h2 className="text-base font-semibold text-foreground sm:col-span-2">
                {t("vitalsFormTitle")}
              </h2>
              <FormField
                id="nurseVisit"
                label={t("selectVisit")}
                className="min-w-0 sm:col-span-2"
              >
                <Select
                  id="nurseVisit"
                  value={selectedVisitId}
                  onChange={(e) => setSelectedVisitId(e.target.value)}
                >
                  {visits.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.visit_code} ({tStatus(v.status)})
                    </option>
                  ))}
                </Select>
              </FormField>
              <FormField id="bpSys" label={t("bpSystolic")} required className="min-w-0">
                <Input
                  id="bpSys"
                  type="number"
                  required
                  value={bpSys}
                  onChange={(e) => setBpSys(e.target.value)}
                />
              </FormField>
              <FormField id="bpDia" label={t("bpDiastolic")} required className="min-w-0">
                <Input
                  id="bpDia"
                  type="number"
                  required
                  value={bpDia}
                  onChange={(e) => setBpDia(e.target.value)}
                />
              </FormField>
              <FormField id="pulse" label={t("pulse")} required className="min-w-0">
                <Input
                  id="pulse"
                  type="number"
                  required
                  value={pulse}
                  onChange={(e) => setPulse(e.target.value)}
                />
              </FormField>
              <FormField id="temp" label={t("temperature")} required className="min-w-0">
                <Input
                  id="temp"
                  type="number"
                  step="0.1"
                  required
                  value={temp}
                  onChange={(e) => setTemp(e.target.value)}
                />
              </FormField>
              <FormField id="spo2" label={t("spo2")} required className="min-w-0">
                <Input
                  id="spo2"
                  type="number"
                  required
                  value={spo2}
                  onChange={(e) => setSpo2(e.target.value)}
                />
              </FormField>
              <FormField id="weight" label={t("weight")} className="min-w-0">
                <Input
                  id="weight"
                  type="number"
                  step="0.1"
                  value={weight}
                  onChange={(e) => setWeight(e.target.value)}
                />
              </FormField>
              <FormField id="vNotes" label={t("notes")} className="min-w-0 sm:col-span-2">
                <Input
                  id="vNotes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </FormField>
              <div className="sm:col-span-2">
                <Button
                  type="submit"
                  fullWidth
                  loading={submitting}
                  disabled={!selectedVisitId}
                >
                  {t("saveVitals")}
                </Button>
              </div>
            </form>
          )}

          <section
            className={`min-w-0 space-y-4 rounded-lg border border-border bg-card p-5 shadow-subtle ${
              canWriteClinical ? "" : "lg:col-span-2"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-foreground">
                {t("recentVitals")}
              </h2>
              {!canWriteClinical && (
                <div className="min-w-[220px]">
                  <Select
                    aria-label={t("selectVisit")}
                    value={selectedVisitId}
                    onChange={(e) => setSelectedVisitId(e.target.value)}
                  >
                    {visits.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.visit_code} ({tStatus(v.status)})
                      </option>
                    ))}
                  </Select>
                </div>
              )}
            </div>

            {loadingVitals ? (
              <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
            ) : vitalsList.length === 0 ? (
              <EmptyState title={tCommon("noData")} className="py-6" />
            ) : (
              <div className="space-y-3">
                {vitalsList.map((vt) => (
                  <div
                    key={vt.id}
                    className={`rounded-lg border p-3 text-xs ${
                      vt.is_critical
                        ? "border-status-danger-border bg-status-danger-bg text-status-danger-fg"
                        : "border-border bg-surface-subtle text-foreground"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">
                        BP {vt.bp_systolic}/{vt.bp_diastolic} · HR {vt.pulse_bpm} · SpO2{" "}
                        {vt.spo2_pct}% · {vt.temperature_c}°C
                      </span>
                      <StatusBadge
                        label={vt.is_critical ? tStatus("critical") : tStatus("routine")}
                        tone={vt.is_critical ? "danger" : "success"}
                      />
                    </div>
                    {vt.critical_flags && vt.critical_flags.length > 0 && (
                      <p className="mt-1 font-medium text-status-danger-fg">
                        {vt.critical_flags.join(" · ")}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
