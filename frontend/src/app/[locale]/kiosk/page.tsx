"use client";

import { useTranslations } from "next-intl";

import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { StatusBadge } from "@/components/StatusBadge";
import { Link } from "@/lib/i18n";

export default function KioskPage() {
  const t = useTranslations("modules.kiosk");
  const tCommon = useTranslations("common");
  const tApp = useTranslations("app");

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
        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <StatusBadge label={tCommon("modulePlaceholderBadge")} tone="info" />
          <h2 className="mt-3 text-xl font-semibold text-foreground">
            {t("checkInTitle")}
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">{t("checkInDesc")}</p>
        </div>

        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <StatusBadge label={tCommon("modulePlaceholderBadge")} tone="info" />
          <h2 className="mt-3 text-xl font-semibold text-foreground">
            {t("registerTitle")}
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">{t("registerDesc")}</p>
        </div>
      </div>
    </main>
  );
}
