"use client";

import { AlertTriangle, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type MedicineStockSummary = components["schemas"]["MedicineStockSummary"];
type PrescriptionRead = components["schemas"]["PrescriptionRead"];

export function PrescriptionBuilder({
  visitId,
  onPrescriptionChange
}: {
  visitId: string;
  onPrescriptionChange?: (rx: PrescriptionRead) => void;
}) {
  const t = useTranslations("pharmacy");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteRx = hasPermission("prescriptions:write");

  const [catalog, setCatalog] = useState<MedicineStockSummary[]>([]);
  const [medSearch, setMedSearch] = useState("");
  const [genericName, setGenericName] = useState("");
  const [selectedMedId, setSelectedMedId] = useState<string | null>(null);
  const [dose, setDose] = useState("500mg");
  const [dailyDoseMg, setDailyDoseMg] = useState("");
  const [freq, setFreq] = useState("BD");
  const [days, setDays] = useState(5);
  const [qty, setQty] = useState(10);
  const [submitting, setSubmitting] = useState(false);

  const [issued, setIssued] = useState<PrescriptionRead | null>(null);
  const [overrideReason, setOverrideReason] = useState("");
  const [overriding, setOverriding] = useState(false);
  const [approvingItemId, setApprovingItemId] = useState<string | null>(null);

  // Revise Rx modal state
  const [reviseOpen, setReviseOpen] = useState(false);
  const [reviseMedName, setReviseMedName] = useState("");
  const [reviseMedId, setReviseMedId] = useState<string | null>(null);
  const [reviseGeneric, setReviseGeneric] = useState("");
  const [reviseDose, setReviseDose] = useState("");
  const [reviseDailyDoseMg, setReviseDailyDoseMg] = useState("");
  const [reviseFreq, setReviseFreq] = useState("");
  const [reviseDays, setReviseDays] = useState(5);
  const [reviseQty, setReviseQty] = useState(10);
  const [reviseReason, setReviseReason] = useState("");
  const [revising, setRevising] = useState(false);

  useEffect(() => {
    const load = async () => {
      const { data, error } = await apiClient.GET("/api/v1/inventory/stock");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setCatalog(data ?? []);
    };
    void load();
  }, [pushToast, tCommon]);

  const suggestions = catalog.filter(
    (c) =>
      medSearch.trim() &&
      (c.medicine.name.toLowerCase().includes(medSearch.toLowerCase()) ||
        c.medicine.generic_name.toLowerCase().includes(medSearch.toLowerCase()))
  );

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteRx || !visitId || !medSearch.trim() || submitting) return;
    setSubmitting(true);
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
    setSubmitting(false);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setIssued(data);
    setOverrideReason("");
    onPrescriptionChange?.(data);
    pushToast({
      title: t("rxIssued"),
      description: data.prescription_code,
      variant: "success"
    });
  };

  const handleOverrideSafety = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteRx || !issued || !overrideReason.trim() || overriding) return;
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
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setIssued(data);
    setOverrideReason("");
    onPrescriptionChange?.(data);
    pushToast({ title: t("overrideSuccess"), variant: "success" });
  };

  const handleApproveSubstitute = async (rxId: string, itemId: string) => {
    if (!canWriteRx || approvingItemId) return;
    setApprovingItemId(itemId);
    const { data, error } = await apiClient.POST(
      "/api/v1/prescriptions/{prescription_id}/items/{item_id}/approve-substitute",
      {
        params: { path: { prescription_id: rxId, item_id: itemId } }
      }
    );
    setApprovingItemId(null);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setIssued(data);
    onPrescriptionChange?.(data);
    pushToast({ title: t("subApprovedToast"), variant: "success" });
  };

  const openReviseModal = () => {
    if (!issued) return;
    const first = (issued.items ?? [])[0];
    setReviseMedId(first?.medicine_id ?? null);
    setReviseMedName(first?.medicine_name ?? medSearch.trim());
    setReviseGeneric(first?.generic_name ?? "");
    setReviseDose(first?.dose ?? dose);
    setReviseDailyDoseMg(
      first?.daily_dose_mg !== null && first?.daily_dose_mg !== undefined
        ? String(first.daily_dose_mg)
        : ""
    );
    setReviseFreq(first?.frequency ?? freq);
    setReviseDays(first?.duration_days ?? days);
    setReviseQty(first?.quantity_prescribed ?? qty);
    setReviseReason(issued.notes ?? "");
    setReviseOpen(true);
  };

  const handleReviseSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteRx || !issued || !reviseMedName.trim() || revising) return;
    setRevising(true);
    const parsedDailyDose = reviseDailyDoseMg.trim()
      ? Number(reviseDailyDoseMg)
      : null;
    const { data, error } = await apiClient.POST(
      "/api/v1/prescriptions/{prescription_id}/revise",
      {
        params: { path: { prescription_id: issued.id } },
        body: {
          notes: reviseReason.trim() || null,
          items: [
            {
              medicine_id: reviseMedId,
              medicine_name: reviseMedName.trim(),
              generic_name: reviseGeneric.trim() || null,
              dose: reviseDose.trim(),
              daily_dose_mg:
                parsedDailyDose !== null && !Number.isNaN(parsedDailyDose)
                  ? parsedDailyDose
                  : null,
              frequency: reviseFreq.trim(),
              duration_days: Number(reviseDays),
              quantity_prescribed: Number(reviseQty)
            }
          ]
        }
      }
    );
    setRevising(false);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setIssued(data);
    setReviseOpen(false);
    onPrescriptionChange?.(data);
    pushToast({ title: t("rxRevisedToast"), variant: "success" });
  };

  if (!canWriteRx) {
    return null;
  }

  return (
    <section className="rounded-lg border border-border bg-card p-5 shadow-subtle">
      <h3 className="text-base font-semibold text-foreground">
        {t("rxBuilderTitle")}
      </h3>
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="mt-3 grid gap-3 sm:grid-cols-2"
      >
        <FormField
          id="rxMed"
          label={t("medName")}
          className="min-w-0 sm:col-span-2"
          required
        >
          <Input
            id="rxMed"
            required
            value={medSearch}
            onChange={(e) => {
              setMedSearch(e.target.value);
              setSelectedMedId(null);
            }}
          />
          {suggestions.length > 0 && !selectedMedId && (
            <div className="mt-1 max-h-40 overflow-y-auto rounded-md border border-border bg-card p-1 text-xs shadow-medium">
              {suggestions.slice(0, 6).map((s) => (
                <Button
                  key={s.medicine.id}
                  type="button"
                  variant="ghost"
                  size="sm"
                  fullWidth
                  onClick={() => {
                    setMedSearch(s.medicine.name);
                    setSelectedMedId(s.medicine.id);
                    setGenericName(s.medicine.generic_name ?? "");
                  }}
                  className="justify-between text-left"
                >
                  <span className="truncate">
                    {s.medicine.name} ({s.medicine.generic_name})
                  </span>
                  <span className="font-mono text-muted-foreground">
                    {s.total_available}
                  </span>
                </Button>
              ))}
            </div>
          )}
        </FormField>
        <FormField id="rxGenericName" label={t("genericNameLabel")} className="min-w-0">
          <Input
            id="rxGenericName"
            value={genericName}
            onChange={(e) => setGenericName(e.target.value)}
          />
        </FormField>
        <FormField id="rxDailyDoseMg" label={t("dailyDoseMgLabel")} className="min-w-0">
          <Input
            id="rxDailyDoseMg"
            type="number"
            min={0}
            step="any"
            value={dailyDoseMg}
            onChange={(e) => setDailyDoseMg(e.target.value)}
          />
        </FormField>
        <FormField id="rxDose" label={t("dose")} required className="min-w-0">
          <Input
            id="rxDose"
            required
            value={dose}
            onChange={(e) => setDose(e.target.value)}
          />
        </FormField>
        <FormField id="rxFreq" label={t("frequency")} required className="min-w-0">
          <Input
            id="rxFreq"
            required
            value={freq}
            onChange={(e) => setFreq(e.target.value)}
          />
        </FormField>
        <FormField id="rxDays" label={t("days")} className="min-w-0">
          <Input
            id="rxDays"
            type="number"
            min={1}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          />
        </FormField>
        <FormField id="rxQty" label={t("quantity")} className="min-w-0">
          <Input
            id="rxQty"
            type="number"
            min={1}
            value={qty}
            onChange={(e) => setQty(Number(e.target.value))}
          />
        </FormField>
        <div className="sm:col-span-2">
          <Button
            type="submit"
            loading={submitting}
            disabled={!visitId || !medSearch.trim()}
          >
            {t("createRxBtn")}
          </Button>
        </div>
      </form>

      {issued && (
        <div className="mt-4 space-y-3 rounded-lg border border-border bg-surface-subtle p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono font-bold text-primary">
              {issued.prescription_code} (v{issued.version})
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {issued.safety_override_by && (
                <StatusBadge label={t("overriddenBadge")} tone="warning" />
              )}
              <StatusBadge label={issued.status} tone="info" />
              {issued.status !== "superseded" && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={openReviseModal}
                >
                  {t("reviseRxBtn")}
                </Button>
              )}
            </div>
          </div>

          {(issued.items ?? []).length > 0 && (
            <ul className="space-y-1.5">
              {(issued.items ?? []).map((it) => (
                <li
                  key={it.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-2.5 py-2"
                >
                  <span>
                    {it.medicine_name} · {it.dose} · {it.frequency} (
                    {it.quantity_dispensed}/{it.quantity_prescribed})
                  </span>
                  {it.substitute_proposed && !it.substitute_approved_by && (
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge label={it.substitute_proposed} tone="warning" />
                      <Button
                        size="sm"
                        variant="warning"
                        loading={approvingItemId === it.id}
                        disabled={Boolean(approvingItemId)}
                        onClick={() => void handleApproveSubstitute(issued.id, it.id)}
                      >
                        {t("approveSubBtn")}
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}

          {issued.safety_override_by && issued.safety_override_reason && (
            <div className="flex items-start gap-2 rounded-lg border border-status-warning-border bg-status-warning-bg p-2.5 text-status-warning-fg">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">{t("overriddenBadge")}</p>
                <p>{issued.safety_override_reason}</p>
              </div>
            </div>
          )}

          {(issued.safety_warnings ?? []).map((w, i) => (
            <p key={i} className="font-medium text-status-danger-fg">
              {String(w.type)}: {String(w.detail)}
            </p>
          ))}

          {issued.has_blocking_alert && !issued.safety_override_by && (
            <form
              onSubmit={(e) => void handleOverrideSafety(e)}
              className="space-y-3 rounded-lg border-2 border-status-danger-border bg-status-danger-bg p-3 text-status-danger-fg"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <div>
                  <p className="font-bold">{t("blockingAlertTitle")}</p>
                  <p className="mt-0.5">{t("blockingAlertDesc")}</p>
                </div>
              </div>
              <FormField id="rxOverrideReason" label={t("overrideReasonLabel")} required>
                <Input
                  id="rxOverrideReason"
                  required
                  error
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                />
              </FormField>
              <Button
                type="submit"
                variant="danger"
                loading={overriding}
                disabled={!overrideReason.trim()}
              >
                {t("overrideSafetyBtn")}
              </Button>
            </form>
          )}
        </div>
      )}

      <Modal
        open={reviseOpen}
        onClose={() => setReviseOpen(false)}
        title={t("reviseRxBtn")}
      >
        <form onSubmit={(e) => void handleReviseSubmit(e)} className="grid gap-3 sm:grid-cols-2">
          <FormField id="revMedName" label={t("medName")} required className="sm:col-span-2">
            <Input
              id="revMedName"
              required
              value={reviseMedName}
              onChange={(e) => {
                setReviseMedName(e.target.value);
                setReviseMedId(null);
              }}
            />
          </FormField>
          <FormField id="revGeneric" label={t("genericNameLabel")}>
            <Input
              id="revGeneric"
              value={reviseGeneric}
              onChange={(e) => setReviseGeneric(e.target.value)}
            />
          </FormField>
          <FormField id="revDailyDose" label={t("dailyDoseMgLabel")}>
            <Input
              id="revDailyDose"
              type="number"
              min={0}
              step="any"
              value={reviseDailyDoseMg}
              onChange={(e) => setReviseDailyDoseMg(e.target.value)}
            />
          </FormField>
          <FormField id="revDose" label={t("dose")} required>
            <Input
              id="revDose"
              required
              value={reviseDose}
              onChange={(e) => setReviseDose(e.target.value)}
            />
          </FormField>
          <FormField id="revFreq" label={t("frequency")} required>
            <Input
              id="revFreq"
              required
              value={reviseFreq}
              onChange={(e) => setReviseFreq(e.target.value)}
            />
          </FormField>
          <FormField id="revDays" label={t("days")}>
            <Input
              id="revDays"
              type="number"
              min={1}
              value={reviseDays}
              onChange={(e) => setReviseDays(Number(e.target.value))}
            />
          </FormField>
          <FormField id="revQty" label={t("quantity")}>
            <Input
              id="revQty"
              type="number"
              min={1}
              value={reviseQty}
              onChange={(e) => setReviseQty(Number(e.target.value))}
            />
          </FormField>
          <FormField id="revReason" label={t("reviseRxReason")} className="sm:col-span-2">
            <Input
              id="revReason"
              value={reviseReason}
              onChange={(e) => setReviseReason(e.target.value)}
            />
          </FormField>
          <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
            <Button variant="outline" onClick={() => setReviseOpen(false)}>
              {tCommon("cancel")}
            </Button>
            <Button type="submit" loading={revising} disabled={!reviseMedName.trim()}>
              {tCommon("save")}
            </Button>
          </div>
        </form>
      </Modal>
    </section>
  );
}
