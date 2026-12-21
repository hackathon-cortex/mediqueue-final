"use client";

import {
  AlertTriangle,
  Package,
  RefreshCw,
  Search,
  ShieldCheck
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent
} from "react";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type PrescriptionRead = components["schemas"]["PrescriptionRead"];
type PrescriptionItemRead = components["schemas"]["PrescriptionItemRead"];
type MedicineStockSummary = components["schemas"]["MedicineStockSummary"];
type PurchaseOrderRead = components["schemas"]["PurchaseOrderRead"];
type StockBatchRead = components["schemas"]["StockBatchRead"];
type BedRead = components["schemas"]["BedRead"];

interface FlatBatchOption {
  batch: StockBatchRead;
  medicineName: string;
  medicineCode: string;
}

function rxStatusTone(status: string): StatusTone {
  if (status === "fully_dispensed") return "success";
  if (status === "superseded") return "neutral";
  if (status === "partially_dispensed") return "info";
  return "warning";
}

export function PharmacyConsole() {
  const t = useTranslations("pharmacy");
  const tMod = useTranslations("modules.pharmacy");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const tBilling = useTranslations("billing");
  const tClinical = useTranslations("clinical");
  const tRec = useTranslations("reception");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canDispense = hasPermission("pharmacy:dispense");
  const canManageInventory = hasPermission("pharmacy:inventory");
  const canWriteRx = hasPermission("prescriptions:write");
  const canReadBeds = hasPermission("beds:read");

  const [query, setQuery] = useState("");
  const [worklist, setWorklist] = useState<PrescriptionRead[]>([]);
  const [stock, setStock] = useState<MedicineStockSummary[]>([]);
  const [pos, setPos] = useState<PurchaseOrderRead[]>([]);
  const [beds, setBeds] = useState<BedRead[]>([]);
  const [loading, setLoading] = useState(true);

  // Action loading states (double-submit guards)
  const [dispensingRxId, setDispensingRxId] = useState<string | null>(null);
  const [outsideItemId, setOutsideItemId] = useState<string | null>(null);
  const [approvingItemId, setApprovingItemId] = useState<string | null>(null);
  const [overridingRxId, setOverridingRxId] = useState<string | null>(null);
  const [overrideReasons, setOverrideReasons] = useState<Record<string, string>>({});

  // Propose substitute modal state
  const [subTarget, setSubTarget] = useState<{
    rxId: string;
    item: PrescriptionItemRead;
  } | null>(null);
  const [subName, setSubName] = useState("");
  const [proposingSub, setProposingSub] = useState(false);

  // Revise Rx modal state
  const [reviseTarget, setReviseTarget] = useState<PrescriptionRead | null>(null);
  const [reviseMedId, setReviseMedId] = useState<string | null>(null);
  const [reviseMedName, setReviseMedName] = useState("");
  const [reviseGeneric, setReviseGeneric] = useState("");
  const [reviseDose, setReviseDose] = useState("500mg");
  const [reviseDailyDoseMg, setReviseDailyDoseMg] = useState("");
  const [reviseFreq, setReviseFreq] = useState("BD");
  const [reviseDays, setReviseDays] = useState(5);
  const [reviseQty, setReviseQty] = useState(10);
  const [reviseReason, setReviseReason] = useState("");
  const [revisingRx, setRevisingRx] = useState(false);

  // Walk-In Counter Sale state
  const [walkInMedId, setWalkInMedId] = useState("");
  const [walkInQty, setWalkInQty] = useState(1);
  const [walkInMode, setWalkInMode] = useState<"cash" | "card" | "upi_qr">("cash");
  const [submittingWalkIn, setSubmittingWalkIn] = useState(false);

  // Ward Order state (prescriptions:write)
  const [wardVisitId, setWardVisitId] = useState("");
  const [wardMedId, setWardMedId] = useState("");
  const [wardDose, setWardDose] = useState("500mg");
  const [wardFreq, setWardFreq] = useState("BD");
  const [wardBedId, setWardBedId] = useState("");
  const [creatingWardOrder, setCreatingWardOrder] = useState(false);

  // Stock Return / Write-Off state
  const [adjustBatchId, setAdjustBatchId] = useState("");
  const [adjustQty, setAdjustQty] = useState(1);
  const [adjustReason, setAdjustReason] = useState("");
  const [adjustingType, setAdjustingType] = useState<"return" | "write_off" | null>(
    null
  );

  // Add Medicine form
  const [medCode, setMedCode] = useState("");
  const [medName, setMedName] = useState("");
  const [medGeneric, setMedGeneric] = useState("");
  const [medPrice, setMedPrice] = useState("15.00");
  const [medReorder, setMedReorder] = useState(10);
  const [addingMed, setAddingMed] = useState(false);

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
  const [creatingPo, setCreatingPo] = useState(false);
  const [receivingPoId, setReceivingPoId] = useState<string | null>(null);

  const flatBatches = useMemo<FlatBatchOption[]>(() => {
    const rows: FlatBatchOption[] = [];
    for (const s of stock) {
      for (const batch of s.batches ?? []) {
        rows.push({
          batch,
          medicineName: s.medicine.name,
          medicineCode: s.medicine.code
        });
      }
    }
    return rows;
  }, [stock]);

  const worklistVisits = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{ visitId: string; label: string }> = [];
    for (const rx of worklist) {
      if (!seen.has(rx.visit_id)) {
        seen.add(rx.visit_id);
        list.push({
          visitId: rx.visit_id,
          label: `${rx.prescription_code} · ${rx.patient_code}`
        });
      }
    }
    return list;
  }, [worklist]);

  const loadAll = useCallback(
    async (qStr?: string) => {
      setLoading(true);
      try {
        const [wlRes, stRes, poRes, bedsRes] = await Promise.all([
          apiClient.GET("/api/v1/pharmacy/worklist", {
            params: { query: qStr?.trim() ? { q: qStr.trim() } : {} }
          }),
          apiClient.GET("/api/v1/inventory/stock"),
          apiClient.GET("/api/v1/inventory/purchase-orders"),
          canWriteRx && canReadBeds
            ? apiClient.GET("/api/v1/beds")
            : Promise.resolve(null)
        ]);

        const firstErr =
          wlRes.error ?? stRes.error ?? poRes.error ?? bedsRes?.error;
        if (firstErr) {
          pushToast({
            title: extractApiError(firstErr, tCommon("errorGeneric")),
            variant: "error"
          });
        }

        const wlRows = wlRes.data ?? [];
        setWorklist(wlRows);
        if (wlRows.length > 0) {
          setWardVisitId((prev) => prev || wlRows[0].visit_id);
        }

        const stockRows = stRes.data ?? [];
        setStock(stockRows);
        if (stockRows.length > 0) {
          const firstMedId = stockRows[0].medicine.id;
          setPoMedId((prev) => prev || firstMedId);
          setWalkInMedId((prev) => prev || firstMedId);
          setWardMedId((prev) => prev || firstMedId);

          const allBatchIds = stockRows.flatMap((s) =>
            (s.batches ?? []).map((b) => b.id)
          );
          if (allBatchIds.length > 0) {
            setAdjustBatchId((prev) =>
              prev && allBatchIds.includes(prev) ? prev : allBatchIds[0]
            );
          } else {
            setAdjustBatchId("");
          }
        }

        setPos(poRes.data ?? []);
        if (bedsRes?.data) {
          setBeds(bedsRes.data);
        }
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      } finally {
        setLoading(false);
      }
    },
    [canReadBeds, canWriteRx, pushToast, tCommon]
  );

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleDispenseAll = async (rx: PrescriptionRead) => {
    if (!canDispense || dispensingRxId) return;
    if (rx.has_blocking_alert && !rx.safety_override_by) return;

    const lines = (rx.items ?? [])
      .filter(
        (it) =>
          !it.outside_purchase &&
          it.quantity_dispensed < it.quantity_prescribed &&
          (!it.substitute_proposed || Boolean(it.substitute_approved_by))
      )
      .map((it) => ({
        item_id: it.id,
        quantity: it.quantity_prescribed - it.quantity_dispensed,
        mark_outside_purchase: false
      }));
    if (lines.length === 0) return;

    setDispensingRxId(rx.id);
    try {
      const { data, error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/dispense",
        {
          params: { path: { prescription_id: rx.id } },
          body: { lines }
        }
      );
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({
        title: t("dispenseSuccess"),
        description: `INR ${data.billed_amount}`,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setDispensingRxId(null);
    }
  };

  const openProposeSubModal = (rxId: string, item: PrescriptionItemRead) => {
    setSubTarget({ rxId, item });
    setSubName(item.substitute_proposed ?? "");
  };

  const handleProposeSubstitute = async (e: FormEvent) => {
    e.preventDefault();
    if (!canDispense || !subTarget || !subName.trim() || proposingSub) return;
    setProposingSub(true);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/dispense",
        {
          params: { path: { prescription_id: subTarget.rxId } },
          body: {
            lines: [
              {
                item_id: subTarget.item.id,
                quantity: 0,
                propose_substitute: subName.trim(),
                mark_outside_purchase: false
              }
            ]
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
      setSubTarget(null);
      setSubName("");
      pushToast({ title: t("subProposed"), variant: "success" });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setProposingSub(false);
    }
  };

  const handleOutsidePurchase = async (rxId: string, itemId: string) => {
    if (!canDispense || outsideItemId) return;
    setOutsideItemId(itemId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/dispense",
        {
          params: { path: { prescription_id: rxId } },
          body: {
            lines: [
              {
                item_id: itemId,
                quantity: 0,
                mark_outside_purchase: true
              }
            ]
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
      pushToast({ title: t("outsideBtn"), variant: "success" });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setOutsideItemId(null);
    }
  };

  const handleApproveSubstitute = async (rxId: string, itemId: string) => {
    if (!canWriteRx || approvingItemId) return;
    setApprovingItemId(itemId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/items/{item_id}/approve-substitute",
        {
          params: { path: { prescription_id: rxId, item_id: itemId } }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("subApprovedToast"), variant: "success" });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setApprovingItemId(null);
    }
  };

  const handleOverrideSafety = async (rxId: string) => {
    const reason = (overrideReasons[rxId] ?? "").trim();
    if (!canWriteRx || !reason || overridingRxId) return;
    setOverridingRxId(rxId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/override-safety",
        {
          params: { path: { prescription_id: rxId } },
          body: { reason }
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setOverrideReasons((prev) => ({ ...prev, [rxId]: "" }));
      pushToast({ title: t("overrideSuccess"), variant: "success" });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setOverridingRxId(null);
    }
  };

  const openReviseModal = (rx: PrescriptionRead) => {
    const first = (rx.items ?? [])[0];
    setReviseTarget(rx);
    setReviseMedId(first?.medicine_id ?? null);
    setReviseMedName(first?.medicine_name ?? "");
    setReviseGeneric(first?.generic_name ?? "");
    setReviseDose(first?.dose ?? "500mg");
    setReviseDailyDoseMg(
      first?.daily_dose_mg !== null && first?.daily_dose_mg !== undefined
        ? String(first.daily_dose_mg)
        : ""
    );
    setReviseFreq(first?.frequency ?? "BD");
    setReviseDays(first?.duration_days ?? 5);
    setReviseQty(first?.quantity_prescribed ?? 10);
    setReviseReason(rx.notes ?? "");
  };

  const handleReviseRx = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteRx || !reviseTarget || !reviseMedName.trim() || revisingRx) {
      return;
    }
    setRevisingRx(true);
    try {
      const parsedDailyDose = reviseDailyDoseMg.trim()
        ? Number(reviseDailyDoseMg)
        : null;
      const { error } = await apiClient.POST(
        "/api/v1/prescriptions/{prescription_id}/revise",
        {
          params: { path: { prescription_id: reviseTarget.id } },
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
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setReviseTarget(null);
      pushToast({ title: t("rxRevisedToast"), variant: "success" });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setRevisingRx(false);
    }
  };

  const handleWalkInSale = async (e: FormEvent) => {
    e.preventDefault();
    if (!canDispense || !walkInMedId || Number(walkInQty) < 1 || submittingWalkIn) {
      return;
    }
    setSubmittingWalkIn(true);
    try {
      const { data, error } = await apiClient.POST(
        "/api/v1/pharmacy/walk-in-sales",
        {
          body: {
            items: [{ medicine_id: walkInMedId, quantity: Number(walkInQty) }],
            payment_mode: walkInMode
          }
        }
      );
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setWalkInQty(1);
      pushToast({
        title: t("walkInSuccess"),
        description: `${data.sale_reference} · INR ${data.total_amount}`,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSubmittingWalkIn(false);
    }
  };

  const handleCreateWardOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (
      !canWriteRx ||
      !wardVisitId.trim() ||
      !wardMedId ||
      !wardDose.trim() ||
      !wardFreq.trim() ||
      creatingWardOrder
    ) {
      return;
    }
    setCreatingWardOrder(true);
    try {
      const { error } = await apiClient.POST("/api/v1/pharmacy/ward-orders", {
        body: {
          visit_id: wardVisitId.trim(),
          bed_id: wardBedId.trim() || null,
          medicine_id: wardMedId,
          dose: wardDose.trim(),
          frequency: wardFreq.trim()
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("wardOrderCreated"), variant: "success" });
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCreatingWardOrder(false);
    }
  };

  const handleStockAdjust = async (kind: "return" | "write_off") => {
    if (
      !canManageInventory ||
      !adjustBatchId ||
      Number(adjustQty) < 1 ||
      adjustReason.trim().length < 3 ||
      adjustingType
    ) {
      return;
    }
    setAdjustingType(kind);
    try {
      const path =
        kind === "return"
          ? "/api/v1/inventory/returns"
          : "/api/v1/inventory/write-offs";
      const { data, error } = await apiClient.POST(path, {
        body: {
          batch_id: adjustBatchId,
          quantity: Number(adjustQty),
          reason: adjustReason.trim()
        }
      });
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setAdjustQty(1);
      setAdjustReason("");
      pushToast({
        title: t("stockAdjustedToast"),
        description: `${data.batch_number} · ${data.quantity_available}`,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setAdjustingType(null);
    }
  };

  const handleAddMedicine = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageInventory || addingMed) return;
    setAddingMed(true);
    try {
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
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setMedCode("");
      setMedName("");
      setMedGeneric("");
      setPoMedId(data.id);
      pushToast({
        title: t("addMedTitle"),
        description: `${data.name} (${data.code})`,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setAddingMed(false);
    }
  };

  const handleCreatePo = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageInventory || !poMedId || creatingPo) return;
    setCreatingPo(true);
    try {
      const { data, error } = await apiClient.POST(
        "/api/v1/inventory/purchase-orders",
        {
          body: {
            supplier_name: supplier.trim(),
            items: [
              { medicine_id: poMedId, quantity: Number(poQty), unit_cost: poCost }
            ]
          }
        }
      );
      if (error || !data) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setSupplier("");
      pushToast({
        title: t("createPoBtn"),
        description: data.po_number,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCreatingPo(false);
    }
  };

  const handleReceivePo = async (po: PurchaseOrderRead) => {
    if (!canManageInventory || receivingPoId) return;
    const firstItem = po.items_json[0] as Record<string, unknown> | undefined;
    const medId = String(firstItem?.medicine_id ?? poMedId);
    const qty = Number(firstItem?.quantity ?? poQty);
    const cost = String(firstItem?.unit_cost ?? poCost);

    setReceivingPoId(po.id);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/inventory/purchase-orders/{po_id}/receive",
        {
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
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({
        title: t("receiveBtn"),
        description: po.po_number,
        variant: "success"
      });
      await loadAll(query);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setReceivingPoId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <Button
            variant="outline"
            size="sm"
            loading={loading}
            leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
            onClick={() => void loadAll(query)}
          >
            {tCommon("refresh")}
          </Button>
        }
      />

      {/* Prescription Worklist */}
      <section className="rounded-lg border border-border bg-card p-5 shadow-subtle">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-foreground">
            {t("worklistTitle")}
          </h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadAll(query);
            }}
            className="flex w-full flex-wrap items-center gap-2 sm:w-auto"
          >
            <div className="relative min-w-0 flex-1 sm:w-72">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-tertiary"
                aria-hidden="true"
              />
              <Input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("searchPlaceholder")}
                aria-label={t("searchPlaceholder")}
                className="pl-9"
              />
            </div>
            <Button type="submit" variant="secondary" size="sm" loading={loading}>
              {tCommon("search")}
            </Button>
          </form>
        </div>

        {loading && worklist.length === 0 ? (
          <p className="mt-4 text-sm text-tertiary">{tCommon("loading")}</p>
        ) : worklist.length === 0 ? (
          <EmptyState
            icon={<Package className="h-5 w-5" aria-hidden="true" />}
            title={tCommon("noData")}
            className="mt-4"
          />
        ) : (
          <div className="mt-4 space-y-3">
            {worklist.map((rx) => {
              const isBlocked = Boolean(
                rx.has_blocking_alert && !rx.safety_override_by
              );
              const hasDispensableLines = (rx.items ?? []).some(
                (it) =>
                  !it.outside_purchase &&
                  it.quantity_dispensed < it.quantity_prescribed &&
                  (!it.substitute_proposed || Boolean(it.substitute_approved_by))
              );
              const overrideDraft = overrideReasons[rx.id] ?? "";

              return (
                <div
                  key={rx.id}
                  className="rounded-lg border border-border bg-card p-4 text-xs shadow-subtle"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex min-w-0 flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-bold text-primary">
                        {rx.prescription_code} (v{rx.version})
                      </span>
                      <span className="font-mono text-tertiary">
                        {tRec("patientCode")}: {rx.patient_code}
                      </span>
                      <StatusBadge
                        label={tStatus(rx.status)}
                        tone={rxStatusTone(rx.status)}
                      />
                      {rx.safety_override_by && (
                        <StatusBadge
                          label={t("overriddenBadge")}
                          tone="warning"
                        />
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {canWriteRx &&
                        rx.status !== "superseded" &&
                        rx.status !== "fully_dispensed" && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={revisingRx}
                            onClick={() => openReviseModal(rx)}
                          >
                            {t("reviseRxBtn")}
                          </Button>
                        )}
                      {canDispense && (
                        <Button
                          size="sm"
                          variant="primary"
                          loading={dispensingRxId === rx.id}
                          disabled={
                            Boolean(dispensingRxId) ||
                            isBlocked ||
                            !hasDispensableLines
                          }
                          onClick={() => void handleDispenseAll(rx)}
                        >
                          {t("dispenseBtn")}
                        </Button>
                      )}
                    </div>
                  </div>

                  {isBlocked && (
                    <div className="mt-3 space-y-3 rounded-md border-2 border-status-danger-border bg-status-danger-bg p-3 text-status-danger-fg">
                      <div className="flex items-start gap-2">
                        <AlertTriangle
                          className="mt-0.5 h-4 w-4 shrink-0"
                          aria-hidden="true"
                        />
                        <div className="min-w-0">
                          <p className="font-bold">{t("blockingAlertTitle")}</p>
                          <p className="mt-0.5">{t("dispenseBlockedHint")}</p>
                        </div>
                      </div>
                      {canWriteRx && (
                        <div className="flex flex-wrap items-end gap-2 border-t border-status-danger-border pt-2.5">
                          <FormField
                            id={`override-${rx.id}`}
                            label={t("overrideReasonLabel")}
                            required
                            className="min-w-0 flex-1"
                          >
                            <Input
                              id={`override-${rx.id}`}
                              error
                              value={overrideDraft}
                              onChange={(e) =>
                                setOverrideReasons((prev) => ({
                                  ...prev,
                                  [rx.id]: e.target.value
                                }))
                              }
                            />
                          </FormField>
                          <Button
                            variant="danger"
                            size="sm"
                            loading={overridingRxId === rx.id}
                            disabled={
                              Boolean(overridingRxId) ||
                              overrideDraft.trim().length < 3
                            }
                            onClick={() => void handleOverrideSafety(rx.id)}
                          >
                            {t("overrideSafetyBtn")}
                          </Button>
                        </div>
                      )}
                    </div>
                  )}

                  {rx.safety_override_by && rx.safety_override_reason && (
                    <div className="mt-3 flex items-start gap-2 rounded-md border border-status-warning-border bg-status-warning-bg p-2.5 text-status-warning-fg">
                      <ShieldCheck
                        className="mt-0.5 h-4 w-4 shrink-0"
                        aria-hidden="true"
                      />
                      <div className="min-w-0">
                        <span className="font-semibold">
                          {t("overriddenBadge")}:{" "}
                        </span>
                        <span>{rx.safety_override_reason}</span>
                      </div>
                    </div>
                  )}

                  {rx.safety_warnings && rx.safety_warnings.length > 0 && (
                    <div className="mt-3 rounded-md border border-status-danger-border bg-status-danger-bg p-2.5 text-status-danger-fg">
                      <p className="font-semibold">{t("safetyWarnings")}</p>
                      {rx.safety_warnings.map((w, i) => (
                        <p key={i} className="mt-0.5">
                          {String(w.type)}: {String(w.detail)}
                        </p>
                      ))}
                    </div>
                  )}

                  <ul className="mt-3 space-y-2">
                    {(rx.items ?? []).map((it) => {
                      const canActOnItem =
                        canDispense &&
                        it.quantity_dispensed < it.quantity_prescribed &&
                        !it.outside_purchase;
                      return (
                        <li
                          key={it.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2"
                        >
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-medium text-foreground">
                                {it.medicine_name} · {it.dose} · {it.frequency} ·{" "}
                                {it.duration_days}d
                              </span>
                              {it.generic_name && (
                                <span className="text-tertiary">
                                  ({it.generic_name})
                                </span>
                              )}
                              <span className="font-mono font-semibold text-foreground">
                                {it.quantity_dispensed}/{it.quantity_prescribed}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              {it.outside_purchase && (
                                <Badge tone="neutral">{t("outsideBtn")}</Badge>
                              )}
                              {it.substitute_proposed && (
                                <Badge
                                  tone={
                                    it.substitute_approved_by
                                      ? "success"
                                      : "warning"
                                  }
                                >
                                  {it.substitute_proposed}
                                </Badge>
                              )}
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-2">
                            {canActOnItem && (
                              <>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={
                                    Boolean(outsideItemId) ||
                                    Boolean(dispensingRxId)
                                  }
                                  onClick={() => openProposeSubModal(rx.id, it)}
                                >
                                  {t("proposeSubBtn")}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  loading={outsideItemId === it.id}
                                  disabled={
                                    Boolean(outsideItemId) ||
                                    Boolean(dispensingRxId)
                                  }
                                  onClick={() =>
                                    void handleOutsidePurchase(rx.id, it.id)
                                  }
                                >
                                  {t("outsideBtn")}
                                </Button>
                              </>
                            )}
                            {canWriteRx &&
                              it.substitute_proposed &&
                              !it.substitute_approved_by && (
                                <Button
                                  size="sm"
                                  variant="warning"
                                  loading={approvingItemId === it.id}
                                  disabled={Boolean(approvingItemId)}
                                  onClick={() =>
                                    void handleApproveSubstitute(rx.id, it.id)
                                  }
                                >
                                  {t("approveSubBtn")}
                                </Button>
                              )}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Walk-In Counter Sale */}
      {canDispense && (
        <section className="rounded-lg border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">
            {t("walkInTitle")}
          </h2>
          <form
            onSubmit={(e) => void handleWalkInSale(e)}
            className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
          >
            <FormField
              id="walkInMed"
              label={t("medName")}
              required
              className="min-w-0"
            >
              <Select
                id="walkInMed"
                value={walkInMedId}
                onChange={(e) => setWalkInMedId(e.target.value)}
              >
                {stock.map((s) => (
                  <option key={s.medicine.id} value={s.medicine.id}>
                    {s.medicine.name} ({s.total_available})
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              id="walkInQty"
              label={t("quantity")}
              required
              className="min-w-0"
            >
              <Input
                id="walkInQty"
                type="number"
                min={1}
                required
                value={walkInQty}
                onChange={(e) => setWalkInQty(Number(e.target.value))}
              />
            </FormField>
            <FormField
              id="walkInMode"
              label={tBilling("mode")}
              required
              className="min-w-0"
            >
              <Select
                id="walkInMode"
                value={walkInMode}
                onChange={(e) =>
                  setWalkInMode(e.target.value as "cash" | "card" | "upi_qr")
                }
              >
                <option value="cash">{tBilling("modeCash")}</option>
                <option value="card">{tBilling("modeCard")}</option>
                <option value="upi_qr">{tBilling("modeUpiQr")}</option>
              </Select>
            </FormField>
            <div className="flex min-w-0 items-end">
              <Button
                type="submit"
                fullWidth
                loading={submittingWalkIn}
                disabled={
                  submittingWalkIn || !walkInMedId || Number(walkInQty) < 1
                }
              >
                {t("walkInSubmitBtn")}
              </Button>
            </div>
          </form>
        </section>
      )}

      {/* Ward Medication Order (for users with prescriptions:write) */}
      {canWriteRx && (
        <section className="rounded-lg border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">
            {tClinical("wardOrderTitle")}
          </h2>
          <form
            onSubmit={(e) => void handleCreateWardOrder(e)}
            className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3"
          >
            <FormField
              id="wardVisitId"
              label={tClinical("visitSummary")}
              required
              className="min-w-0"
            >
              {worklistVisits.length > 0 ? (
                <Select
                  id="wardVisitId"
                  value={wardVisitId}
                  onChange={(e) => setWardVisitId(e.target.value)}
                >
                  {worklistVisits.map((v) => (
                    <option key={v.visitId} value={v.visitId}>
                      {v.label}
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  id="wardVisitId"
                  required
                  value={wardVisitId}
                  onChange={(e) => setWardVisitId(e.target.value)}
                />
              )}
            </FormField>
            <FormField
              id="wardMedId"
              label={tClinical("wardOrderMedicine")}
              required
              className="min-w-0"
            >
              <Select
                id="wardMedId"
                value={wardMedId}
                onChange={(e) => setWardMedId(e.target.value)}
              >
                {stock.map((s) => (
                  <option key={s.medicine.id} value={s.medicine.id}>
                    {s.medicine.name} ({s.total_available})
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              id="wardBedId"
              label={tClinical("wardOrderBed")}
              className="min-w-0"
            >
              {canReadBeds && beds.length > 0 ? (
                <Select
                  id="wardBedId"
                  value={wardBedId}
                  onChange={(e) => setWardBedId(e.target.value)}
                >
                  <option value="">—</option>
                  {beds.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.bed_code} ({b.ward_name})
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  id="wardBedId"
                  value={wardBedId}
                  onChange={(e) => setWardBedId(e.target.value)}
                />
              )}
            </FormField>
            <FormField
              id="wardDose"
              label={tClinical("wardOrderDose")}
              required
              className="min-w-0"
            >
              <Input
                id="wardDose"
                required
                value={wardDose}
                onChange={(e) => setWardDose(e.target.value)}
              />
            </FormField>
            <FormField
              id="wardFreq"
              label={tClinical("wardOrderFreq")}
              required
              className="min-w-0"
            >
              <Input
                id="wardFreq"
                required
                value={wardFreq}
                onChange={(e) => setWardFreq(e.target.value)}
              />
            </FormField>
            <div className="flex min-w-0 items-end">
              <Button
                type="submit"
                fullWidth
                loading={creatingWardOrder}
                disabled={
                  creatingWardOrder ||
                  !wardVisitId.trim() ||
                  !wardMedId ||
                  !wardDose.trim() ||
                  !wardFreq.trim()
                }
              >
                {t("wardOrderBtn")}
              </Button>
            </div>
          </form>
        </section>
      )}

      {/* Stock + Adjustments + Add Medicine + PO/GRN */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="min-w-0 space-y-5 rounded-lg border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">
            {t("stockTitle")}
          </h2>

          {!loading && stock.length === 0 ? (
            <EmptyState title={tCommon("noData")} />
          ) : (
            <div className="space-y-2.5">
              {stock.map((s) => {
                const nearIds = new Set(
                  (s.near_expiry_batches ?? []).map((b) => b.id)
                );
                return (
                  <div
                    key={s.medicine.id}
                    className="rounded-lg border border-border bg-surface-subtle p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">
                        {s.medicine.name} ({s.medicine.code})
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono font-bold text-foreground">
                          {s.total_available}
                        </span>
                        {s.low_stock && (
                          <StatusBadge label={t("lowStock")} tone="danger" />
                        )}
                        {s.near_expiry_batches.length > 0 && (
                          <StatusBadge
                            label={t("nearExpiry")}
                            tone="warning"
                          />
                        )}
                      </div>
                    </div>

                    {(s.batches ?? []).length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {s.batches.map((b) => {
                          const isNear = nearIds.has(b.id);
                          const isSelected = adjustBatchId === b.id;
                          return canManageInventory ? (
                            <Button
                              key={b.id}
                              size="sm"
                              variant={
                                isSelected
                                  ? "primary"
                                  : isNear
                                    ? "warning"
                                    : "outline"
                              }
                              onClick={() => setAdjustBatchId(b.id)}
                              className="font-mono text-xs"
                            >
                              {b.batch_number} · {b.expiry_date} (
                              {b.quantity_available})
                            </Button>
                          ) : (
                            <Badge
                              key={b.id}
                              tone={isNear ? "warning" : "neutral"}
                              className="font-mono"
                            >
                              {b.batch_number} · {b.expiry_date} (
                              {b.quantity_available})
                            </Badge>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {canManageInventory && (
            <>
              <div className="space-y-3 border-t border-border pt-4">
                <h3 className="text-sm font-semibold text-foreground">
                  {t("stockAdjustTitle")}
                </h3>
                <div className="grid gap-3 sm:grid-cols-2">
                  <FormField
                    id="adjBatch"
                    label={t("batchNumber")}
                    required
                    className="min-w-0 sm:col-span-2"
                  >
                    <Select
                      id="adjBatch"
                      value={adjustBatchId}
                      onChange={(e) => setAdjustBatchId(e.target.value)}
                    >
                      {flatBatches.length === 0 && (
                        <option value="">{tCommon("noData")}</option>
                      )}
                      {flatBatches.map(({ batch, medicineName }) => (
                        <option key={batch.id} value={batch.id}>
                          {medicineName} · {batch.batch_number} (
                          {batch.expiry_date} · {batch.quantity_available})
                        </option>
                      ))}
                    </Select>
                  </FormField>
                  <FormField
                    id="adjQty"
                    label={t("quantity")}
                    required
                    className="min-w-0"
                  >
                    <Input
                      id="adjQty"
                      type="number"
                      min={1}
                      required
                      value={adjustQty}
                      onChange={(e) => setAdjustQty(Number(e.target.value))}
                    />
                  </FormField>
                  <FormField
                    id="adjReason"
                    label={t("adjustReasonLabel")}
                    required
                    className="min-w-0"
                  >
                    <Input
                      id="adjReason"
                      minLength={3}
                      required
                      value={adjustReason}
                      onChange={(e) => setAdjustReason(e.target.value)}
                    />
                  </FormField>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    loading={adjustingType === "return"}
                    disabled={
                      Boolean(adjustingType) ||
                      !adjustBatchId ||
                      Number(adjustQty) < 1 ||
                      adjustReason.trim().length < 3
                    }
                    onClick={() => void handleStockAdjust("return")}
                  >
                    {t("stockReturnBtn")}
                  </Button>
                  <Button
                    type="button"
                    variant="danger"
                    loading={adjustingType === "write_off"}
                    disabled={
                      Boolean(adjustingType) ||
                      !adjustBatchId ||
                      Number(adjustQty) < 1 ||
                      adjustReason.trim().length < 3
                    }
                    onClick={() => void handleStockAdjust("write_off")}
                  >
                    {t("stockWriteOffBtn")}
                  </Button>
                </div>
              </div>

              <form
                onSubmit={(e) => void handleAddMedicine(e)}
                className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2"
              >
                <h3 className="text-sm font-semibold text-foreground sm:col-span-2">
                  {t("addMedTitle")}
                </h3>
                <FormField
                  id="medCode"
                  label={t("medCode")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="medCode"
                    required
                    value={medCode}
                    onChange={(e) => setMedCode(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="medName"
                  label={t("medName")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="medName"
                    required
                    value={medName}
                    onChange={(e) => setMedName(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="medGen"
                  label={t("genericName")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="medGen"
                    required
                    value={medGeneric}
                    onChange={(e) => setMedGeneric(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="medPrice"
                  label={t("price")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="medPrice"
                    type="number"
                    step="0.01"
                    min={0}
                    required
                    value={medPrice}
                    onChange={(e) => setMedPrice(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="medReorder"
                  label={t("reorderLevel")}
                  className="min-w-0"
                >
                  <Input
                    id="medReorder"
                    type="number"
                    min={0}
                    value={medReorder}
                    onChange={(e) => setMedReorder(Number(e.target.value))}
                  />
                </FormField>
                <div className="flex min-w-0 items-end">
                  <Button
                    type="submit"
                    loading={addingMed}
                    disabled={
                      addingMed ||
                      !medCode.trim() ||
                      !medName.trim() ||
                      !medGeneric.trim()
                    }
                  >
                    {t("addMedBtn")}
                  </Button>
                </div>
              </form>
            </>
          )}
        </section>

        <section className="min-w-0 space-y-5 rounded-lg border border-border bg-card p-5 shadow-subtle">
          <h2 className="text-base font-semibold text-foreground">
            {t("poTitle")}
          </h2>

          {canManageInventory && (
            <form
              onSubmit={(e) => void handleCreatePo(e)}
              className="grid gap-3 sm:grid-cols-2"
            >
              <FormField
                id="poSup"
                label={t("supplier")}
                required
                className="min-w-0"
              >
                <Input
                  id="poSup"
                  required
                  value={supplier}
                  onChange={(e) => setSupplier(e.target.value)}
                />
              </FormField>
              <FormField id="poMed" label={t("medName")} className="min-w-0">
                <Select
                  id="poMed"
                  value={poMedId}
                  onChange={(e) => setPoMedId(e.target.value)}
                >
                  {stock.map((s) => (
                    <option key={s.medicine.id} value={s.medicine.id}>
                      {s.medicine.name}
                    </option>
                  ))}
                </Select>
              </FormField>
              <FormField id="poQty" label={t("quantity")} className="min-w-0">
                <Input
                  id="poQty"
                  type="number"
                  min={1}
                  value={poQty}
                  onChange={(e) => setPoQty(Number(e.target.value))}
                />
              </FormField>
              <FormField id="poCost" label={t("unitCost")} className="min-w-0">
                <Input
                  id="poCost"
                  type="number"
                  step="0.01"
                  min={0}
                  value={poCost}
                  onChange={(e) => setPoCost(e.target.value)}
                />
              </FormField>
              <FormField
                id="batchNo"
                label={t("batchNumber")}
                className="min-w-0"
              >
                <Input
                  id="batchNo"
                  value={batchNo}
                  onChange={(e) => setBatchNo(e.target.value)}
                />
              </FormField>
              <FormField
                id="expDate"
                label={t("expiryDate")}
                className="min-w-0"
              >
                <Input
                  id="expDate"
                  type="date"
                  value={expiryDate}
                  onChange={(e) => setExpiryDate(e.target.value)}
                />
              </FormField>
              <div className="sm:col-span-2">
                <Button
                  type="submit"
                  loading={creatingPo}
                  disabled={creatingPo || !poMedId || !supplier.trim()}
                >
                  {t("createPoBtn")}
                </Button>
              </div>
            </form>
          )}

          <div
            className={
              canManageInventory
                ? "space-y-2 border-t border-border pt-4"
                : "space-y-2"
            }
          >
            {!loading && pos.length === 0 ? (
              <EmptyState title={tCommon("noData")} />
            ) : (
              pos.map((po) => (
                <div
                  key={po.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle p-3 text-xs"
                >
                  <span className="min-w-0 truncate text-foreground">
                    <strong className="font-mono">{po.po_number}</strong> ·{" "}
                    {po.supplier_name}
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      label={tStatus(po.status)}
                      tone={po.status === "received" ? "success" : "info"}
                    />
                    {po.status === "ordered" && canManageInventory && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={receivingPoId === po.id}
                        disabled={Boolean(receivingPoId)}
                        onClick={() => void handleReceivePo(po)}
                      >
                        {t("receiveBtn")}
                      </Button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {/* Propose Substitute Modal */}
      <Modal
        open={Boolean(subTarget)}
        onClose={() => {
          if (!proposingSub) {
            setSubTarget(null);
            setSubName("");
          }
        }}
        title={t("proposeSubBtn")}
        description={
          subTarget
            ? `${subTarget.item.medicine_name} · ${subTarget.item.dose} · ${subTarget.item.frequency}`
            : undefined
        }
      >
        <form
          onSubmit={(e) => void handleProposeSubstitute(e)}
          className="space-y-4"
        >
          <FormField id="proposeSubName" label={t("medName")} required>
            <Input
              id="proposeSubName"
              required
              value={subName}
              onChange={(e) => setSubName(e.target.value)}
            />
          </FormField>
          {stock.length > 0 && (
            <FormField id="proposeSubPick" label={t("stockTitle")}>
              <Select
                id="proposeSubPick"
                value=""
                onChange={(e) => {
                  if (e.target.value) setSubName(e.target.value);
                }}
              >
                <option value="">—</option>
                {stock.map((s) => (
                  <option key={s.medicine.id} value={s.medicine.name}>
                    {s.medicine.name} ({s.medicine.generic_name}) ·{" "}
                    {s.total_available}
                  </option>
                ))}
              </Select>
            </FormField>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              variant="outline"
              disabled={proposingSub}
              onClick={() => {
                setSubTarget(null);
                setSubName("");
              }}
            >
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              loading={proposingSub}
              disabled={proposingSub || !subName.trim()}
            >
              {t("proposeSubBtn")}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Revise Prescription Modal */}
      <Modal
        open={Boolean(reviseTarget)}
        onClose={() => {
          if (!revisingRx) setReviseTarget(null);
        }}
        title={t("reviseRxBtn")}
        description={
          reviseTarget
            ? `${reviseTarget.prescription_code} (v${reviseTarget.version}) · ${reviseTarget.patient_code}`
            : undefined
        }
      >
        <form
          onSubmit={(e) => void handleReviseRx(e)}
          className="grid gap-3 sm:grid-cols-2"
        >
          <FormField
            id="pharmRevMed"
            label={t("medName")}
            required
            className="min-w-0 sm:col-span-2"
          >
            <Input
              id="pharmRevMed"
              required
              value={reviseMedName}
              onChange={(e) => {
                setReviseMedName(e.target.value);
                setReviseMedId(null);
              }}
            />
          </FormField>
          <FormField
            id="pharmRevGen"
            label={t("genericNameLabel")}
            className="min-w-0"
          >
            <Input
              id="pharmRevGen"
              value={reviseGeneric}
              onChange={(e) => setReviseGeneric(e.target.value)}
            />
          </FormField>
          <FormField
            id="pharmRevDaily"
            label={t("dailyDoseMgLabel")}
            className="min-w-0"
          >
            <Input
              id="pharmRevDaily"
              type="number"
              min={0}
              step="any"
              value={reviseDailyDoseMg}
              onChange={(e) => setReviseDailyDoseMg(e.target.value)}
            />
          </FormField>
          <FormField
            id="pharmRevDose"
            label={t("dose")}
            required
            className="min-w-0"
          >
            <Input
              id="pharmRevDose"
              required
              value={reviseDose}
              onChange={(e) => setReviseDose(e.target.value)}
            />
          </FormField>
          <FormField
            id="pharmRevFreq"
            label={t("frequency")}
            required
            className="min-w-0"
          >
            <Input
              id="pharmRevFreq"
              required
              value={reviseFreq}
              onChange={(e) => setReviseFreq(e.target.value)}
            />
          </FormField>
          <FormField id="pharmRevDays" label={t("days")} className="min-w-0">
            <Input
              id="pharmRevDays"
              type="number"
              min={1}
              value={reviseDays}
              onChange={(e) => setReviseDays(Number(e.target.value))}
            />
          </FormField>
          <FormField
            id="pharmRevQty"
            label={t("quantity")}
            className="min-w-0"
          >
            <Input
              id="pharmRevQty"
              type="number"
              min={1}
              value={reviseQty}
              onChange={(e) => setReviseQty(Number(e.target.value))}
            />
          </FormField>
          <FormField
            id="pharmRevReason"
            label={t("reviseRxReason")}
            className="min-w-0 sm:col-span-2"
          >
            <Input
              id="pharmRevReason"
              value={reviseReason}
              onChange={(e) => setReviseReason(e.target.value)}
            />
          </FormField>
          <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
            <Button
              variant="outline"
              disabled={revisingRx}
              onClick={() => setReviseTarget(null)}
            >
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              loading={revisingRx}
              disabled={revisingRx || !reviseMedName.trim()}
            >
              {tCommon("save")}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
