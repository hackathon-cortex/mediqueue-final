"use client";

import { AlertTriangle, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type PrescriptionRead = components["schemas"]["PrescriptionRead"];
type MedicineStockSummary = components["schemas"]["MedicineStockSummary"];
type PurchaseOrderRead = components["schemas"]["PurchaseOrderRead"];

export function PharmacyConsole() {
  const t = useTranslations("pharmacy");
  const tMod = useTranslations("modules.pharmacy");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { pushToast } = useToast();

  const [query, setQuery] = useState("");
  const [worklist, setWorklist] = useState<PrescriptionRead[]>([]);
  const [stock, setStock] = useState<MedicineStockSummary[]>([]);
  const [pos, setPos] = useState<PurchaseOrderRead[]>([]);
  const [loading, setLoading] = useState(true);

  // Add Medicine form
  const [medCode, setMedCode] = useState("");
  const [medName, setMedName] = useState("");
  const [medGeneric, setMedGeneric] = useState("");
  const [medPrice, setMedPrice] = useState("15.00");
  const [medReorder, setMedReorder] = useState(10);

  // PO + GRN forms
  const [supplier, setSupplier] = useState("");
  const [poMedId, setPoMedId] = useState("");
  const [poQty, setPoQty] = useState(20);
  const [poCost, setPoCost] = useState("8.00");
  const [batchNo, setBatchNo] = useState("B-001");
  const [expiryDate, setExpiryDate] = useState(() => {
    const d = new Date();
    d.setMonth(d.getMonth() + 6);
    return d.toISOString().slice(0, 10);
  });

  const loadAll = useCallback(async (qStr?: string) => {
    setLoading(true);
    const [wlRes, stRes, poRes] = await Promise.all([
      apiClient.GET("/api/v1/pharmacy/worklist", {
        params: { query: qStr?.trim() ? { q: qStr.trim() } : {} }
      }),
      apiClient.GET("/api/v1/inventory/stock"),
      apiClient.GET("/api/v1/inventory/purchase-orders")
    ]);
    setWorklist(wlRes.data ?? []);
    const stockRows = stRes.data ?? [];
    setStock(stockRows);
    if (stockRows.length > 0 && !poMedId) {
      setPoMedId(stockRows[0].medicine.id);
    }
    setPos(poRes.data ?? []);
    setLoading(false);
  }, [poMedId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleDispenseAll = async (rx: PrescriptionRead) => {
    if (rx.has_blocking_alert && !rx.safety_override_by) return;
    const lines = (rx.items ?? [])
      .filter((it) => it.quantity_dispensed < it.quantity_prescribed)
      .map((it) => ({
        item_id: it.id,
        quantity: it.quantity_prescribed - it.quantity_dispensed,
        mark_outside_purchase: false
      }));
    if (lines.length === 0) return;

    const { data, error } = await apiClient.POST("/api/v1/prescriptions/{prescription_id}/dispense", {
      params: { path: { prescription_id: rx.id } },
      body: { lines }
    });
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({
      title: t("dispenseSuccess"),
      description: `INR ${data.billed_amount}`,
      variant: "success"
    });
    void loadAll(query);
  };

  const handleAddMedicine = async (e: FormEvent) => {
    e.preventDefault();
    const { data, error } = await apiClient.POST("/api/v1/inventory/medicines", {
      body: {
        code: medCode.trim().toUpperCase(),
        name: medName.trim(),
        generic_name: medGeneric.trim(),
        category: "tablet",
        unit_price: medPrice,
        tax_percent: "5.00",
        reorder_level: Number(medReorder),
        allergen_tags: []
      }
    });
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setMedCode("");
    setMedName("");
    setMedGeneric("");
    setPoMedId(data.id);
    void loadAll(query);
  };

  const handleCreatePo = async (e: FormEvent) => {
    e.preventDefault();
    if (!poMedId) return;
    const { error } = await apiClient.POST("/api/v1/inventory/purchase-orders", {
      body: {
        supplier_name: supplier.trim(),
        items: [{ medicine_id: poMedId, quantity: Number(poQty), unit_cost: poCost }]
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setSupplier("");
    void loadAll(query);
  };

  const handleReceivePo = async (po: PurchaseOrderRead) => {
    const firstItem = po.items_json[0] as Record<string, unknown> | undefined;
    const medId = String(firstItem?.medicine_id ?? poMedId);
    const qty = Number(firstItem?.quantity ?? poQty);
    const cost = String(firstItem?.unit_cost ?? poCost);
    const { error } = await apiClient.POST("/api/v1/inventory/purchase-orders/{po_id}/receive", {
      params: { path: { po_id: po.id } },
      body: {
        items: [
          {
            medicine_id: medId,
            batch_number: batchNo,
            expiry_date: expiryDate,
            quantity: qty,
            cost_price: cost
          }
        ]
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    void loadAll(query);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <button
            type="button"
            onClick={() => void loadAll(query)}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{tCommon("refresh")}</span>
          </button>
        }
      />

      {/* Worklist */}
      <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold">{t("worklistTitle")}</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadAll(query);
            }}
            className="flex gap-2"
          >
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("searchPlaceholder")}
                className="min-h-[40px] rounded-lg border border-input bg-background pl-9 pr-3 text-xs"
              />
            </div>
            <button
              type="submit"
              className="min-h-[40px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold"
            >
              {tCommon("search")}
            </button>
          </form>
        </div>

        {loading ? (
          <p className="mt-4 text-sm text-muted-foreground">{tCommon("loading")}</p>
        ) : worklist.length === 0 ? (
          <p className="mt-4 text-sm text-muted-foreground">{tCommon("noData")}</p>
        ) : (
          <div className="mt-4 space-y-3">
            {worklist.map((rx) => {
              const isBlocked = Boolean(rx.has_blocking_alert && !rx.safety_override_by);
              return (
                <div key={rx.id} className="rounded-lg border border-border p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-bold text-primary">
                        {rx.prescription_code}
                      </span>
                      <span className="font-mono text-muted-foreground">
                        {rx.patient_code}
                      </span>
                      <StatusBadge label={tStatus(rx.status)} tone="warning" />
                      {rx.safety_override_by && (
                        <StatusBadge label={t("overriddenBadge")} tone="warning" />
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={isBlocked}
                      onClick={() => void handleDispenseAll(rx)}
                      className="min-h-[38px] rounded-lg bg-primary px-3 font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {t("dispenseBtn")}
                    </button>
                  </div>
                  {isBlocked && (
                    <div className="mt-2 flex items-start gap-2 rounded-lg border-2 border-red-500 bg-red-50 p-2.5 text-red-950">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                      <div>
                        <p className="font-bold text-red-800">{t("blockingAlertTitle")}</p>
                        <p className="mt-0.5 text-red-700">{t("dispenseBlockedHint")}</p>
                      </div>
                    </div>
                  )}
                  {rx.safety_override_by && rx.safety_override_reason && (
                    <div className="mt-2 flex items-start gap-2 rounded border border-amber-300 bg-amber-50 p-2 text-amber-950">
                      <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
                      <div>
                        <span className="font-semibold">{t("overriddenBadge")}: </span>
                        <span>{rx.safety_override_reason}</span>
                      </div>
                    </div>
                  )}
                  {rx.safety_warnings && rx.safety_warnings.length > 0 && (
                    <div className="mt-2 rounded border border-destructive/40 bg-red-50 p-2 text-destructive">
                      <p className="font-semibold">{t("safetyWarnings")}</p>
                      {rx.safety_warnings.map((w, i) => (
                        <p key={i}>
                          {String(w.type)}: {String(w.detail)}
                        </p>
                      ))}
                    </div>
                  )}
                  <ul className="mt-2 space-y-1">
                    {(rx.items ?? []).map((it) => (
                      <li key={it.id} className="flex justify-between">
                        <span>
                          {it.medicine_name} · {it.dose} · {it.frequency}
                        </span>
                        <span className="font-mono">
                          {it.quantity_dispensed}/{it.quantity_prescribed}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Stock + PO/GRN */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm">
          <h2 className="text-base font-semibold">{t("stockTitle")}</h2>
          <div className="space-y-2">
            {stock.map((s) => (
              <div key={s.medicine.id} className="rounded-lg border border-border p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    {s.medicine.name} ({s.medicine.code})
                  </span>
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono font-bold">{s.total_available}</span>
                    {s.low_stock && <StatusBadge label={t("lowStock")} tone="danger" />}
                    {s.near_expiry_batches.length > 0 && (
                      <StatusBadge label={t("nearExpiry")} tone="warning" />
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>

          <form onSubmit={handleAddMedicine} className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2">
            <h3 className="sm:col-span-2 text-sm font-semibold">{t("addMedTitle")}</h3>
            <FormField id="medCode" label={t("medCode")} required>
              <input
                id="medCode"
                required
                value={medCode}
                onChange={(e) => setMedCode(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="medName" label={t("medName")} required>
              <input
                id="medName"
                required
                value={medName}
                onChange={(e) => setMedName(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="medGen" label={t("genericName")} required>
              <input
                id="medGen"
                required
                value={medGeneric}
                onChange={(e) => setMedGeneric(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="medPrice" label={t("price")} required>
              <input
                id="medPrice"
                type="number"
                step="0.01"
                required
                value={medPrice}
                onChange={(e) => setMedPrice(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="medReorder" label={t("reorderLevel")}>
              <input
                id="medReorder"
                type="number"
                value={medReorder}
                onChange={(e) => setMedReorder(Number(e.target.value))}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <div className="flex items-end">
              <button
                type="submit"
                className="min-h-[40px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground"
              >
                {t("addMedBtn")}
              </button>
            </div>
          </form>
        </section>

        <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm">
          <h2 className="text-base font-semibold">{t("poTitle")}</h2>
          <form onSubmit={handleCreatePo} className="grid gap-3 sm:grid-cols-2">
            <FormField id="poSup" label={t("supplier")} required>
              <input
                id="poSup"
                required
                value={supplier}
                onChange={(e) => setSupplier(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="poMed" label={t("medName")}>
              <select
                id="poMed"
                value={poMedId}
                onChange={(e) => setPoMedId(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              >
                {stock.map((s) => (
                  <option key={s.medicine.id} value={s.medicine.id}>
                    {s.medicine.name}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField id="poQty" label={t("quantity")}>
              <input
                id="poQty"
                type="number"
                min={1}
                value={poQty}
                onChange={(e) => setPoQty(Number(e.target.value))}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="poCost" label={t("unitCost")}>
              <input
                id="poCost"
                type="number"
                step="0.01"
                value={poCost}
                onChange={(e) => setPoCost(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="batchNo" label={t("batchNumber")}>
              <input
                id="batchNo"
                value={batchNo}
                onChange={(e) => setBatchNo(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <FormField id="expDate" label={t("expiryDate")}>
              <input
                id="expDate"
                type="date"
                value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)}
                className="min-h-[40px] w-full rounded-lg border border-input bg-background px-3 text-xs"
              />
            </FormField>
            <div className="sm:col-span-2">
              <button
                type="submit"
                disabled={!poMedId}
                className="min-h-[40px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground disabled:opacity-50"
              >
                {t("createPoBtn")}
              </button>
            </div>
          </form>

          <div className="space-y-2 border-t border-border pt-3">
            {pos.map((po) => (
              <div
                key={po.id}
                className="flex items-center justify-between rounded border border-border p-2.5 text-xs"
              >
                <span>
                  <strong>{po.po_number}</strong> · {po.supplier_name}
                </span>
                <div className="flex items-center gap-2">
                  <StatusBadge
                    label={tStatus(po.status)}
                    tone={po.status === "received" ? "success" : "info"}
                  />
                  {po.status === "ordered" && (
                    <button
                      type="button"
                      onClick={() => void handleReceivePo(po)}
                      className="rounded bg-secondary px-2.5 py-1 font-semibold"
                    >
                      {t("receiveBtn")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
