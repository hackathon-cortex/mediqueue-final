"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type DiscountRequestRead = components["schemas"]["DiscountRequestRead"];

export function DiscountApprovalsPanel() {
  const t = useTranslations("billing");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canApprove = hasPermission("billing:discount_approve");

  const [approvals, setApprovals] = useState<DiscountRequestRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [remarksMap, setRemarksMap] = useState<Record<string, string>>({});

  const loadApprovals = useCallback(async () => {
    if (!canApprove) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const { data, error } = await apiClient.GET("/api/v1/admin/approvals");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setApprovals(data ?? []);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setLoading(false);
    }
  }, [canApprove, pushToast, tCommon]);

  useEffect(() => {
    void loadApprovals();
  }, [loadApprovals]);

  const handleDecision = async (
    discountId: string,
    decision: "approve" | "reject"
  ) => {
    if (!canApprove || decidingId) return;
    setDecidingId(discountId);
    try {
      const remarks = remarksMap[discountId]?.trim() || null;
      const { error } = await apiClient.PUT("/api/v1/discounts/{discount_id}/decision", {
        params: { path: { discount_id: discountId } },
        body: { decision, remarks }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("decisionSaved"), variant: "success" });
      await loadApprovals();
    } finally {
      setDecidingId(null);
    }
  };

  if (!canApprove) {
    return null;
  }

  return (
    <section className="rounded-xl border border-border bg-card p-5 shadow-subtle">
      <h2 className="text-base font-semibold text-foreground">{t("approvalsTitle")}</h2>
      {loading ? (
        <p className="mt-3 text-sm text-tertiary">{tCommon("loading")}</p>
      ) : approvals.length === 0 ? (
        <EmptyState title={t("noApprovals")} className="mt-4 py-6" />
      ) : (
        <div className="mt-4 space-y-3">
          {approvals.map((req) => (
            <div
              key={req.id}
              className="flex flex-col gap-3 rounded-lg border border-border bg-surface-subtle/40 p-4 sm:flex-row sm:items-end sm:justify-between"
            >
              <div className="min-w-0 space-y-1 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge label={req.requested_role} tone="warning" />
                  <span className="font-mono font-bold text-foreground">
                    {req.requested_value} ({req.discount_type})
                  </span>
                </div>
                <p className="text-sm font-medium text-foreground">{req.reason}</p>
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <FormField id={`rem-${req.id}`} label={t("remarks")} className="min-w-0">
                  <Input
                    id={`rem-${req.id}`}
                    value={remarksMap[req.id] ?? ""}
                    onChange={(e) =>
                      setRemarksMap((prev) => ({ ...prev, [req.id]: e.target.value }))
                    }
                  />
                </FormField>
                <Button
                  variant="primary"
                  size="sm"
                  loading={decidingId === req.id}
                  disabled={decidingId !== null}
                  onClick={() => void handleDecision(req.id, "approve")}
                >
                  {t("approve")}
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  loading={decidingId === req.id}
                  disabled={decidingId !== null}
                  onClick={() => void handleDecision(req.id, "reject")}
                >
                  {t("reject")}
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
