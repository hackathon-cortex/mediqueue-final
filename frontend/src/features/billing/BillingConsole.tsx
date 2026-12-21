"use client";

import { FileText, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { DataTable, type ColumnDef } from "@/components/DataTable";
import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, getApiBaseUrl, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type BillRead = components["schemas"]["BillRead"];
type BillDetailResponse = components["schemas"]["BillDetailResponse"];
type CashierShiftRead = components["schemas"]["CashierShiftRead"];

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
  const { pushToast } = useToast();

  const [bills, setBills] = useState<BillRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedBillId, setSelectedBillId] = useState<string>("");
  const [detail, setDetail] = useState<BillDetailResponse | null>(null);
  const [shifts, setShifts] = useState<CashierShiftRead[]>([]);

  // Charge form
  const [source, setSource] = useState<"consult" | "lab" | "radiology" | "pharmacy" | "bed" | "procedure">("procedure");
  const [desc, setDesc] = useState("");
  const [price, setPrice] = useState("250.00");
  const [taxPct, setTaxPct] = useState("0");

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

  // Invoice form
  const [invType, setInvType] = useState<"OPD" | "pharmacy" | "lab" | "IPD_final" | "advance_receipt" | "credit_note" | "duplicate">("OPD");

  // Refund form
  const [refundAmt, setRefundAmt] = useState("50.00");
  const [refundReason, setRefundReason] = useState("");

  // Shift close
  const [declaredCash, setDeclaredCash] = useState("0.00");
  const [shiftNotes, setShiftNotes] = useState("");

  const loadBills = useCallback(async () => {
    setLoading(true);
    const [billsRes, shiftsRes] = await Promise.all([
      apiClient.GET("/api/v1/bills"),
      apiClient.GET("/api/v1/shifts")
    ]);
    if (billsRes.data) {
      setBills(billsRes.data);
      if (billsRes.data.length > 0 && !selectedBillId) {
        setSelectedBillId(billsRes.data[0].id);
      }
    }
    setShifts(shiftsRes.data ?? []);
    setLoading(false);
  }, [selectedBillId]);

  const loadDetail = useCallback(async (billId: string) => {
    if (!billId) return;
    const { data } = await apiClient.GET("/api/v1/bills/{bill_id}", {
      params: { path: { bill_id: billId } }
    });
    if (data) {
      setDetail(data);
      setPayAmount(String(data.bill.balance_due));
    }
  }, []);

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
    if (!selectedBillId) return;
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("chargeAdded"), variant: "success" });
    setDesc("");
    void loadDetail(selectedBillId);
    void loadBills();
  };

  const handleCounterPay = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail) return;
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
        pushToast({ title: tCommon("errorGeneric"), variant: "error" });
        return;
      }
      pushToast({ title: t("paymentRecorded"), variant: "success" });
      setPayRef("");
      void loadDetail(detail.bill.id);
      void loadBills();
    } finally {
      setSubmittingPay(false);
    }
  };

  const handleDiscountRequest = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedBillId) return;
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("discountRequested"), variant: "success" });
    setDiscReason("");
    void loadDetail(selectedBillId);
  };

  const handleGenerateInvoice = async () => {
    if (!selectedBillId) return;
    const parentId =
      invType === "credit_note" && detail?.invoices[0] ? detail.invoices[0].id : null;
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
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("invoiceGenerated"), variant: "success" });
    void loadDetail(selectedBillId);
    void loadBills();
  };

  const handleDownloadPdf = async (invoiceId: string, invoiceNo: string) => {
    const tokens = getStoredTokens();
    const res = await fetch(`${getApiBaseUrl()}/invoices/${invoiceId}/pdf`, {
      headers: tokens?.accessToken
        ? { Authorization: `Bearer ${tokens.accessToken}` }
        : {}
    });
    if (!res.ok) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${invoiceNo}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleRefund = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedBillId) return;
    const { error } = await apiClient.POST("/api/v1/bills/{bill_id}/refund", {
      params: { path: { bill_id: selectedBillId } },
      body: { amount: refundAmt, reason: refundReason.trim() }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("refundDone"), variant: "success" });
    setRefundReason("");
    void loadDetail(selectedBillId);
    void loadBills();
  };

  const handleOpenShift = async () => {
    const { error } = await apiClient.POST("/api/v1/shifts/open");
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("shiftUpdated"), variant: "success" });
    void loadBills();
  };

  const handleCloseShift = async (e: FormEvent) => {
    e.preventDefault();
    const { error } = await apiClient.POST("/api/v1/shifts/close", {
      body: { declared_cash: declaredCash, notes: shiftNotes.trim() || null }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("shiftUpdated"), variant: "success" });
    void loadBills();
  };

  const handleAccountingSync = async () => {
    const { error } = await apiClient.POST("/api/v1/accounting/sync", {
      body: {
        target_system: "tally",
        bill_id: selectedBillId || null,
        retry_failed: false,
        simulate_failure: false
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("syncDone"), variant: "success" });
  };

  const billCols: ColumnDef<BillRead>[] = [
    {
      key: "bill_code",
      header: t("billCode"),
      render: (r) => (
        <button
          type="button"
          onClick={() => setSelectedBillId(r.id)}
          className="font-mono font-bold text-primary hover:underline"
        >
          {r.bill_code}
        </button>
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

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void loadBills()}
              className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>{tCommon("refresh")}</span>
            </button>
            <button
              type="button"
              onClick={() => void handleAccountingSync()}
              className="min-h-[40px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold"
            >
              {t("syncBtn")}
            </button>
          </div>
        }
      />

      <section className="space-y-3">
        <h2 className="text-base font-semibold">{t("billsTitle")}</h2>
        {loading ? (
          <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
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
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Bill Breakdown + Add Charge + Invoices */}
          <section className="space-y-5 rounded-xl border border-border bg-card p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h3 className="font-mono text-base font-bold text-primary">
                {detail.bill.bill_code}
              </h3>
              <StatusBadge
                label={tStatus(detail.bill.status)}
                tone={billTone(detail.bill.status)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-lg bg-muted/40 p-3 text-xs sm:grid-cols-4">
              <div>
                <p className="text-muted-foreground">{t("subtotal")}</p>
                <p className="font-semibold">{detail.bill.subtotal}</p>
              </div>
              <div>
                <p className="text-muted-foreground">{t("taxTotal")}</p>
                <p className="font-semibold">{detail.bill.tax_total}</p>
              </div>
              <div>
                <p className="text-muted-foreground">{t("discountTotal")}</p>
                <p className="font-semibold">{detail.bill.discount_total}</p>
              </div>
              <div>
                <p className="text-muted-foreground">{t("balanceDue")}</p>
                <p className="font-bold text-primary">{detail.bill.balance_due}</p>
              </div>
            </div>

            <div className="space-y-1.5 text-xs">
              {detail.items.map((it) => (
                <div
                  key={it.id}
                  className="flex items-center justify-between rounded border border-border px-3 py-2"
                >
                  <span>
                    {it.description} ({it.source})
                  </span>
                  <span className="font-mono font-semibold">{it.line_total}</span>
                </div>
              ))}
            </div>

            {detail.payments.length > 0 && (
              <div className="space-y-2 border-t border-border pt-4">
                <h4 className="text-sm font-semibold">{t("paidTotal")}</h4>
                <div className="space-y-1.5 text-xs">
                  {detail.payments.map((p) => (
                    <div
                      key={p.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-border px-3 py-2"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold">{p.amount}</span>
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
                          <StatusBadge
                            label={t("refundRequiredBadge")}
                            tone="danger"
                          />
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

            <form onSubmit={handleAddCharge} className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2">
              <h4 className="sm:col-span-2 text-sm font-semibold">{t("addChargeTitle")}</h4>
              <FormField id="chgSource" label={t("source")}>
                <select
                  id="chgSource"
                  value={source}
                  onChange={(e) => setSource(e.target.value as typeof source)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                >
                  <option value="consult">consult</option>
                  <option value="procedure">procedure</option>
                  <option value="lab">lab</option>
                  <option value="radiology">radiology</option>
                  <option value="pharmacy">pharmacy</option>
                  <option value="bed">bed</option>
                </select>
              </FormField>
              <FormField id="chgDesc" label={t("description")} required>
                <input
                  id="chgDesc"
                  required
                  value={desc}
                  onChange={(e) => setDesc(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="chgPrice" label={t("unitPrice")} required>
                <input
                  id="chgPrice"
                  type="number"
                  step="0.01"
                  required
                  value={price}
                  onChange={(e) => setPrice(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="chgTax" label={t("taxPercent")}>
                <input
                  id="chgTax"
                  type="number"
                  step="0.01"
                  value={taxPct}
                  onChange={(e) => setTaxPct(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  className="min-h-[42px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground"
                >
                  {t("addChargeBtn")}
                </button>
              </div>
            </form>

            <div className="space-y-3 border-t border-border pt-4">
              <h4 className="text-sm font-semibold">{t("invoiceTitle")}</h4>
              <div className="flex flex-wrap gap-2">
                <select
                  value={invType}
                  onChange={(e) => setInvType(e.target.value as typeof invType)}
                  className="min-h-[42px] rounded-lg border border-input bg-background px-3 text-sm"
                >
                  <option value="OPD">OPD</option>
                  <option value="pharmacy">pharmacy</option>
                  <option value="lab">lab</option>
                  <option value="IPD_final">IPD_final</option>
                  <option value="advance_receipt">advance_receipt</option>
                  <option value="credit_note">credit_note</option>
                  <option value="duplicate">duplicate</option>
                </select>
                <button
                  type="button"
                  onClick={() => void handleGenerateInvoice()}
                  className="min-h-[42px] rounded-lg border border-border bg-secondary px-4 text-xs font-semibold"
                >
                  {t("generateInvoiceBtn")}
                </button>
              </div>
              <div className="space-y-2">
                {detail.invoices.map((inv) => (
                  <div
                    key={inv.id}
                    className="flex items-center justify-between rounded border border-border px-3 py-2 text-xs"
                  >
                    <span className="font-mono font-semibold">
                      {inv.invoice_number} ({inv.invoice_type}) — {inv.net_total}
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleDownloadPdf(inv.id, inv.invoice_number)}
                      className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      <span>{t("downloadPdf")}</span>
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Counter Payment, Discount Request, Refund & Shift Closing */}
          <div className="space-y-6">
            <form
              onSubmit={handleCounterPay}
              className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm sm:grid-cols-2"
            >
              <h3 className="sm:col-span-2 text-sm font-semibold">{t("counterPayTitle")}</h3>
              <FormField id="payAmt" label={t("amount")} required>
                <input
                  id="payAmt"
                  type="number"
                  step="0.01"
                  required
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="payMode" label={t("mode")}>
                <select
                  id="payMode"
                  value={payMode}
                  onChange={(e) => setPayMode(e.target.value as typeof payMode)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                >
                  <option value="cash">{t("modeCash")}</option>
                  <option value="card">{t("modeCard")}</option>
                  <option value="upi_qr">{t("modeUpiQr")}</option>
                  <option value="insurance">{t("modeInsurance")}</option>
                </select>
              </FormField>
              <FormField id="payRef" label={t("refNumber")} className="sm:col-span-2">
                <input
                  id="payRef"
                  value={payRef}
                  onChange={(e) => setPayRef(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <label className="flex items-center gap-2 text-xs sm:col-span-2">
                <input
                  type="checkbox"
                  checked={isAdvance}
                  onChange={(e) => setIsAdvance(e.target.checked)}
                />
                <span>{t("isAdvance")}</span>
              </label>
              {Number(detail.bill.balance_due) <= 0 && (
                <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800 sm:col-span-2">
                  {t("alreadyPaidHint")}
                </p>
              )}
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  disabled={
                    submittingPay ||
                    (!isAdvance && Number(detail.bill.balance_due) <= 0)
                  }
                  className="min-h-[42px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {t("recordPaymentBtn")}
                </button>
              </div>
            </form>

            <form
              onSubmit={handleDiscountRequest}
              className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm sm:grid-cols-2"
            >
              <h3 className="sm:col-span-2 text-sm font-semibold">{t("discountReqTitle")}</h3>
              <FormField id="discType" label={t("discountType")}>
                <select
                  id="discType"
                  value={discType}
                  onChange={(e) => setDiscType(e.target.value as typeof discType)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                >
                  <option value="amount">INR</option>
                  <option value="percent">%</option>
                </select>
              </FormField>
              <FormField id="discVal" label={t("discountValue")} required>
                <input
                  id="discVal"
                  type="number"
                  step="0.01"
                  required
                  value={discValue}
                  onChange={(e) => setDiscValue(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="discReason" label={t("discountReason")} className="sm:col-span-2" required>
                <input
                  id="discReason"
                  required
                  value={discReason}
                  onChange={(e) => setDiscReason(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  className="min-h-[42px] rounded-lg border border-border bg-secondary px-4 text-xs font-semibold"
                >
                  {t("requestDiscountBtn")}
                </button>
              </div>
            </form>

            <form
              onSubmit={handleRefund}
              className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm sm:grid-cols-2"
            >
              <h3 className="sm:col-span-2 text-sm font-semibold">{t("refundTitle")}</h3>
              <FormField id="refAmt" label={t("amount")} required>
                <input
                  id="refAmt"
                  type="number"
                  step="0.01"
                  required
                  value={refundAmt}
                  onChange={(e) => setRefundAmt(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="refReason" label={t("refundReason")} required>
                <input
                  id="refReason"
                  required
                  value={refundReason}
                  onChange={(e) => setRefundReason(e.target.value)}
                  className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  className="min-h-[42px] rounded-lg bg-destructive px-4 text-xs font-semibold text-destructive-foreground"
                >
                  {t("refundBtn")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Cashier Shift Closing */}
      <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">{t("shiftTitle")}</h2>
          <button
            type="button"
            onClick={() => void handleOpenShift()}
            className="min-h-[40px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold"
          >
            {t("openShiftBtn")}
          </button>
        </div>

        <form onSubmit={handleCloseShift} className="mt-4 grid gap-3 sm:grid-cols-3">
          <FormField id="declaredCash" label={t("declaredCash")} required>
            <input
              id="declaredCash"
              type="number"
              step="0.01"
              required
              value={declaredCash}
              onChange={(e) => setDeclaredCash(e.target.value)}
              className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <FormField id="shiftNotes" label={t("shiftNotes")}>
            <input
              id="shiftNotes"
              value={shiftNotes}
              onChange={(e) => setShiftNotes(e.target.value)}
              className="min-h-[42px] w-full rounded-lg border border-input bg-background px-3 text-sm"
            />
          </FormField>
          <div className="flex items-end">
            <button
              type="submit"
              className="min-h-[42px] rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground"
            >
              {t("closeShiftBtn")}
            </button>
          </div>
        </form>

        {shifts.length > 0 && (
          <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {shifts.slice(0, 6).map((sh) => (
              <div key={sh.id} className="rounded-lg border border-border p-3 text-xs">
                <StatusBadge label={sh.status} tone={sh.status === "open" ? "info" : "success"} />
                <p className="mt-1">
                  Cash: {sh.expected_cash} | Card: {sh.expected_card} | UPI: {sh.expected_upi}
                </p>
                {sh.mismatch_amount !== null && (
                  <p className="font-semibold">Mismatch: {sh.mismatch_amount}</p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
