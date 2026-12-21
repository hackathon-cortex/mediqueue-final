"use client";

import { AlertTriangle, FileDown, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, getStoredTokens } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type LabOrderRead = components["schemas"]["LabOrderRead"];
type LabTestCatalogRead = components["schemas"]["LabTestCatalogRead"];

const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/api\/v1\/?$/, "");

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
  const { user, hasPermission } = useAuth();
  const { pushToast } = useToast();

  const [catalog, setCatalog] = useState<LabTestCatalogRead[]>([]);
  const [orders, setOrders] = useState<LabOrderRead[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [visitIdInput, setVisitIdInput] = useState("");
  const [priorityInput, setPriorityInput] = useState<"routine" | "urgent" | "STAT">("routine");
  const [selectedCodes, setSelectedCodes] = useState<string[]>(["LAB-RFT"]);

  const [rawInput, setRawInput] = useState(
    "creatinine_mg_dl: 1.1, potassium_meq_l: 4.3, sodium_meq_l: 140, chloride_meq_l: 101, bicarbonate_meq_l: 24"
  );
  const [editedJson, setEditedJson] = useState("");
  const [rejectReason, setRejectReason] = useState("");

  const loadAll = useCallback(
    async (st?: string) => {
      setLoading(true);
      setErrorMsg(null);
      const [catRes, ordRes] = await Promise.all([
        apiClient.GET("/api/v1/lab/catalog"),
        apiClient.GET("/api/v1/lab/orders", {
          params: { query: st ? { status: st } : {} }
        })
      ]);
      if (catRes.error || ordRes.error) {
        setErrorMsg(tCommon("errorGeneric"));
      }
      setCatalog(catRes.data ?? []);
      const ordList = ordRes.data ?? [];
      setOrders(ordList);
      setSelectedId((prev) =>
        prev && ordList.some((o) => o.id === prev) ? prev : (ordList[0]?.id ?? "")
      );
      setLoading(false);
    },
    [tCommon]
  );

  useEffect(() => {
    void loadAll(statusFilter);
  }, [loadAll, statusFilter]);

  const selectedOrder = orders.find((o) => o.id === selectedId) ?? null;

  const handleCreateOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (!visitIdInput.trim() || selectedCodes.length === 0) return;
    const { error } = await apiClient.POST("/api/v1/lab/orders", {
      body: {
        visit_id: visitIdInput.trim(),
        priority: priorityInput,
        test_codes: selectedCodes
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("orderCreated"), variant: "success" });
    setVisitIdInput("");
    await loadAll(statusFilter);
  };

  const handleCollectSample = async (orderId: string) => {
    const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/sample", {
      params: { path: { order_id: orderId } },
      body: {}
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("sampleCollected"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleDownloadBarcode = async (orderId: string) => {
    const tokens = getStoredTokens();
    const res = await fetch(`${API_BASE}/api/v1/lab/orders/${orderId}/barcode-pdf`, {
      headers: tokens?.accessToken ? { Authorization: `Bearer ${tokens.accessToken}` } : {}
    });
    if (!res.ok) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const handleSubmitRaw = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedOrder) return;
    const parsed = parseRawPairs(rawInput);
    if (Object.keys(parsed).length === 0) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/results", {
      params: { path: { order_id: selectedOrder.id } },
      body: { raw_values: parsed }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("rawSaved"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleRunAi = async (orderId: string) => {
    const { error } = await apiClient.POST("/api/v1/ai/results/calculate", {
      body: { lab_order_id: orderId }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("aiCalculated"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handleVerify = async (action: "approve" | "edit_approve" | "reject") => {
    if (!selectedOrder) return;
    let editedObj: Record<string, unknown> | undefined;
    if (action === "edit_approve" && editedJson.trim()) {
      try {
        editedObj = JSON.parse(editedJson) as Record<string, unknown>;
      } catch {
        pushToast({ title: tCommon("errorGeneric"), variant: "error" });
        return;
      }
    }
    const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/verify", {
      params: { path: { order_id: selectedOrder.id } },
      body: {
        action,
        edited_values: editedObj,
        rejection_reason: action === "reject" ? rejectReason : undefined,
        rejection_action: action === "reject" ? "reenter" : undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("verifiedSuccess"), variant: "success" });
    await loadAll(statusFilter);
  };

  const handlePublish = async (orderId: string) => {
    const { error } = await apiClient.POST("/api/v1/lab/orders/{order_id}/publish", {
      params: { path: { order_id: orderId } }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("publishedSuccess"), variant: "success" });
    await loadAll(statusFilter);
  };

  const canOrder = user?.role === "doctor";
  const canVerify = hasPermission("lab:verify");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex items-center gap-2">
            <select
              aria-label={t("statusFilter")}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">{t("statusFilter")}</option>
              <option value="ordered">ordered</option>
              <option value="sample_collected">sample_collected</option>
              <option value="raw_entered">raw_entered</option>
              <option value="ai_calculated">ai_calculated</option>
              <option value="verified">verified</option>
              <option value="published">published</option>
            </select>
            <button
              type="button"
              onClick={() => void loadAll(statusFilter)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50"
            >
              <RefreshCw className="h-4 w-4" />
              {tCommon("refresh")}
            </button>
          </div>
        }
      />

      {errorMsg ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {errorMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-5">
          {canOrder ? (
            <form
              onSubmit={(e) => void handleCreateOrder(e)}
              className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            >
              <h2 className="text-sm font-semibold text-slate-900">{t("orderTab")}</h2>
              <FormField id="lab-visit-id" label={t("visitId")}>
                <input
                  id="lab-visit-id"
                  value={visitIdInput}
                  onChange={(e) => setVisitIdInput(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </FormField>
              <FormField id="lab-priority" label={t("priority")}>
                <select
                  id="lab-priority"
                  value={priorityInput}
                  onChange={(e) => setPriorityInput(e.target.value as "routine" | "urgent" | "STAT")}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="routine">routine</option>
                  <option value="urgent">urgent</option>
                  <option value="STAT">STAT</option>
                </select>
              </FormField>
              <div className="flex flex-wrap gap-2">
                {catalog.map((cat) => {
                  const checked = selectedCodes.includes(cat.code);
                  return (
                    <label
                      key={cat.code}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) =>
                          setSelectedCodes((prev) =>
                            e.target.checked
                              ? [...prev, cat.code]
                              : prev.filter((c) => c !== cat.code)
                          )
                        }
                      />
                      {cat.code}
                    </label>
                  );
                })}
              </div>
              <button
                type="submit"
                className="w-full rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700"
              >
                {t("createOrderBtn")}
              </button>
            </form>
          ) : null}

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">{t("worklistTitle")}</h2>
            {loading ? (
              <p className="text-sm text-slate-500">{tCommon("loading")}</p>
            ) : orders.length === 0 ? (
              <p className="text-sm text-slate-500">{t("noOrders")}</p>
            ) : (
              <ul className="space-y-2">
                {orders.map((ord) => (
                  <li key={ord.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(ord.id)}
                      className={`w-full rounded-lg border p-3 text-left transition ${
                        ord.id === selectedId
                          ? "border-teal-500 bg-teal-50/60"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-sm font-semibold text-slate-900">
                          {ord.order_code} · {ord.patient_code}
                        </span>
                        <StatusBadge label={ord.priority} tone={orderTone(ord.priority)} />
                      </div>
                      <div className="mt-1 flex items-center justify-between text-xs text-slate-600">
                        <span>{ord.tests_json.map((x) => String(x.code)).join(", ")}</span>
                        <StatusBadge label={ord.status} tone={orderTone(ord.status)} />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-7">
          {selectedOrder ? (
            <>
              {selectedOrder.result?.has_critical_unverified ? (
                <div className="flex items-start gap-3 rounded-xl border-2 border-rose-500 bg-rose-50 p-4 text-rose-900">
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
                  <div>
                    <p className="text-sm font-bold">{t("unverifiedBanner")}</p>
                    <p className="mt-1 text-xs">{selectedOrder.result.critical_flags.join("; ")}</p>
                  </div>
                </div>
              ) : null}

              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="font-mono text-base font-bold text-slate-900">
                      {selectedOrder.order_code} ({selectedOrder.patient_code})
                    </h3>
                    <p className="text-xs text-slate-500">{selectedOrder.sample_id ?? "—"}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void handleCollectSample(selectedOrder.id)}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      {t("collectSampleBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDownloadBarcode(selectedOrder.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <FileDown className="h-3.5 w-3.5" />
                      {t("barcodePdfBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleRunAi(selectedOrder.id)}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                    >
                      {t("runAiBtn")}
                    </button>
                  </div>
                </div>
              </div>

              <form
                onSubmit={(e) => void handleSubmitRaw(e)}
                className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <h3 className="text-sm font-semibold text-slate-900">{t("rawEntryTitle")}</h3>
                <textarea
                  rows={2}
                  value={rawInput}
                  onChange={(e) => setRawInput(e.target.value)}
                  placeholder={t("rawPlaceholder")}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
                <button
                  type="submit"
                  className="rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700"
                >
                  {t("submitRawBtn")}
                </button>
              </form>

              {selectedOrder.result ? (
                <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-3">
                  <div>
                    <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">
                      {t("rawCol")}
                    </h4>
                    <pre className="overflow-auto rounded bg-slate-50 p-2 text-xs">
                      {JSON.stringify(selectedOrder.result.raw_values, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">
                      {t("aiCol")} ({selectedOrder.result.ai_model_version ?? "—"})
                    </h4>
                    <pre className="overflow-auto rounded bg-indigo-50 p-2 text-xs">
                      {JSON.stringify(selectedOrder.result.ai_outputs, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">
                      {t("finalCol")}
                    </h4>
                    <pre className="overflow-auto rounded bg-emerald-50 p-2 text-xs">
                      {JSON.stringify(selectedOrder.result.final_values ?? {}, null, 2)}
                    </pre>
                  </div>
                </div>
              ) : null}

              {canVerify ? (
                <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h3 className="text-sm font-semibold text-slate-900">{t("verifyTitle")}</h3>
                  <FormField id="lab-edited-json" label={t("editedJsonLabel")}>
                    <input
                      id="lab-edited-json"
                      value={editedJson}
                      onChange={(e) => setEditedJson(e.target.value)}
                      placeholder='{"potassium_meq_l": 4.8}'
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </FormField>
                  <FormField id="lab-reject-reason" label={t("rejectionReason")}>
                    <input
                      id="lab-reject-reason"
                      value={rejectReason}
                      onChange={(e) => setRejectReason(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </FormField>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void handleVerify("approve")}
                      className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      {t("approveBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleVerify("edit_approve")}
                      className="rounded-lg bg-amber-600 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-700"
                    >
                      {t("editApproveBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleVerify("reject")}
                      className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-semibold text-white hover:bg-rose-700"
                    >
                      {t("rejectBtn")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handlePublish(selectedOrder.id)}
                      className="ml-auto rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      {t("publishBtn")}
                    </button>
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
              {t("catalogTitle")} ({catalog.length})
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
