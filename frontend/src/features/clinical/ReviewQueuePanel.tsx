"use client";

import { ClipboardCheck, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Input } from "@/components/Input";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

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
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteClinical = hasPermission("clinical:write");

  const [reviews, setReviews] = useState<ReportReviewRead[]>([]);
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [trends, setTrends] = useState<ReportTrendResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [reviewingReportId, setReviewingReportId] = useState<string | null>(null);
  const [trendsPatientId, setTrendsPatientId] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    const { data, error } = await apiClient.GET("/api/v1/review-queue", {
      params: { query: doctorId ? { doctor: doctorId } : {} }
    });
    if (error) {
      const msg = extractApiError(error, tCommon("errorGeneric"));
      setErrorMsg(msg);
      pushToast({ title: msg, variant: "error" });
    }
    setReviews(data ?? []);
    setLoading(false);
  }, [doctorId, pushToast, tCommon]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const { status: wsStatus } = useWebSocket("/ws/queue", {
    onMessage: () => {
      void loadQueue();
    },
    onReconnect: () => {
      void loadQueue();
    }
  });

  const handleMarkReviewed = async (reportId: string) => {
    if (!canWriteClinical || reviewingReportId) return;
    setReviewingReportId(reportId);
    const { error } = await apiClient.POST("/api/v1/reports/{report_id}/review", {
      params: { path: { report_id: reportId } },
      body: { review_notes: notesById[reportId]?.trim() || undefined }
    });
    setReviewingReportId(null);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: t("reviewedSaved"), variant: "success" });
    await loadQueue();
  };

  const handleViewTrends = async (patientId: string) => {
    if (trendsPatientId) return;
    setTrendsPatientId(patientId);
    const { data, error } = await apiClient.GET("/api/v1/reports/trends", {
      params: { query: { patient_id: patientId } }
    });
    setTrendsPatientId(null);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setTrends(data);
  };

  return (
    <div className="space-y-4 rounded-lg border border-border bg-card p-5 shadow-subtle">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-foreground">
          {t("reviewQueueTitle")}
        </h2>
        <Button
          variant="outline"
          size="sm"
          loading={loading}
          onClick={() => void loadQueue()}
          leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          {tCommon("refresh")}
        </Button>
      </div>

      <WsStatusBanner status={wsStatus} />

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          {errorMsg}
        </div>
      )}

      {loading && reviews.length === 0 ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : reviews.length === 0 ? (
        <EmptyState
          icon={<ClipboardCheck className="h-5 w-5" aria-hidden="true" />}
          title={t("noReviews")}
          className="py-6"
        />
      ) : (
        <div className="space-y-3">
          {reviews.map((rev) => (
            <div
              key={rev.id}
              className="rounded-lg border border-border bg-surface-subtle p-3 text-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 font-mono font-semibold text-foreground">
                  {rev.order_code} · {rev.report_type.toUpperCase()} ·{" "}
                  {rev.routing_outcome}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    label={rev.status}
                    tone={outcomeTone(rev.is_critical, rev.status)}
                  />
                  <Button
                    variant="outline"
                    size="sm"
                    loading={trendsPatientId === rev.patient_id}
                    disabled={Boolean(trendsPatientId)}
                    onClick={() => void handleViewTrends(rev.patient_id)}
                  >
                    {t("viewTrendsBtn")}
                  </Button>
                </div>
              </div>
              {rev.critical_flags.length > 0 && (
                <p className="mt-1.5 text-xs font-medium text-status-danger-fg">
                  {rev.critical_flags.join("; ")}
                </p>
              )}
              {rev.status === "pending" && canWriteClinical && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <div className="min-w-[180px] flex-1">
                    <Input
                      value={notesById[rev.report_id] ?? ""}
                      onChange={(e) =>
                        setNotesById((prev) => ({
                          ...prev,
                          [rev.report_id]: e.target.value
                        }))
                      }
                      placeholder={t("reviewNotes")}
                      aria-label={t("reviewNotes")}
                    />
                  </div>
                  <Button
                    size="sm"
                    loading={reviewingReportId === rev.report_id}
                    disabled={Boolean(reviewingReportId)}
                    onClick={() => void handleMarkReviewed(rev.report_id)}
                  >
                    {t("markReviewedBtn")}
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {trends && (
        <div className="rounded-lg border border-status-info-border bg-status-info-bg p-4">
          <h3 className="mb-2 text-xs font-semibold uppercase text-status-info-fg">
            {t("trendsTitle")}
          </h3>
          <pre className="overflow-auto rounded-md border border-border bg-card p-3 text-xs text-foreground">
            {JSON.stringify(trends.numeric_deltas, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
