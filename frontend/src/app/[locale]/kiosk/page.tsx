"use client";

import { Clock, LogIn, RefreshCw, UserCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { Link } from "@/lib/i18n";
import { useWebSocket } from "@/lib/ws";

type QueueTokenRead = components["schemas"]["QueueTokenRead"];

function tokenTone(status: string): StatusTone {
  if (status === "called" || status === "ready") return "success";
  if (status === "waiting") return "info";
  if (status === "cancelled") return "danger";
  return "neutral";
}

export default function KioskPage() {
  const t = useTranslations("modules.kiosk");
  const tApp = useTranslations("app");
  const tCommon = useTranslations("common");
  const tNav = useTranslations("nav");
  const tReception = useTranslations("reception");
  const tStatus = useTranslations("status");
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [visitCode, setVisitCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [checkedToken, setCheckedToken] = useState<string | null>(null);

  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);

  const isAuthenticated = Boolean(user);

  const loadLiveQueue = useCallback(async () => {
    if (!isAuthenticated) {
      setQueueItems([]);
      return;
    }
    setQueueLoading(true);
    try {
      const { data: doctors, error: docError } = await apiClient.GET("/api/v1/doctors");
      if (docError) {
        pushToast({
          title: extractApiError(docError, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      const primaryDoctorId = doctors?.[0]?.id;
      if (!primaryDoctorId) {
        setQueueItems([]);
        return;
      }
      const { data: queueData, error: queueError } = await apiClient.GET("/api/v1/queue", {
        params: { query: { doctor: primaryDoctorId } }
      });
      if (queueError) {
        pushToast({
          title: extractApiError(queueError, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setQueueItems(queueData?.items ?? []);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setQueueLoading(false);
    }
  }, [isAuthenticated, pushToast, tCommon]);

  useEffect(() => {
    void loadLiveQueue();
  }, [loadLiveQueue]);

  const { status: wsStatus } = useWebSocket<{
    doctor_id?: string;
    items?: QueueTokenRead[];
  }>("/ws/queue", {
    enabled: isAuthenticated,
    onMessage: (msg) => {
      if (Array.isArray(msg?.items)) {
        const incoming = msg.items;
        const scopedDoctorId = msg.doctor_id ?? incoming[0]?.doctor_id;
        setQueueItems((prev) => {
          if (scopedDoctorId) {
            const retained = prev.filter((item) => item.doctor_id !== scopedDoctorId);
            return [...retained, ...incoming];
          }
          return incoming;
        });
      } else {
        void loadLiveQueue();
      }
    },
    onReconnect: () => {
      void loadLiveQueue();
    }
  });

  const handleKioskCheckIn = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setCheckedToken(null);
    try {
      const {
        data: visits,
        error: visitError,
        response: visitResp
      } = await apiClient.GET("/api/v1/visits", {
        params: { query: { visit_code: visitCode.trim().toUpperCase() } }
      });
      if (visitError) {
        pushToast({
          title:
            visitResp.status === 401 || visitResp.status === 403
              ? t("authRequired")
              : extractApiError(visitError, t("visitNotFound")),
          variant: "error"
        });
        return;
      }
      const match = visits?.[0];
      if (!match) {
        pushToast({ title: t("visitNotFound"), variant: "error" });
        return;
      }
      const {
        data: checkRes,
        error,
        response: checkResp
      } = await apiClient.POST("/api/v1/visits/{visit_id}/check-in", {
        params: { path: { visit_id: match.id } }
      });
      if (error || !checkRes) {
        pushToast({
          title:
            checkResp.status === 401 || checkResp.status === 403
              ? t("authRequired")
              : extractApiError(error, t("visitNotFound")),
          variant: "error"
        });
        return;
      }
      setCheckedToken(checkRes.token?.token_display ?? match.visit_code);
      pushToast({ title: t("checkInSuccess"), variant: "success" });
      if (isAuthenticated) {
        void loadLiveQueue();
      }
    } catch (err) {
      pushToast({
        title: extractApiError(err, t("networkError")),
        variant: "error"
      });
    } finally {
      setSubmitting(false);
    }
  };

  const wsBadgeTone: StatusTone =
    wsStatus === "open" ? "success" : wsStatus === "connecting" ? "warning" : "neutral";
  const wsBadgeLabel =
    wsStatus === "open"
      ? tCommon("wsConnected")
      : wsStatus === "connecting"
        ? tCommon("wsConnecting")
        : tCommon("wsOffline");

  return (
    <main className="min-h-screen bg-surface-page p-4 sm:p-10">
      <header className="mx-auto mb-8 flex max-w-4xl flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-bold text-primary">{tApp("title")}</p>
          <h1 className="text-xl font-bold text-foreground sm:text-2xl">{t("title")}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {isAuthenticated && <StatusBadge label={wsBadgeLabel} tone={wsBadgeTone} />}
          <LanguageSwitcher />
          <Link
            href="/login"
            className="inline-flex min-h-[44px] items-center rounded-md border border-border bg-card px-4 text-sm font-medium text-foreground shadow-subtle transition-colors duration-150 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            {t("backToLogin")}
          </Link>
        </div>
      </header>

      {isAuthenticated && (
        <div className="mx-auto mb-6 max-w-4xl">
          <WsStatusBanner status={wsStatus} />
        </div>
      )}

      <div className="mx-auto grid max-w-4xl gap-6 md:grid-cols-2">
        <form
          onSubmit={handleKioskCheckIn}
          className="min-w-0 rounded-lg border border-border bg-card p-6 shadow-subtle"
        >
          <h2 className="text-xl font-semibold text-foreground">{t("checkInTitle")}</h2>
          <p className="mt-2 text-sm text-muted-foreground">{t("checkInDesc")}</p>

          <div className="mt-4 space-y-4">
            <FormField id="kioskVisitCode" label={t("visitCodeLabel")} required>
              <Input
                id="kioskVisitCode"
                required
                value={visitCode}
                onChange={(e) => setVisitCode(e.target.value)}
                placeholder={t("visitCodePlaceholder")}
                className="min-h-[52px] font-mono text-lg"
              />
            </FormField>
            <Button
              type="submit"
              size="lg"
              fullWidth
              loading={submitting}
              disabled={submitting}
              className="min-h-[52px] font-bold"
            >
              {t("checkInSubmit")}
            </Button>
          </div>

          {checkedToken && (
            <div className="mt-4 rounded-lg border border-status-success-border bg-status-success-bg p-4 text-center text-status-success-fg">
              <StatusBadge label={checkedToken} tone="success" />
              <p className="mt-2 text-sm font-medium">{t("checkInSuccess")}</p>
            </div>
          )}
        </form>

        <div className="flex min-w-0 flex-col justify-between rounded-lg border border-border bg-card p-6 shadow-subtle">
          <div>
            <h2 className="text-xl font-semibold text-foreground">{t("registerTitle")}</h2>
            <p className="mt-2 text-sm text-muted-foreground">{t("registerDesc")}</p>
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              href="/login"
              className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-md bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground shadow-subtle transition-colors duration-150 hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{t("backToLogin")}</span>
            </Link>
            <Link
              href="/portal"
              className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-md border border-border bg-card px-4 py-2.5 text-sm font-semibold text-foreground shadow-subtle transition-colors duration-150 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <UserCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{tNav("portal")}</span>
            </Link>
          </div>
        </div>
      </div>

      <section className="mx-auto mt-6 max-w-4xl rounded-lg border border-border bg-card p-6 shadow-subtle">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <Clock className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            <h2 className="text-lg font-semibold text-foreground">
              {tReception("queueBoardTitle")}
            </h2>
          </div>
          {isAuthenticated && (
            <Button
              variant="outline"
              size="sm"
              loading={queueLoading}
              leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              onClick={() => void loadLiveQueue()}
            >
              {tCommon("refresh")}
            </Button>
          )}
        </div>

        {!isAuthenticated ? (
          <EmptyState
            title={t("authRequired")}
            action={
              <Link
                href="/login"
                className="inline-flex min-h-[44px] items-center justify-center rounded-md bg-primary px-4 text-sm font-semibold text-primary-foreground shadow-subtle transition-colors duration-150 hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                {t("backToLogin")}
              </Link>
            }
          />
        ) : queueItems.length === 0 ? (
          <EmptyState title={tReception("noQueue")} />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {queueItems.slice(0, 9).map((item) => (
              <div
                key={item.id}
                className="min-w-0 rounded-md border border-border bg-surface-subtle p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-base font-bold text-primary">
                    {item.token_display}
                  </span>
                  <StatusBadge label={tStatus(item.status)} tone={tokenTone(item.status)} />
                </div>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span>
                    {tReception("position")} #{item.position}
                  </span>
                  <span>
                    {tReception("waitEst")}: {item.estimated_wait_minutes}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
