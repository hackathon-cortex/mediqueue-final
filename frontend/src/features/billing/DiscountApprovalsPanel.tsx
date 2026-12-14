"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { FormField } from "@/components/FormField";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type DiscountRequestRead = components["schemas"]["DiscountRequestRead"];

export function DiscountApprovalsPanel() {
  const t = useTranslations("billing");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [approvals, setApprovals] = useState<DiscountRequestRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [remarksMap, setRemarksMap] = useState<Record<string, string>>({});

  const loadApprovals = useCallback(async () => {
    setLoading(true);
    const { data } = await apiClient.GET("/api/v1/admin/approvals");
    setApprovals(data ?? []);
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadApprovals();
  }, [loadApprovals]);

  const handleDecision = async (
    discountId: string,
    decision: "approve" | "reject"
  ) => {
    const remarks = remarksMap[discountId]?.trim() || null;
    const { error } = await apiClient.PUT("/api/v1/discounts/{discount_id}/decision", {
      params: { path: { discount_id: discountId } },
      body: { decision, remarks }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("decisionSaved"), variant: "success" });
    void loadApprovals();
  };

  return (
    <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <h2 className="text-base font-semibold">{t("approvalsTitle")}</h2>
      {loading ? (
        <p className="mt-3 text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : approvals.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">{t("noApprovals")}</p>
      ) : (
        <div className="mt-4 space-y-3">
          {approvals.map((req) => (
            <div
              key={req.id}
              className="flex flex-col gap-3 rounded-lg border border-border p-4 sm:flex-row sm:items-end sm:justify-between"
            >
              <div className="space-y-1 text-xs">
                <div className="flex items-center gap-2">
                  <StatusBadge label={req.requested_role} tone="warning" />
                  <span className="font-mono font-bold">
                    {req.requested_value} ({req.discount_type})
                  </span>
                </div>
                <p className="text-sm font-medium text-foreground">{req.reason}</p>
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <FormField id={`rem-${req.id}`} label={t("remarks")}>
                  <input
                    id={`rem-${req.id}`}
                    value={remarksMap[req.id] ?? ""}
                    onChange={(e) =>
                      setRemarksMap((prev) => ({ ...prev, [req.id]: e.target.value }))
                    }
                    className="min-h-[40px] rounded-lg border border-input bg-background px-3 text-xs"
                  />
                </FormField>
                <button
                  type="button"
                  onClick={() => void handleDecision(req.id, "approve")}
                  className="min-h-[40px] rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground"
                >
                  {t("approve")}
                </button>
                <button
                  type="button"
                  onClick={() => void handleDecision(req.id, "reject")}
                  className="min-h-[40px] rounded-lg bg-destructive px-3 text-xs font-semibold text-destructive-foreground"
                >
                  {t("reject")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
