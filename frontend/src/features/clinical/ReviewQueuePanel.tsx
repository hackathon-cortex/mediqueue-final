"use client";

import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type ReportReviewRead = components["schemas"]["ReportReviewRead"];
type ReportTrendResponse = components["schemas"]["ReportTrendResponse"];

function outcomeTone(isCritical: boolean, status: string): StatusTone {
  if (status === "reviewed") return "success";
  if (isCritical) return "danger";
  return "warning";
}

export function ReviewQueuePanel({ doctorId }: { doctorId: string }) {
  const t = useTranslations("clinical");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [reviews, setReviews] = useState<ReportReviewRead[]>([]);
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [trends, setTrends] = useState<ReportTrendResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    const { data } = await apiClient.GET("/api/v1/review-queue", {
      params: { query: doctorId ? { doctor: doctorId } : {} }
    });
    setReviews(data ?? []);
    setLoading(false);
  }, [doctorId]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const handleMarkReviewed = async (reportId: string) => {
    const { error } = await apiClient.POST("/api/v1/reports/{report_id}/review", {
      params: { path: { report_id: reportId } },
      body: { review_notes: notesById[reportId]?.trim() || undefined }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("reviewedSaved"), variant: "success" });
    await loadQueue();
  };

  const handleViewTrends = async (patientId: string) => {
    const { data, error } = await apiClient.GET("/api/v1/reports/trends", {
      params: { query: { patient_id: patientId } }
    });
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setTrends(data);
  };

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold">{t("reviewQueueTitle")}</h2>
        <button
          type="button"
          onClick={() => void loadQueue()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {tCommon("refresh")}
        </button>
      </div>

      {loading ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : reviews.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("noReviews")}</p>
      ) : (
        <div className="space-y-3">
          {reviews.map((rev) => (
            <div key={rev.id} className="rounded-lg border border-border p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-mono font-semibold">
                  {rev.order_code} · {rev.report_type.toUpperCase()} · {rev.routing_outcome}
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge
                    label={rev.status}
                    tone={outcomeTone(rev.is_critical, rev.status)}
                  />
                  <button
                    type="button"
                    onClick={() => void handleViewTrends(rev.patient_id)}
                    className="rounded border border-border px-2.5 py-1 text-xs font-medium hover:bg-muted"
                  >
                    {t("viewTrendsBtn")}
                  </button>
                </div>
              </div>
              {rev.critical_flags.length > 0 ? (
                <p className="mt-1 text-xs font-medium text-rose-600">
                  {rev.critical_flags.join("; ")}
                </p>
              ) : null}
              {rev.status === "pending" ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  <input
                    value={notesById[rev.report_id] ?? ""}
                    onChange={(e) =>
                      setNotesById((prev) => ({ ...prev, [rev.report_id]: e.target.value }))
                    }
                    placeholder={t("reviewNotes")}
                    className="flex-1 rounded border border-input bg-background px-2.5 py-1.5 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void handleMarkReviewed(rev.report_id)}
                    className="rounded bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground"
                  >
                    {t("markReviewedBtn")}
                  </button>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}

      {trends ? (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50/50 p-4">
          <h3 className="mb-2 text-xs font-semibold uppercase text-indigo-900">
            {t("trendsTitle")}
          </h3>
          <pre className="overflow-auto rounded bg-white p-2 text-xs">
            {JSON.stringify(trends.numeric_deltas, null, 2)}
          </pre>
        </div>
      ) : null}
    </div>
  );
}
