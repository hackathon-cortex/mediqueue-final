"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import { Link } from "@/lib/i18n";

export default function KioskPage() {
  const t = useTranslations("modules.kiosk");
  const tApp = useTranslations("app");
  const { pushToast } = useToast();

  const [visitCode, setVisitCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [checkedToken, setCheckedToken] = useState<string | null>(null);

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
              : t("visitNotFound"),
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
              : t("visitNotFound"),
          variant: "error"
        });
        return;
      }
      setCheckedToken(checkRes.token?.token_display ?? match.visit_code);
      pushToast({ title: t("checkInSuccess"), variant: "success" });
    } catch {
      pushToast({ title: t("networkError"), variant: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="min-h-screen bg-background p-6 sm:p-10">
      <header className="mx-auto mb-8 flex max-w-4xl items-center justify-between">
        <div>
          <p className="text-sm font-bold text-primary">{tApp("title")}</p>
          <h1 className="text-2xl font-bold text-foreground sm:text-3xl">{t("title")}</h1>
        </div>
        <div className="flex items-center gap-3">
          <LanguageSwitcher />
          <Link
            href="/login"
            className="inline-flex min-h-[44px] items-center rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-muted"
          >
            {t("backToLogin")}
          </Link>
        </div>
      </header>

      <div className="mx-auto grid max-w-4xl gap-6 md:grid-cols-2">
        <form
          onSubmit={handleKioskCheckIn}
          className="rounded-2xl border border-border bg-card p-6 shadow-sm"
        >
          <h2 className="text-xl font-semibold text-foreground">
            {t("checkInTitle")}
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">{t("checkInDesc")}</p>

          <div className="mt-4 space-y-4">
            <FormField id="kioskVisitCode" label={t("visitCodeLabel")} required>
              <input
                id="kioskVisitCode"
                required
                value={visitCode}
                onChange={(e) => setVisitCode(e.target.value)}
                placeholder={t("visitCodePlaceholder")}
                className="min-h-[52px] w-full rounded-xl border border-input bg-background px-4 font-mono text-lg"
              />
            </FormField>
            <button
              type="submit"
              disabled={submitting}
              className="min-h-[52px] w-full rounded-xl bg-primary text-base font-bold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              {t("checkInSubmit")}
            </button>
          </div>

          {checkedToken && (
            <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center">
              <StatusBadge label={checkedToken} tone="success" />
              <p className="mt-2 text-sm font-medium text-emerald-800">
                {t("checkInSuccess")}
              </p>
            </div>
          )}
        </form>

        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <h2 className="text-xl font-semibold text-foreground">
            {t("registerTitle")}
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">{t("registerDesc")}</p>
        </div>
      </div>
    </main>
  );
}
