"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/Button";
import { Card, CardTitle } from "@/components/Card";
import { EmptyState } from "@/components/EmptyState";
import { Input } from "@/components/Input";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type PatientReportedUpdateRead = components["schemas"]["PatientReportedUpdateRead"];

function statusTone(status: string): StatusTone {
  if (status === "accepted") return "success";
  if (status === "rejected") return "danger";
  return "warning";
}

export function ReportedUpdatesPanel({
  canDecide,
  patientId,
  onDecided,
}: {
  canDecide: boolean;
  patientId?: string;
  onDecided?: () => void;
}) {
  const t = useTranslations("portal");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [items, setItems] = useState<PatientReportedUpdateRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadUpdates = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const { data, error } = await apiClient.GET("/api/v1/patients/reported-updates", {
        params: {
          query: {
            patient_id: patientId || undefined,
            status: "pending",
          },
        },
      });
      if (error) {
        setErrorMsg(extractApiError(error, tCommon("errorGeneric")));
        return;
      }
      setItems(data ?? []);
    } catch (err) {
      setErrorMsg(extractApiError(err, tCommon("errorGeneric")));
    } finally {
      setLoading(false);
    }
  }, [patientId, tCommon]);

  useEffect(() => {
    void loadUpdates();
  }, [loadUpdates]);

  const handleDecision = async (updateId: string, decision: "accepted" | "rejected") => {
    setBusyId(updateId);
    try {
      const { error } = await apiClient.POST(
        "/api/v1/patients/reported-updates/{update_id}/decision",
        {
          params: { path: { update_id: updateId } },
          body: {
            decision,
            review_notes: notesById[updateId]?.trim() || null,
          },
        }
      );
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error",
        });
        return;
      }
      pushToast({ title: t("updateDecidedToast"), variant: "success" });
      await loadUpdates();
      onDecided?.();
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle className="text-base">{t("reportedUpdatesTitle")}</CardTitle>
          <p className="text-xs text-muted-foreground">{t("reportedUpdatesHint")}</p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          loading={loading}
          onClick={() => void loadUpdates()}
        >
          {tCommon("refresh")}
        </Button>
      </div>

      {errorMsg && (
        <p className="text-xs font-medium text-destructive">{errorMsg}</p>
      )}

      {loading ? (
        <p className="text-xs text-muted-foreground">{tCommon("loading")}</p>
      ) : items.length === 0 ? (
        <EmptyState title={tCommon("noData")} />
      ) : (
        <div className="space-y-2.5">
          {items.map((item) => (
            <div
              key={item.id}
              className="flex flex-col gap-2 rounded-md border border-border bg-surface-subtle p-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 space-y-1 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    label={t("statusPending")}
                    tone={statusTone(item.status)}
                  />
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {new Date(item.created_at).toLocaleString()}
                  </span>
                </div>
                <pre className="max-w-full overflow-x-auto whitespace-pre-wrap font-mono text-[11px] text-foreground">
                  {JSON.stringify(item.payload_json)}
                </pre>
              </div>
              {canDecide && (
                <div className="flex flex-wrap items-center gap-2">
                  <Input
                    value={notesById[item.id] ?? ""}
                    onChange={(e) =>
                      setNotesById((prev) => ({ ...prev, [item.id]: e.target.value }))
                    }
                    placeholder={t("reviewNotesPlaceholder")}
                    className="w-44 text-xs"
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    loading={busyId === item.id}
                    onClick={() => void handleDecision(item.id, "accepted")}
                  >
                    {t("acceptUpdateBtn")}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="danger"
                    loading={busyId === item.id}
                    onClick={() => void handleDecision(item.id, "rejected")}
                  >
                    {t("rejectUpdateBtn")}
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
