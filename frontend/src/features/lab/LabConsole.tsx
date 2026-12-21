"use client";

import {
  AlertTriangle,
  CheckSquare,
  FileDown,
  FlaskConical,
  Plus,
  RefreshCw,
  Sparkles,
  Square,
  TestTube2
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, downloadApiBlob, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

type LabOrderRead = components["schemas"]["LabOrderRead"];
type LabTestCatalogRead = components["schemas"]["LabTestCatalogRead"];

const LAB_STATUS_OPTIONS = [
  "ordered",
  "sample_collected",
  "raw_entered",
  "ai_calculated",
  "verified",
  "published"
] as const;

function orderTone(st: string): StatusTone {
  switch (st) {
    case "published":
    case "verified":
      return "success";
    case "ai_calculated":
    case "raw_entered":
      return "warning";
    case "STAT":
    case "urgent":
      return "danger";
    default:
      return "info";
  }
}

function parseRawPairs(text: string): Record<string, number> {
  const out: Record<string, number> = {};
  for (const part of text.split(",")) {
    const [kRaw, vRaw] = part.split(":").map((s) => s.trim());
    if (kRaw && vRaw !== undefined && vRaw !== "") {
      const num = Number(vRaw);
      if (!Number.isNaN(num)) {
        out[kRaw] = num;
      }
    }
  }
  return out;
}

export function LabConsole() {
  const t = useTranslations("lab");
  const tMod = useTranslations("modules.lab");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWrite = hasPermission("lab:write");
  const canVerify = hasPermission("lab:verify");
  const canManageCatalog =
    hasPermission("lab:verify") || hasPermission("admin:settings");

  const [catalog, setCatalog] = useState<LabTestCatalogRead[]>([]);
  const [orders, setOrders] = useState<LabOrderRead[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Order creation form
  const [visitIdInput, setVisitIdInput] = useState("");
  const [priorityInput, setPriorityInput] = useState<"routine" | "urgent" | "STAT">(
    "routine"
  );
  const [selectedCodes, setSelectedCodes] = useState<string[]>(["LAB-RFT"]);
  const [creatingOrder, setCreatingOrder] = useState(false);

  // Sample / Barcode / Raw / AI / Verify action guards
  const [collectingSampleId, setCollectingSampleId] = useState<string | null>(null);
  const [downloadingPdfId, setDownloadingPdfId] = useState<string | null>(null);
  const [runningAiId, setRunningAiId] = useState<string | null>(null);
  const [savingRaw, setSavingRaw] = useState(false);
  const [verifyingAction, setVerifyingAction] = useState<
    "approve" | "edit_approve" | "reject" | null
  >(null);
  const [publishingId, setPublishingId] = useState<string | null>(null);

  // Result entry & verification inputs
  const [rawInput, setRawInput] = useState(
    "creatinine_mg_dl: 1.1, potassium_meq_l: 4.3, sodium_meq_l: 140, chloride_meq_l: 101, bicarbonate_meq_l: 24"
  );
  const [editedJson, setEditedJson] = useState("");
  const [rejectReason, setRejectReason] = useState("");

  // Upsert catalog modal
  const [catalogModalOpen, setCatalogModalOpen] = useState(false);
  const [catalogCode, setCatalogCode] = useState("");
  const [catalogName, setCatalogName] = useState("");
  const [catalogSampleType, setCatalogSampleType] = useState("blood");
  const [savingCatalog, setSavingCatalog] = useState(false);

  const loadAll = useCallback(
    async (st?: string) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const [catRes, ordRes] = await Promise.all([
          apiClient.GET("/api/v1/lab/catalog"),
          apiClient.GET("/api/v1/lab/orders", {
            params: { query: st ? { status: st } : {} }
          })
        ]);
        const firstError = catRes.error || ordRes.error;
        if (firstError) {
          const msg = extractApiError(firstError, tCommon("errorGeneric"));
          setErrorMsg(msg);
          pushToast({ title: msg, variant: "error" });
        }
        setCatalog(catRes.data ?? []);
        const ordList = ordRes.data ?? [];
        setOrders(ordList);
        setSelectedId((prev) =>
          prev && ordList.some((o) => o.id === prev) ? prev : (ordList[0]?.id ?? "")
        );
      } catch (err) {
        const msg = extractApiError(err, tCommon("errorGeneric"));
        setErrorMsg(msg);
        pushToast({ title: msg, variant: "error" });
      } finally {
        setLoading(false);
      }
    },
    [pushToast, tCommon]
  );

  useEffect(() => {
    void loadAll(statusFilter);
  }, [loadAll, statusFilter]);

  const selectedOrder = orders.find((o) => o.id === selectedId) ?? null;

  const handleToggleCode = (code: string) => {
    setSelectedCodes((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]
    );
  };

  const handleCreateOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || creatingOrder) return;
    if (selectedCodes.length === 0) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    if (!visitIdInput.trim()) return;

    setCreatingOrder(true);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/orders", {
        body: {
          visit_id: visitIdInput.trim(),
          priority: priorityInput,
          test_codes: selectedCodes
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("orderCreated"), variant: "success" });
      setVisitIdInput("");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCreatingOrder(false);
    }
  };

  const handleCollectSample = async (orderId: string) => {
    if (!canWrite || collectingSampleId) return;
    setCollectingSampleId(orderId);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/sample", {
        params: { path: { order_id: orderId } },
        body: {}
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("sampleCollected"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setCollectingSampleId(null);
    }
  };

  const handleDownloadBarcode = async (orderId: string) => {
    if (downloadingPdfId) return;
    setDownloadingPdfId(orderId);
    try {
      const blob = await downloadApiBlob(`/api/v1/lab/orders/${orderId}/barcode-pdf`);
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener,noreferrer");
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setDownloadingPdfId(null);
    }
  };

  const handleSubmitRaw = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWrite || !selectedOrder || savingRaw) return;
    const parsed = parseRawPairs(rawInput);
    if (Object.keys(parsed).length === 0) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setSavingRaw(true);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/results", {
        params: { path: { order_id: selectedOrder.id } },
        body: { raw_values: parsed }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("rawSaved"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingRaw(false);
    }
  };

  const handleRunAi = async (orderId: string) => {
    if (!canWrite || runningAiId) return;
    setRunningAiId(orderId);
    try {
      const { error } = await apiClient.POST("/api/v1/ai/results/calculate", {
        body: { lab_order_id: orderId }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("aiCalculated"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setRunningAiId(null);
    }
  };

  const handleVerify = async (action: "approve" | "edit_approve" | "reject") => {
    if (!canVerify || !selectedOrder || verifyingAction || publishingId) return;
    let editedObj: Record<string, unknown> | undefined;
    if (action === "edit_approve" && editedJson.trim()) {
      try {
        editedObj = JSON.parse(editedJson) as Record<string, unknown>;
      } catch {
        pushToast({ title: tCommon("errorGeneric"), variant: "error" });
        return;
      }
    }
    setVerifyingAction(action);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/verify", {
        params: { path: { order_id: selectedOrder.id } },
        body: {
          action,
          edited_values: editedObj,
          rejection_reason:
            action === "reject" ? rejectReason.trim() || undefined : undefined,
          rejection_action: action === "reject" ? "reenter" : undefined
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("verifiedSuccess"), variant: "success" });
      setRejectReason("");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setVerifyingAction(null);
    }
  };

  const handlePublish = async (orderId: string) => {
    if (!canVerify || verifyingAction || publishingId) return;
    setPublishingId(orderId);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/publish", {
        params: { path: { order_id: orderId } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("publishedSuccess"), variant: "success" });
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setPublishingId(null);
    }
  };

  const handleSaveCatalog = async (e: FormEvent) => {
    e.preventDefault();
    if (!canManageCatalog || savingCatalog) return;
    if (!catalogCode.trim() || !catalogName.trim()) return;

    setSavingCatalog(true);
    try {
      const { error } = await apiClient.POST("/api/v1/lab/catalog", {
        body: {
          code: catalogCode.trim().toUpperCase(),
          name: catalogName.trim(),
          sample_type: catalogSampleType.trim() || "blood",
          price: "300.00",
          tax_percent: "0.00",
          formula_type: "none"
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("catalogSavedToast"), variant: "success" });
      setCatalogModalOpen(false);
      setCatalogCode("");
      setCatalogName("");
      setCatalogSampleType("blood");
      await loadAll(statusFilter);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setSavingCatalog(false);
    }
  };

  const verifyBusy = Boolean(verifyingAction || publishingId);

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            <div className="w-full sm:w-44">
              <Select
                aria-label={t("statusFilter")}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">{t("statusFilter")}</option>
                {LAB_STATUS_OPTIONS.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </Select>
            </div>
            {canManageCatalog ? (
              <Button
                variant="outline"
                size="md"
                leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
                onClick={() => setCatalogModalOpen(true)}
              >
                {t("addCatalogTitle")}
              </Button>
            ) : null}
            <Button
              variant="outline"
              size="md"
              loading={loading}
              disabled={loading}
              leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              onClick={() => void loadAll(statusFilter)}
            >
              {tCommon("refresh")}
            </Button>
          </div>
        }
      />

      {errorMsg ? (
        <div
          role="alert"
          className="rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          {errorMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-4 lg:col-span-5">
          {canWrite ? (
            <form
              onSubmit={(e) => void handleCreateOrder(e)}
              className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle"
            >
              <h2 className="text-sm font-semibold text-foreground">{t("orderTab")}</h2>
              <FormField id="lab-visit-id" label={t("visitId")} required>
                <Input
                  id="lab-visit-id"
                  value={visitIdInput}
                  onChange={(e) => setVisitIdInput(e.target.value)}
                  required
                />
              </FormField>
              <FormField id="lab-priority" label={t("priority")}>
                <Select
                  id="lab-priority"
                  value={priorityInput}
                  onChange={(e) =>
                    setPriorityInput(e.target.value as "routine" | "urgent" | "STAT")
                  }
                >
                  <option value="routine">routine</option>
                  <option value="urgent">urgent</option>
                  <option value="STAT">STAT</option>
                </Select>
              </FormField>
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-muted-foreground">
                  {t("catalogTitle")}
                </p>
                {catalog.length === 0 ? (
                  <p className="text-xs text-muted-foreground">{tCommon("noData")}</p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {catalog.map((cat) => {
                      const checked = selectedCodes.includes(cat.code);
                      return (
                        <Button
                          key={cat.code}
                          type="button"
                          role="checkbox"
                          aria-checked={checked}
                          size="sm"
                          variant={checked ? "secondary" : "outline"}
                          disabled={creatingOrder}
                          onClick={() => handleToggleCode(cat.code)}
                          leftIcon={
                            checked ? (
                              <CheckSquare
                                className="h-4 w-4 text-primary"
                                aria-hidden="true"
                              />
                            ) : (
                              <Square
                                className="h-4 w-4 text-muted-foreground"
                                aria-hidden="true"
                              />
                            )
                          }
                          className="font-mono text-xs"
                        >
                          {cat.code}
                        </Button>
                      );
                    })}
                  </div>
                )}
              </div>
              <Button
                type="submit"
                fullWidth
                loading={creatingOrder}
                disabled={creatingOrder}
              >
                {t("createOrderBtn")}
              </Button>
            </form>
          ) : null}

          <div className="rounded-lg border border-border bg-card p-4 shadow-subtle">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">
                {t("worklistTitle")}
              </h2>
              <Badge tone="neutral">{orders.length}</Badge>
            </div>
            {loading ? (
              <p className="py-4 text-sm text-muted-foreground">{tCommon("loading")}</p>
            ) : orders.length === 0 ? (
              <EmptyState
                icon={<TestTube2 className="h-5 w-5" aria-hidden="true" />}
                title={t("noOrders")}
              />
            ) : (
              <ul className="space-y-2">
                {orders.map((ord) => {
                  const isSelected = ord.id === selectedId;
                  return (
                    <li key={ord.id}>
                      <Button
                        type="button"
                        variant={isSelected ? "secondary" : "outline"}
                        fullWidth
                        onClick={() => setSelectedId(ord.id)}
                        className={cn(
                          "h-auto flex-col items-stretch justify-start gap-1.5 p-3 text-left font-normal",
                          isSelected && "border-primary bg-accent/50"
                        )}
                      >
                        <div className="flex w-full items-center justify-between gap-2">
                          <span className="min-w-0 truncate font-mono text-sm font-semibold text-foreground">
                            {ord.order_code} · {ord.patient_code}
                          </span>
                          <StatusBadge
                            label={ord.priority}
                            tone={orderTone(ord.priority)}
                          />
                        </div>
                        <div className="flex w-full items-center justify-between gap-2 text-xs text-muted-foreground">
                          <span className="min-w-0 truncate">
                            {ord.tests_json.map((x) => String(x.code)).join(", ")}
                          </span>
                          <StatusBadge label={ord.status} tone={orderTone(ord.status)} />
                        </div>
                      </Button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="min-w-0 space-y-4 lg:col-span-7">
          {selectedOrder ? (
            <>
              {selectedOrder.result?.has_critical_unverified ? (
                <div
                  role="alert"
                  className="flex items-start gap-3 rounded-lg border-2 border-status-danger-border bg-status-danger-bg p-4 text-status-danger-fg"
                >
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-sm font-bold">{t("unverifiedBanner")}</p>
                    <p className="mt-1 break-words text-xs">
                      {selectedOrder.result.critical_flags.join("; ")}
                    </p>
                  </div>
                </div>
              ) : null}

              <div className="rounded-lg border border-border bg-card p-4 shadow-subtle">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="break-words font-mono text-base font-bold text-foreground">
                      {selectedOrder.order_code} ({selectedOrder.patient_code})
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      {selectedOrder.sample_id ?? "—"}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {canWrite ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={collectingSampleId === selectedOrder.id}
                        disabled={Boolean(collectingSampleId)}
                        onClick={() => void handleCollectSample(selectedOrder.id)}
                      >
                        {t("collectSampleBtn")}
                      </Button>
                    ) : null}
                    <Button
                      variant="outline"
                      size="sm"
                      loading={downloadingPdfId === selectedOrder.id}
                      disabled={Boolean(downloadingPdfId)}
                      leftIcon={<FileDown className="h-4 w-4" aria-hidden="true" />}
                      onClick={() => void handleDownloadBarcode(selectedOrder.id)}
                    >
                      {t("barcodePdfBtn")}
                    </Button>
                    {canWrite ? (
                      <Button
                        variant="primary"
                        size="sm"
                        loading={runningAiId === selectedOrder.id}
                        disabled={Boolean(runningAiId)}
                        leftIcon={<Sparkles className="h-4 w-4" aria-hidden="true" />}
                        onClick={() => void handleRunAi(selectedOrder.id)}
                      >
                        {t("runAiBtn")}
                      </Button>
                    ) : null}
                  </div>
                </div>
              </div>

              {canWrite ? (
                <form
                  onSubmit={(e) => void handleSubmitRaw(e)}
                  className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle"
                >
                  <h3 className="text-sm font-semibold text-foreground">
                    {t("rawEntryTitle")}
                  </h3>
                  <Textarea
                    rows={2}
                    value={rawInput}
                    onChange={(e) => setRawInput(e.target.value)}
                    placeholder={t("rawPlaceholder")}
                    className="font-mono text-xs"
                  />
                  <Button
                    type="submit"
                    size="sm"
                    loading={savingRaw}
                    disabled={savingRaw}
                  >
                    {t("submitRawBtn")}
                  </Button>
                </form>
              ) : null}

              {selectedOrder.result ? (
                <div className="grid grid-cols-1 gap-4 rounded-lg border border-border bg-card p-4 shadow-subtle md:grid-cols-3">
                  <div className="min-w-0">
                    <h4 className="mb-1.5 text-xs font-semibold uppercase text-muted-foreground">
                      {t("rawCol")}
                    </h4>
                    <pre className="overflow-x-auto rounded-md border border-border bg-surface-subtle p-2.5 font-mono text-xs text-foreground">
                      {JSON.stringify(selectedOrder.result.raw_values, null, 2)}
                    </pre>
                  </div>
                  <div className="min-w-0">
                    <h4 className="mb-1.5 text-xs font-semibold uppercase text-muted-foreground">
                      {t("aiCol")} ({selectedOrder.result.ai_model_version ?? "—"})
                    </h4>
                    <pre className="overflow-x-auto rounded-md border border-status-info-border bg-status-info-bg p-2.5 font-mono text-xs text-status-info-fg">
                      {JSON.stringify(selectedOrder.result.ai_outputs, null, 2)}
                    </pre>
                  </div>
                  <div className="min-w-0">
                    <h4 className="mb-1.5 text-xs font-semibold uppercase text-muted-foreground">
                      {t("finalCol")}
                    </h4>
                    <pre className="overflow-x-auto rounded-md border border-status-success-border bg-status-success-bg p-2.5 font-mono text-xs text-status-success-fg">
                      {JSON.stringify(selectedOrder.result.final_values ?? {}, null, 2)}
                    </pre>
                  </div>
                </div>
              ) : null}

              {canVerify ? (
                <div className="space-y-3 rounded-lg border border-border bg-card p-4 shadow-subtle">
                  <h3 className="text-sm font-semibold text-foreground">
                    {t("verifyTitle")}
                  </h3>
                  <FormField id="lab-edited-json" label={t("editedJsonLabel")}>
                    <Input
                      id="lab-edited-json"
                      value={editedJson}
                      onChange={(e) => setEditedJson(e.target.value)}
                      placeholder='{"potassium_meq_l": 4.8}'
                      className="font-mono text-xs"
                    />
                  </FormField>
                  <FormField id="lab-reject-reason" label={t("rejectionReason")}>
                    <Input
                      id="lab-reject-reason"
                      value={rejectReason}
                      onChange={(e) => setRejectReason(e.target.value)}
                    />
                  </FormField>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      loading={verifyingAction === "approve"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("approve")}
                    >
                      {t("approveBtn")}
                    </Button>
                    <Button
                      variant="warning"
                      size="sm"
                      loading={verifyingAction === "edit_approve"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("edit_approve")}
                    >
                      {t("editApproveBtn")}
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      loading={verifyingAction === "reject"}
                      disabled={verifyBusy}
                      onClick={() => void handleVerify("reject")}
                    >
                      {t("rejectBtn")}
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={publishingId === selectedOrder.id}
                      disabled={verifyBusy}
                      onClick={() => void handlePublish(selectedOrder.id)}
                      className="sm:ml-auto"
                    >
                      {t("publishBtn")}
                    </Button>
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <div className="space-y-4 rounded-lg border border-border bg-card p-4 shadow-subtle">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-foreground">
                  {t("catalogTitle")} ({catalog.length})
                </h3>
                {canManageCatalog ? (
                  <Button
                    variant="outline"
                    size="sm"
                    leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setCatalogModalOpen(true)}
                  >
                    {t("addCatalogTitle")}
                  </Button>
                ) : null}
              </div>
              {catalog.length === 0 ? (
                <EmptyState
                  icon={<FlaskConical className="h-5 w-5" aria-hidden="true" />}
                  title={tCommon("noData")}
                />
              ) : (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {catalog.map((cat) => (
                    <div
                      key={cat.id}
                      className="flex min-w-0 items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-mono text-xs font-semibold text-foreground">
                          {cat.code}
                        </p>
                        <p className="truncate text-xs text-muted-foreground">
                          {cat.name}
                        </p>
                      </div>
                      <Badge tone="info">{cat.sample_type}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <Modal
        open={catalogModalOpen}
        onClose={() => {
          if (!savingCatalog) setCatalogModalOpen(false);
        }}
        title={t("addCatalogTitle")}
        footer={
          <>
            <Button
              variant="outline"
              disabled={savingCatalog}
              onClick={() => setCatalogModalOpen(false)}
            >
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              form="lab-catalog-form"
              loading={savingCatalog}
              disabled={savingCatalog}
            >
              {t("addCatalogBtn")}
            </Button>
          </>
        }
      >
        <form
          id="lab-catalog-form"
          onSubmit={(e) => void handleSaveCatalog(e)}
          className="space-y-4"
        >
          <FormField id="lab-cat-code" label={t("testCodeLabel")} required>
            <Input
              id="lab-cat-code"
              value={catalogCode}
              onChange={(e) => setCatalogCode(e.target.value)}
              minLength={2}
              maxLength={48}
              required
            />
          </FormField>
          <FormField id="lab-cat-name" label={t("testNameLabel")} required>
            <Input
              id="lab-cat-name"
              value={catalogName}
              onChange={(e) => setCatalogName(e.target.value)}
              minLength={2}
              maxLength={200}
              required
            />
          </FormField>
          <FormField id="lab-cat-sample" label={t("sampleTypeLabel")}>
            <Input
              id="lab-cat-sample"
              value={catalogSampleType}
              onChange={(e) => setCatalogSampleType(e.target.value)}
              maxLength={64}
            />
          </FormField>
        </form>
      </Modal>
    </div>
  );
}
