"use client";

import { AlertTriangle, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type VisitRead = components["schemas"]["VisitRead"];
type VitalRead = components["schemas"]["VitalRead"];

export function NurseVitalsConsole() {
  const t = useTranslations("clinical");
  const tMod = useTranslations("modules.nurse");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { pushToast } = useToast();

  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [vitalsList, setVitalsList] = useState<VitalRead[]>([]);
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
    const { data } = await apiClient.GET("/api/v1/visits");
    const rows = data ?? [];
    setVisits(rows);
    if (rows.length > 0 && !selectedVisitId) {
      setSelectedVisitId(rows[0].id);
    }
    setLoading(false);
  }, [selectedVisitId]);

  const loadVitals = useCallback(async (visitId: string) => {
    if (!visitId) return;
    const { data } = await apiClient.GET("/api/v1/visits/{visit_id}/vitals", {
      params: { path: { visit_id: visitId } }
    });
    setVitalsList(data ?? []);
  }, []);

  useEffect(() => {
    void loadVisits();
  }, [loadVisits]);

  useEffect(() => {
    if (selectedVisitId) {
      void loadVitals(selectedVisitId);
    }
  }, [selectedVisitId, loadVitals]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId) return;
    setSubmitting(true);
    const { data, error } = await apiClient.POST("/api/v1/visits/{visit_id}/vitals", {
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
    });
    setSubmitting(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setLastCritical(data.is_critical ? (data.critical_flags ?? []) : []);
    pushToast({
      title: t("vitalsSaved"),
      variant: data.is_critical ? "error" : "success"
    });
    setNotes("");
    void loadVitals(selectedVisitId);
    void loadVisits();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        badge={<StatusBadge label={t("thresholdSignOff")} tone="warning" />}
        actions={
          <button
            type="button"
            onClick={() => void loadVisits()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{tCommon("refresh")}</span>
          </button>
        }
      />

      {lastCritical.length > 0 && (
        <div className="flex items-start gap-3 rounded-xl border border-destructive/50 bg-red-50 p-4 text-sm text-destructive">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-bold">{t("criticalBanner")}</p>
            <p className="mt-1 text-xs">{lastCritical.join(" · ")}</p>
          </div>
        </div>
      )}

      {loading ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : visits.length === 0 ? (
        <p className="text-sm text-muted-foreground">{tCommon("noData")}</p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <form
            onSubmit={handleSubmit}
            className="grid gap-4 rounded-xl border border-border bg-card p-5 shadow-sm sm:grid-cols-2"
          >
            <h2 className="sm:col-span-2 text-base font-semibold">{t("vitalsFormTitle")}</h2>
            <FormField id="nurseVisit" label={t("selectVisit")} className="sm:col-span-2">
              <select
                id="nurseVisit"
                value={selectedVisitId}
                onChange={(e) => setSelectedVisitId(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              >
                {visits.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.visit_code} ({tStatus(v.status)})
                  </option>
                ))}
              </select>
            </FormField>
            <FormField id="bpSys" label={t("bpSystolic")} required>
              <input
                id="bpSys"
                type="number"
                required
                value={bpSys}
                onChange={(e) => setBpSys(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="bpDia" label={t("bpDiastolic")} required>
              <input
                id="bpDia"
                type="number"
                required
                value={bpDia}
                onChange={(e) => setBpDia(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="pulse" label={t("pulse")} required>
              <input
                id="pulse"
                type="number"
                required
                value={pulse}
                onChange={(e) => setPulse(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="temp" label={t("temperature")} required>
              <input
                id="temp"
                type="number"
                step="0.1"
                required
                value={temp}
                onChange={(e) => setTemp(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="spo2" label={t("spo2")} required>
              <input
                id="spo2"
                type="number"
                required
                value={spo2}
                onChange={(e) => setSpo2(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="weight" label={t("weight")}>
              <input
                id="weight"
                type="number"
                step="0.1"
                value={weight}
                onChange={(e) => setWeight(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <FormField id="vNotes" label={t("notes")} className="sm:col-span-2">
              <input
                id="vNotes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
              />
            </FormField>
            <div className="sm:col-span-2">
              <button
                type="submit"
                disabled={submitting}
                className="min-h-[44px] w-full rounded-lg bg-primary text-sm font-semibold text-primary-foreground disabled:opacity-50"
              >
                {t("saveVitals")}
              </button>
            </div>
          </form>

          <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
            <h2 className="text-base font-semibold">{t("recentVitals")}</h2>
            {vitalsList.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">{tCommon("noData")}</p>
            ) : (
              <div className="mt-3 space-y-3">
                {vitalsList.map((vt) => (
                  <div
                    key={vt.id}
                    className={`rounded-lg border p-3 text-xs ${
                      vt.is_critical ? "border-destructive bg-red-50/70" : "border-border"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">
                        BP {vt.bp_systolic}/{vt.bp_diastolic} · HR {vt.pulse_bpm} · SpO2 {vt.spo2_pct}% · {vt.temperature_c}°C
                      </span>
                      <StatusBadge
                        label={vt.is_critical ? tStatus("critical") : tStatus("routine")}
                        tone={vt.is_critical ? "danger" : "success"}
                      />
                    </div>
                    {vt.critical_flags && vt.critical_flags.length > 0 && (
                      <p className="mt-1 font-medium text-destructive">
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
