"use client";

import { CheckSquare, FileText, RefreshCw, Square } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { DataTable, type ColumnDef } from "@/components/Table";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, downloadApiBlob, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type BillRead = components["schemas"]["BillRead"];
type BillDetailResponse = components["schemas"]["BillDetailResponse"];
type CashierShiftRead = components["schemas"]["CashierShiftRead"];
type TariffItemRead = components["schemas"]["TariffItemRead"];

type ChargeSource =
  | "consult"
  | "lab"
  | "radiology"
  | "pharmacy"
  | "bed"
  | "procedure";

function billTone(status: string): StatusTone {
  if (status === "paid" || status === "finalized") return "success";
  if (status === "partially_paid") return "warning";
  if (status === "refunded") return "danger";
  return "info";
}

export function BillingConsole() {
  const t = useTranslations("billing");
  const tMod = useTranslations("modules.billing");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteBilling = hasPermission("billing:write");
  const canRequestDiscount = hasPermission("billing:discount_request");
  const canRefund = hasPermission("billing:refund");
  const canManageTariffs = hasPermission("admin:settings");

  const [bills, setBills] = useState<BillRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedBillId, setSelectedBillId] = useState<string>("");
  const [detail, setDetail] = useState<BillDetailResponse | null>(null);
  const [shifts, setShifts] = useState<CashierShiftRead[]>([]);
  const [tariffs, setTariffs] = useState<TariffItemRead[]>([]);

  // Charge form
  const [source, setSource] = useState<ChargeSource>("procedure");
  const [desc, setDesc] = useState("");
  const [price, setPrice] = useState("250.00");
  const [taxPct, setTaxPct] = useState("0");
  const [addingCharge, setAddingCharge] = useState(false);

  // Counter pay form
  const [payAmount, setPayAmount] = useState("500.00");
  const [payMode, setPayMode] = useState<"cash" | "card" | "upi_qr" | "insurance">("cash");
  const [payRef, setPayRef] = useState("");
  const [isAdvance, setIsAdvance] = useState(false);
  const [submittingPay, setSubmittingPay] = useState(false);

  // Discount request form
  const [discType, setDiscType] = useState<"amount" | "percent">("amount");
  const [discValue, setDiscValue] = useState("50");
  const [discReason, setDiscReason] = useState("");
  const [requestingDiscount, setRequestingDiscount] = useState(false);

  // Invoice form
  const [invType, setInvType] = useState<
    | "OPD"
    | "pharmacy"
    | "lab"
    | "IPD_final"
    | "advance_receipt"
    | "credit_note"
    | "duplicate"
  >("OPD");
  const [generatingInvoice, setGeneratingInvoice] = useState(false);
  const [downloadingInvoiceId, setDownloadingInvoiceId] = useState<string | null>(null);

  // Refund form
  const [refundAmt, setRefundAmt] = useState("50.00");
  const [refundReason, setRefundReason] = useState("");
  const [submittingRefund, setSubmittingRefund] = useState(false);

  // Shift close
  const [declaredCash, setDeclaredCash] = useState("0.00");
  const [shiftNotes, setShiftNotes] = useState("");
  const [openingShift, setOpeningShift] = useState(false);
  const [closingShift, setClosingShift] = useState(false);

  // Accounting sync
  const [syncingAccounting, setSyncingAccounting] = useState(false);

  // Tariff catalog form
  const [tariffCode, setTariffCode] = useState("");
  const [tariffName, setTariffName] = useState("");
  const [tariffType, setTariffType] = useState<ChargeSource>("procedure");
  const [tariffPrice, setTariffPrice] = useState("500.00");
  const [tariffTax, setTariffTax] = useState("0");
  const [savingTariff, setSavingTariff] = useState(false);

  const loadBills = useCallback(async () => {
    setLoading(true);
    try {
      const [billsRes, shiftsRes, tariffsRes] = await Promise.all([
        apiClient.GET("/api/v1/bills"),
        apiClient.GET("/api/v1/shifts"),
        apiClient.GET("/api/v1/tariffs")
      ]);
      const firstErr = billsRes.error ?? shiftsRes.error ?? tariffsRes.error;
      if (firstErr) {
        pushToast({
          title: extractApiError(firstErr, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      if (billsRes.data) {
        setBills(billsRes.data);
        if (billsRes.data.length > 0 && !selectedBillId) {
          setSelectedBillId(billsRes.data[0].id);
        }
      }
      setShifts(shiftsRes.data ?? []);
      setTariffs(tariffsRes.data ?? []);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setLoading(false);
    }
  }, [pushToast, selectedBillId, tCommon]);

  const loadDetail = useCallback(
    async (billId: string) => {
      if (!billId) return;
      try {
        const { data, error } = await apiClient.GET("/api/v1/bills/{bill_id}", {
          params: { path: { bill_id: billId } }
        });
        if (error) {
          pushToast({
            title: extractApiError(error, tCommon("errorGeneric")),
            variant: "error"
          });
          return;
        }
        if (data) {
          setDetail(data);
          setPayAmount(String(data.bill.balance_due));
        }
      } catch (err) {
        pushToast({
          title: extractApiError(err, tCommon("errorGeneric")),
          variant: "error"
        });
      }
    },
    [pushToast, tCommon]
  );

  useEffect(() => {
    void loadBills();
  }, [loadBills]);

  useEffect(() => {
    if (selectedBillId) {
      void loadDetail(selectedBillId);
    }
  }, [selectedBillId, loadDetail]);

  const handleAddCharge = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteBilling || !selectedBillId || addingCharge) return;
    setAddingCharge(true);
    try {
      const { error } = await apiClient.POST("/api/v1/bills/{bill_id}/items", {
        params: { path: { bill_id: selectedBillId } },
        body: {
          source,
          description: desc.trim(),
          quantity: 1,
          unit_price: price,
          tax_percent: taxPct,
          discount_allowed: true,
          is_implant: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("chargeAdded"), variant: "success" });
      setDesc("");
      await Promise.all([loadDetail(selectedBillId), loadBills()]);
    } finally {
      setAddingCharge(false);
    }
  };

  const handleCounterPay = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteBilling || !detail || submittingPay) return;
    if (!isAdvance && Number(detail.bill.balance_due) <= 0) return;
    setSubmittingPay(true);
    try {
      const { error } = await apiClient.POST("/api/v1/payments/cash", {
        body: {
          visit_id: detail.bill.visit_id,
          amount: payAmount,
          payment_mode: payMode,
          reference_number: payRef.trim() || null,
          is_advance: isAdvance
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("paymentRecorded"), variant: "success" });
      setPayRef("");
      await Promise.all([loadDetail(detail.bill.id), loadBills()]);
    } finally {
      setSubmittingPay(false);
    }
  };

  const handleDiscountRequest = async (e: FormEvent) => {
    e.preventDefault();
    if (!canRequestDiscount || !selectedBillId || requestingDiscount) return;
    setRequestingDiscount(true);
    try {
      const { error } = await apiClient.POST("/api/v1/bills/{bill_id}/discounts", {
        params: { path: { bill_id: selectedBillId } },
        body: {
          discount_type: discType,
          requested_value: discValue,
          reason: discReason.trim(),
          is_post_emergency: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("discountRequested"), variant: "success" });
      setDiscReason("");
      await loadDetail(selectedBillId);
    } finally {
      setRequestingDiscount(false);
    }
  };

  const handleGenerateInvoice = async () => {
    if (!canWriteBilling || !selectedBillId || generatingInvoice) return;
    setGeneratingInvoice(true);
    try {
      const parentId =
        invType === "credit_note" && detail?.invoices[0]
          ? detail.invoices[0].id
          : null;
      const { error } = await apiClient.POST("/api/v1/bills/{bill_id}/invoice", {
        params: { path: { bill_id: selectedBillId } },
        body: {
          invoice_type: invType,
          parent_invoice_id: parentId,
          credit_amount: invType === "credit_note" ? "50.00" : null,
          finalize: invType === "OPD" || invType === "IPD_final"
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("invoiceGenerated"), variant: "success" });
      await Promise.all([loadDetail(selectedBillId), loadBills()]);
    } finally {
      setGeneratingInvoice(false);
    }
  };

  const handleDownloadPdf = async (invoiceId: string, invoiceNo: string) => {
    if (downloadingInvoiceId) return;
    setDownloadingInvoiceId(invoiceId);
    try {
      const blob = await downloadApiBlob(`/api/v1/invoices/${invoiceId}/pdf`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${invoiceNo}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setDownloadingInvoiceId(null);
    }
  };

  const handleRefund = async (e: FormEvent) => {
    e.preventDefault();
    if (!canRefund || !selectedBillId || submittingRefund) return;
    setSubmittingRefund(true);
    try {
      const { error } = await apiClient.POST("/api/v1/bills/{bill_id}/refund", {
        params: { path: { bill_id: selectedBillId } },
        body: { amount: refundAmt, reason: refundReason.trim() }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("refundDone"), variant: "success" });
      setRefundReason("");
      await Promise.all([loadDetail(selectedBillId), loadBills()]);
    } finally {
      setSubmittingRefund(false);
    }
  };

  const handleOpenShift = async () => {
    if (!canWriteBilling || openingShift) return;
    setOpeningShift(true);
    try {
      const { error } = await apiClient.POST("/api/v1/shifts/open");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("shiftUpdated"), variant: "success" });
      await loadBills();
    } finally {
      setOpeningShift(false);
    }
  };

  const handleCloseShift = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteBilling || closingShift) return;
    setClosingShift(true);
    try {
      const { error } = await apiClient.POST("/api/v1/shifts/close", {
        body: { declared_cash: declaredCash, notes: shiftNotes.trim() || null }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("shiftUpdated"), variant: "success" });
      await loadBills();
    } finally {
      setClosingShift(false);
    }
  };

  const handleAccountingSync = async () => {
    if (!canWriteBilling || syncingAccounting) return;
    setSyncingAccounting(true);
    try {
      const { error } = await apiClient.POST("/api/v1/accounting/sync", {
        body: {
          target_system: "tally",
          bill_id: selectedBillId || null,
          retry_failed: false,
          simulate_failure: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("syncDone"), variant: "success" });
    } finally {
      setSyncingAccounting(false);
    }
  };

  const handleSaveTariff = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageTariffs || savingTariff) return;
    setSavingTariff(true);
    try {
      const { error } = await apiClient.POST("/api/v1/tariffs", {
        body: {
          code: tariffCode.trim(),
          name: tariffName.trim(),
          item_type: tariffType,
          unit_price: tariffPrice,
          tax_percent: tariffTax,
          discount_allowed: true,
          is_implant: false
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("tariffSavedToast"), variant: "success" });
      setTariffCode("");
      setTariffName("");
      await loadBills();
    } finally {
      setSavingTariff(false);
    }
  };

  const billCols: ColumnDef<BillRead>[] = [
    {
      key: "bill_code",
      header: t("billCode"),
      render: (r) => (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setSelectedBillId(r.id)}
          className="-mx-2 px-2 font-mono font-bold text-primary hover:underline"
        >
          {r.bill_code}
        </Button>
      )
    },
    {
      key: "status",
      header: tCommon("actions"),
      render: (r) => <StatusBadge label={tStatus(r.status)} tone={billTone(r.status)} />
    },
    {
      key: "net",
      header: t("netTotal"),
      render: (r) => <span>{r.net_total}</span>
    },
    {
      key: "paid",
      header: t("paidTotal"),
      render: (r) => <span>{r.paid_total}</span>
    },
    {
      key: "due",
      header: t("balanceDue"),
      render: (r) => <span className="font-semibold">{r.balance_due}</span>
    }
  ];

  const tariffCols: ColumnDef<TariffItemRead>[] = [
    {
      key: "code",
      header: t("tariffCodeLabel"),
      render: (r) => <span className="font-mono font-semibold">{r.code}</span>,
      sortValue: (r) => r.code
    },
    {
      key: "name",
      header: t("tariffNameLabel"),
      render: (r) => <span>{r.name}</span>,
      sortValue: (r) => r.name
    },
    {
      key: "item_type",
      header: t("tariffTypeLabel"),
      render: (r) => <StatusBadge label={r.item_type} tone="info" />
    },
    {
      key: "unit_price",
      header: t("tariffPriceLabel"),
      render: (r) => <span className="font-mono">{r.unit_price}</span>
    },
    {
      key: "tax_percent",
      header: t("tariffTaxLabel"),
      render: (r) => <span className="font-mono">{r.tax_percent}%</span>
    }
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              loading={loading}
              leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              onClick={() => void loadBills()}
            >
              {tCommon("refresh")}
            </Button>
            {canWriteBilling ? (
              <Button
                variant="secondary"
                loading={syncingAccounting}
                onClick={() => void handleAccountingSync()}
              >
                {t("syncBtn")}
              </Button>
            ) : null}
          </div>
        }
      />

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-foreground">{t("billsTitle")}</h2>
        {loading ? (
          <p className="text-sm text-tertiary">{tCommon("loading")}</p>
        ) : (
          <DataTable
            rows={bills}
            columns={billCols}
            rowKey={(r) => r.id}
            searchFilter={(r, q) => r.bill_code.toLowerCase().includes(q)}
          />
        )}
      </section>

      {detail && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* Bill Breakdown + Add Charge + Invoices */}
          <section className="min-w-0 space-y-5 rounded-xl border border-border bg-card p-5 shadow-subtle">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-mono text-base font-bold text-primary">
                {detail.bill.bill_code}
              </h3>
              <StatusBadge
                label={tStatus(detail.bill.status)}
                tone={billTone(detail.bill.status)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-lg bg-surface-subtle p-3 text-xs sm:grid-cols-4">
              <div className="min-w-0">
                <p className="text-tertiary">{t("subtotal")}</p>
                <p className="font-semibold text-foreground">{detail.bill.subtotal}</p>
              </div>
              <div className="min-w-0">
                <p className="text-tertiary">{t("taxTotal")}</p>
                <p className="font-semibold text-foreground">{detail.bill.tax_total}</p>
              </div>
              <div className="min-w-0">
                <p className="text-tertiary">{t("discountTotal")}</p>
                <p className="font-semibold text-foreground">{detail.bill.discount_total}</p>
              </div>
              <div className="min-w-0">
                <p className="text-tertiary">{t("balanceDue")}</p>
                <p className="font-bold text-primary">{detail.bill.balance_due}</p>
              </div>
            </div>

            <div className="space-y-1.5 text-xs">
              {detail.items.map((it) => (
                <div
                  key={it.id}
                  className="flex items-center justify-between gap-2 rounded-md border border-border px-3 py-2"
                >
                  <span className="min-w-0 text-foreground">
                    {it.description} ({it.source})
                  </span>
                  <span className="shrink-0 font-mono font-semibold text-foreground">
                    {it.line_total}
                  </span>
                </div>
              ))}
            </div>

            {detail.payments.length > 0 && (
              <div className="space-y-2 border-t border-border pt-4">
                <h4 className="text-sm font-semibold text-foreground">{t("paidTotal")}</h4>
                <div className="space-y-1.5 text-xs">
                  {detail.payments.map((p) => (
                    <div
                      key={p.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border px-3 py-2"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold text-foreground">
                          {p.amount}
                        </span>
                        <span className="uppercase text-muted-foreground">
                          {p.payment_mode}
                        </span>
                        {p.reference_number && (
                          <span className="font-mono text-muted-foreground">
                            ({p.reference_number})
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge
                          label={p.status}
                          tone={
                            p.status === "paid" || p.status === "captured"
                              ? "success"
                              : "info"
                          }
                        />
                        {p.late_payment_action === "refund_required" && (
                          <StatusBadge label={t("refundRequiredBadge")} tone="danger" />
                        )}
                        {p.late_payment_action === "rebooked" && (
                          <StatusBadge label={t("rebookedBadge")} tone="info" />
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {canWriteBilling ? (
              <form
                onSubmit={(e) => void handleAddCharge(e)}
                className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2"
              >
                <h4 className="text-sm font-semibold text-foreground sm:col-span-2">
                  {t("addChargeTitle")}
                </h4>
                <FormField id="chgSource" label={t("source")} className="min-w-0">
                  <Select
                    id="chgSource"
                    value={source}
                    onChange={(e) => setSource(e.target.value as ChargeSource)}
                  >
                    <option value="consult">consult</option>
                    <option value="procedure">procedure</option>
                    <option value="lab">lab</option>
                    <option value="radiology">radiology</option>
                    <option value="pharmacy">pharmacy</option>
                    <option value="bed">bed</option>
                  </Select>
                </FormField>
                <FormField
                  id="chgDesc"
                  label={t("description")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="chgDesc"
                    required
                    value={desc}
                    onChange={(e) => setDesc(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="chgPrice"
                  label={t("unitPrice")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="chgPrice"
                    type="number"
                    step="0.01"
                    required
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                  />
                </FormField>
                <FormField id="chgTax" label={t("taxPercent")} className="min-w-0">
                  <Input
                    id="chgTax"
                    type="number"
                    step="0.01"
                    value={taxPct}
                    onChange={(e) => setTaxPct(e.target.value)}
                  />
                </FormField>
                <div className="sm:col-span-2">
                  <Button type="submit" loading={addingCharge}>
                    {t("addChargeBtn")}
                  </Button>
                </div>
              </form>
            ) : null}

            <div className="space-y-3 border-t border-border pt-4">
              <h4 className="text-sm font-semibold text-foreground">{t("invoiceTitle")}</h4>
              {canWriteBilling ? (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-[180px] flex-1">
                    <Select
                      aria-label={t("invoiceType")}
                      value={invType}
                      onChange={(e) => setInvType(e.target.value as typeof invType)}
                    >
                      <option value="OPD">OPD</option>
                      <option value="pharmacy">pharmacy</option>
                      <option value="lab">lab</option>
                      <option value="IPD_final">IPD_final</option>
                      <option value="advance_receipt">advance_receipt</option>
                      <option value="credit_note">credit_note</option>
                      <option value="duplicate">duplicate</option>
                    </Select>
                  </div>
                  <Button
                    variant="secondary"
                    loading={generatingInvoice}
                    onClick={() => void handleGenerateInvoice()}
                  >
                    {t("generateInvoiceBtn")}
                  </Button>
                </div>
              ) : null}
              <div className="space-y-2">
                {detail.invoices.map((inv) => (
                  <div
                    key={inv.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border px-3 py-2 text-xs"
                  >
                    <span className="font-mono font-semibold text-foreground">
                      {inv.invoice_number} ({inv.invoice_type}) — {inv.net_total}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      loading={downloadingInvoiceId === inv.id}
                      disabled={downloadingInvoiceId !== null}
                      leftIcon={<FileText className="h-3.5 w-3.5" aria-hidden="true" />}
                      onClick={() => void handleDownloadPdf(inv.id, inv.invoice_number)}
                    >
                      {t("downloadPdf")}
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Counter Payment, Discount Request, Refund */}
          <div className="min-w-0 space-y-6">
            {canWriteBilling ? (
              <form
                onSubmit={(e) => void handleCounterPay(e)}
                className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-subtle sm:grid-cols-2"
              >
                <h3 className="text-sm font-semibold text-foreground sm:col-span-2">
                  {t("counterPayTitle")}
                </h3>
                <FormField id="payAmt" label={t("amount")} required className="min-w-0">
                  <Input
                    id="payAmt"
                    type="number"
                    step="0.01"
                    required
                    value={payAmount}
                    onChange={(e) => setPayAmount(e.target.value)}
                  />
                </FormField>
                <FormField id="payMode" label={t("mode")} className="min-w-0">
                  <Select
                    id="payMode"
                    value={payMode}
                    onChange={(e) => setPayMode(e.target.value as typeof payMode)}
                  >
                    <option value="cash">{t("modeCash")}</option>
                    <option value="card">{t("modeCard")}</option>
                    <option value="upi_qr">{t("modeUpiQr")}</option>
                    <option value="insurance">{t("modeInsurance")}</option>
                  </Select>
                </FormField>
                <FormField id="payRef" label={t("refNumber")} className="min-w-0 sm:col-span-2">
                  <Input
                    id="payRef"
                    value={payRef}
                    onChange={(e) => setPayRef(e.target.value)}
                  />
                </FormField>
                <div className="sm:col-span-2">
                  <Button
                    variant={isAdvance ? "secondary" : "outline"}
                    size="sm"
                    role="checkbox"
                    aria-checked={isAdvance}
                    leftIcon={
                      isAdvance ? (
                        <CheckSquare className="h-4 w-4 text-primary" aria-hidden="true" />
                      ) : (
                        <Square className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                      )
                    }
                    onClick={() => setIsAdvance((v) => !v)}
                  >
                    {t("isAdvance")}
                  </Button>
                </div>
                {Number(detail.bill.balance_due) <= 0 && (
                  <p className="rounded-lg border border-status-success-border bg-status-success-bg px-3 py-2 text-xs font-medium text-status-success-fg sm:col-span-2">
                    {t("alreadyPaidHint")}
                  </p>
                )}
                <div className="sm:col-span-2">
                  <Button
                    type="submit"
                    loading={submittingPay}
                    disabled={!isAdvance && Number(detail.bill.balance_due) <= 0}
                  >
                    {t("recordPaymentBtn")}
                  </Button>
                </div>
              </form>
            ) : null}

            {canRequestDiscount ? (
              <form
                onSubmit={(e) => void handleDiscountRequest(e)}
                className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-subtle sm:grid-cols-2"
              >
                <h3 className="text-sm font-semibold text-foreground sm:col-span-2">
                  {t("discountReqTitle")}
                </h3>
                <FormField id="discType" label={t("discountType")} className="min-w-0">
                  <Select
                    id="discType"
                    value={discType}
                    onChange={(e) => setDiscType(e.target.value as typeof discType)}
                  >
                    <option value="amount">INR</option>
                    <option value="percent">%</option>
                  </Select>
                </FormField>
                <FormField
                  id="discVal"
                  label={t("discountValue")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="discVal"
                    type="number"
                    step="0.01"
                    required
                    value={discValue}
                    onChange={(e) => setDiscValue(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="discReason"
                  label={t("discountReason")}
                  className="min-w-0 sm:col-span-2"
                  required
                >
                  <Input
                    id="discReason"
                    required
                    value={discReason}
                    onChange={(e) => setDiscReason(e.target.value)}
                  />
                </FormField>
                <div className="sm:col-span-2">
                  <Button type="submit" variant="secondary" loading={requestingDiscount}>
                    {t("requestDiscountBtn")}
                  </Button>
                </div>
              </form>
            ) : null}

            {canRefund ? (
              <form
                onSubmit={(e) => void handleRefund(e)}
                className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-subtle sm:grid-cols-2"
              >
                <h3 className="text-sm font-semibold text-foreground sm:col-span-2">
                  {t("refundTitle")}
                </h3>
                <FormField id="refAmt" label={t("amount")} required className="min-w-0">
                  <Input
                    id="refAmt"
                    type="number"
                    step="0.01"
                    required
                    value={refundAmt}
                    onChange={(e) => setRefundAmt(e.target.value)}
                  />
                </FormField>
                <FormField
                  id="refReason"
                  label={t("refundReason")}
                  required
                  className="min-w-0"
                >
                  <Input
                    id="refReason"
                    required
                    value={refundReason}
                    onChange={(e) => setRefundReason(e.target.value)}
                  />
                </FormField>
                <div className="sm:col-span-2">
                  <Button type="submit" variant="danger" loading={submittingRefund}>
                    {t("refundBtn")}
                  </Button>
                </div>
              </form>
            ) : null}
          </div>
        </div>
      )}

      {/* Tariff Catalog */}
      <section className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-subtle">
        <h2 className="text-base font-semibold text-foreground">{t("tariffsTitle")}</h2>
        {canManageTariffs ? (
          <form
            onSubmit={(e) => void handleSaveTariff(e)}
            className="grid grid-cols-1 gap-3 border-b border-border pb-4 sm:grid-cols-2 lg:grid-cols-6"
          >
            <FormField id="tar-code" label={t("tariffCodeLabel")} required className="min-w-0">
              <Input
                id="tar-code"
                required
                minLength={2}
                maxLength={48}
                value={tariffCode}
                onChange={(e) => setTariffCode(e.target.value)}
              />
            </FormField>
            <FormField
              id="tar-name"
              label={t("tariffNameLabel")}
              required
              className="min-w-0 lg:col-span-2"
            >
              <Input
                id="tar-name"
                required
                minLength={2}
                maxLength={200}
                value={tariffName}
                onChange={(e) => setTariffName(e.target.value)}
              />
            </FormField>
            <FormField id="tar-type" label={t("tariffTypeLabel")} className="min-w-0">
              <Select
                id="tar-type"
                value={tariffType}
                onChange={(e) => setTariffType(e.target.value as ChargeSource)}
              >
                <option value="consult">consult</option>
                <option value="lab">lab</option>
                <option value="radiology">radiology</option>
                <option value="pharmacy">pharmacy</option>
                <option value="bed">bed</option>
                <option value="procedure">procedure</option>
              </Select>
            </FormField>
            <FormField
              id="tar-price"
              label={t("tariffPriceLabel")}
              required
              className="min-w-0"
            >
              <Input
                id="tar-price"
                type="number"
                step="0.01"
                min={0}
                required
                value={tariffPrice}
                onChange={(e) => setTariffPrice(e.target.value)}
              />
            </FormField>
            <FormField id="tar-tax" label={t("tariffTaxLabel")} className="min-w-0">
              <Input
                id="tar-tax"
                type="number"
                step="0.01"
                min={0}
                max={100}
                value={tariffTax}
                onChange={(e) => setTariffTax(e.target.value)}
              />
            </FormField>
            <div className="flex flex-wrap justify-end sm:col-span-2 lg:col-span-6">
              <Button type="submit" loading={savingTariff}>
                {t("saveTariffBtn")}
              </Button>
            </div>
          </form>
        ) : null}

        <DataTable
          rows={tariffs}
          columns={tariffCols}
          rowKey={(r) => r.id}
          searchFilter={(r, q) =>
            r.code.toLowerCase().includes(q) || r.name.toLowerCase().includes(q)
          }
          pageSize={8}
        />
      </section>

      {/* Cashier Shift Closing */}
      <section className="rounded-xl border border-border bg-card p-5 shadow-subtle">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-foreground">{t("shiftTitle")}</h2>
          {canWriteBilling ? (
            <Button
              variant="secondary"
              loading={openingShift}
              onClick={() => void handleOpenShift()}
            >
              {t("openShiftBtn")}
            </Button>
          ) : null}
        </div>

        {canWriteBilling ? (
          <form onSubmit={(e) => void handleCloseShift(e)} className="mt-4 grid gap-3 sm:grid-cols-3">
            <FormField id="declaredCash" label={t("declaredCash")} required className="min-w-0">
              <Input
                id="declaredCash"
                type="number"
                step="0.01"
                required
                value={declaredCash}
                onChange={(e) => setDeclaredCash(e.target.value)}
              />
            </FormField>
            <FormField id="shiftNotes" label={t("shiftNotes")} className="min-w-0">
              <Input
                id="shiftNotes"
                value={shiftNotes}
                onChange={(e) => setShiftNotes(e.target.value)}
              />
            </FormField>
            <div className="flex items-end">
              <Button type="submit" loading={closingShift}>
                {t("closeShiftBtn")}
              </Button>
            </div>
          </form>
        ) : null}

        {shifts.length > 0 && (
          <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {shifts.slice(0, 6).map((sh) => (
              <div
                key={sh.id}
                className="min-w-0 rounded-lg border border-border bg-surface-subtle/40 p-3 text-xs"
              >
                <StatusBadge
                  label={sh.status}
                  tone={sh.status === "open" ? "info" : "success"}
                />
                <p className="mt-1 text-foreground">
                  Cash: {sh.expected_cash} | Card: {sh.expected_card} | UPI: {sh.expected_upi}
                </p>
                {sh.mismatch_amount !== null && (
                  <p className="font-semibold text-foreground">
                    Mismatch: {sh.mismatch_amount}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
