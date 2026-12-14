"use client";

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
  const [selectedMedId, setSelectedMedId] = useState<string | null>(null);
  const [dose, setDose] = useState("500mg");
  const [freq, setFreq] = useState("BD");
  const [days, setDays] = useState(5);
  const [qty, setQty] = useState(10);
  const [issued, setIssued] = useState<PrescriptionRead | null>(null);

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
    const { data, error } = await apiClient.POST("/api/v1/prescriptions", {
      body: {
        visit_id: visitId,
        items: [
          {
            medicine_id: selectedMedId,
            medicine_name: medSearch.trim(),
            dose: dose.trim(),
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
    pushToast({
      title: t("rxIssued"),
      description: data.prescription_code,
      variant: "success"
    });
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
                  }}
                  className="flex w-full justify-between rounded px-2 py-1.5 text-left hover:bg-muted"
                >
                  <span>{s.medicine.name}</span>
                  <span className="font-mono text-muted-foreground">
                    {s.total_available}
                  </span>
                </button>
              ))}
            </div>
          )}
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
        <div className="mt-3 rounded-lg border border-border bg-muted/30 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-mono font-bold text-primary">
              {issued.prescription_code} (v{issued.version})
            </span>
            <StatusBadge label={issued.status} tone="info" />
          </div>
          {(issued.safety_warnings ?? []).map((w, i) => (
            <p key={i} className="mt-1 font-medium text-destructive">
              {String(w.type)}: {String(w.detail)}
            </p>
          ))}
        </div>
      )}
    </section>
  );
}
