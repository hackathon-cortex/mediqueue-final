"use client";

import { AlertTriangle, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type MedicineStockSummary = components["schemas"]["MedicineStockSummary"];
type PrescriptionRead = components["schemas"]["PrescriptionRead"];

export function PrescriptionBuilder({ visitId }: { visitId: string }) {
  const t = useTranslations("pharmacy");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [catalog, setCatalog] = useState<MedicineStockSummary[]>([]);
  const [medSearch, setMedSearch] = useState("");
  const [genericName, setGenericName] = useState("");
  const [selectedMedId, setSelectedMedId] = useState<string | null>(null);
  const [dose, setDose] = useState("500mg");
  const [dailyDoseMg, setDailyDoseMg] = useState("");
  const [freq, setFreq] = useState("BD");
  const [days, setDays] = useState(5);
  const [qty, setQty] = useState(10);
  const [issued, setIssued] = useState<PrescriptionRead | null>(null);
  const [overrideReason, setOverrideReason] = useState("");
  const [overriding, setOverriding] = useState(false);

  useEffect(() => {
    const load = async () => {
      const { data } = await apiClient.GET("/api/v1/inventory/stock");
      setCatalog(data ?? []);
    };
    void load();
  }, []);

  const suggestions = catalog.filter(
    (c) =>
      medSearch.trim() &&
      (c.medicine.name.toLowerCase().includes(medSearch.toLowerCase()) ||
        c.medicine.generic_name.toLowerCase().includes(medSearch.toLowerCase()))
  );

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!visitId || !medSearch.trim()) return;
    const parsedDailyDose = dailyDoseMg.trim() ? Number(dailyDoseMg) : null;
    const { data, error } = await apiClient.POST("/api/v1/prescriptions", {
      body: {
        visit_id: visitId,
        items: [
          {
            medicine_id: selectedMedId,
            medicine_name: medSearch.trim(),
            generic_name: genericName.trim() || null,
            dose: dose.trim(),
            daily_dose_mg:
              parsedDailyDose !== null && !Number.isNaN(parsedDailyDose)
                ? parsedDailyDose
                : null,
            frequency: freq.trim(),
            duration_days: Number(days),
            quantity_prescribed: Number(qty)
          }
        ]
      }
    });
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setIssued(data);
    setOverrideReason("");
    pushToast({
      title: t("rxIssued"),
      description: data.prescription_code,
      variant: "success"
    });
  };

  const handleOverrideSafety = async (e: FormEvent) => {
    e.preventDefault();
    if (!issued || !overrideReason.trim()) return;
    setOverriding(true);
    const { data, error } = await apiClient.POST(
      "/api/v1/prescriptions/{prescription_id}/override-safety",
      {
        params: { path: { prescription_id: issued.id } },
        body: { reason: overrideReason.trim() }
      }
    );
    setOverriding(false);
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setIssued(data);
    setOverrideReason("");
    pushToast({ title: t("overrideSuccess"), variant: "success" });
  };

  return (
    <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <h3 className="text-base font-semibold">{t("rxBuilderTitle")}</h3>
      <form onSubmit={handleSubmit} className="mt-3 grid gap-3 sm:grid-cols-2">
        <FormField id="rxMed" label={t("medName")} className="sm:col-span-2" required>
          <input
            id="rxMed"
            required
            value={medSearch}
            onChange={(e) => {
              setMedSearch(e.target.value);
              setSelectedMedId(null);
            }}
            className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
          />
          {suggestions.length > 0 && !selectedMedId && (
            <div className="mt-1 max-h-32 overflow-y-auto rounded-lg border border-border bg-card p-1 text-xs shadow">
              {suggestions.slice(0, 6).map((s) => (
                <button
                  key={s.medicine.id}
                  type="button"
                  onClick={() => {
                    setMedSearch(s.medicine.name);
                    setSelectedMedId(s.medicine.id);
                    setGenericName(s.medicine.generic_name ?? "");
                  }}
                  className="flex w-full justify-between rounded px-2 py-1.5 text-left hover:bg-muted"
                >
                  <span>
                    {s.medicine.name} ({s.medicine.generic_name})
                  </span>
                  <span className="font-mono text-muted-foreground">
                    {s.total_available}
                  </span>
                </button>
              ))}
            </div>
          )}
        </FormField>
        <FormField id="rxGenericName" label={t("genericNameLabel")}>
          <input
            id="rxGenericName"
            value={genericName}
            onChange={(e) => setGenericName(e.target.value)}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <FormField id="rxDailyDoseMg" label={t("dailyDoseMgLabel")}>
          <input
            id="rxDailyDoseMg"
            type="number"
            min={0}
            step="any"
            value={dailyDoseMg}
            onChange={(e) => setDailyDoseMg(e.target.value)}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <FormField id="rxDose" label={t("dose")} required>
          <input
            id="rxDose"
            required
            value={dose}
            onChange={(e) => setDose(e.target.value)}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <FormField id="rxFreq" label={t("frequency")} required>
          <input
            id="rxFreq"
            required
            value={freq}
            onChange={(e) => setFreq(e.target.value)}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <FormField id="rxDays" label={t("days")}>
          <input
            id="rxDays"
            type="number"
            min={1}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <FormField id="rxQty" label={t("quantity")}>
          <input
            id="rxQty"
            type="number"
            min={1}
            value={qty}
            onChange={(e) => setQty(Number(e.target.value))}
            className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
          />
        </FormField>
        <div className="sm:col-span-2">
          <button
            type="submit"
            disabled={!visitId}
            className="min-h-[42px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground disabled:opacity-50"
          >
            {t("createRxBtn")}
          </button>
        </div>
      </form>

      {issued && (
        <div className="mt-4 space-y-3 rounded-lg border border-border bg-muted/30 p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono font-bold text-primary">
              {issued.prescription_code} (v{issued.version})
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              {issued.safety_override_by && (
                <StatusBadge label={t("overriddenBadge")} tone="warning" />
              )}
              <StatusBadge label={issued.status} tone="info" />
            </div>
          </div>

          {issued.safety_override_by && issued.safety_override_reason && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-amber-950">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p className="font-semibold">{t("overriddenBadge")}</p>
                <p>{issued.safety_override_reason}</p>
              </div>
            </div>
          )}

          {(issued.safety_warnings ?? []).map((w, i) => (
            <p key={i} className="font-medium text-destructive">
              {String(w.type)}: {String(w.detail)}
            </p>
          ))}

          {issued.has_blocking_alert && !issued.safety_override_by && (
            <form
              onSubmit={handleOverrideSafety}
              className="space-y-3 rounded-lg border-2 border-red-500 bg-red-50 p-3 text-red-950"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                <div>
                  <p className="font-bold text-red-800">{t("blockingAlertTitle")}</p>
                  <p className="mt-0.5 text-red-700">{t("blockingAlertDesc")}</p>
                </div>
              </div>
              <FormField id="rxOverrideReason" label={t("overrideReasonLabel")} required>
                <input
                  id="rxOverrideReason"
                  required
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  className="min-h-[40px] w-full rounded-lg border border-red-300 bg-white px-3 text-xs text-foreground"
                />
              </FormField>
              <button
                type="submit"
                disabled={overriding || !overrideReason.trim()}
                className="min-h-[40px] rounded-lg bg-red-700 px-4 text-xs font-semibold text-white hover:bg-red-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t("overrideSafetyBtn")}
              </button>
            </form>
          )}
        </div>
      )}
    </section>
  );
}
