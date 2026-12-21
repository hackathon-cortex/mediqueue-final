import { ArrowRight, ClipboardCheck, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/Badge";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { Link } from "@/lib/i18n";

export default function HomePage() {
  const t = useTranslations("app");

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-surface-page p-4 sm:p-6">
      <div className="mb-4 flex w-full max-w-2xl flex-wrap items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 text-sm font-bold text-primary">
          <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="truncate">{t("title")}</span>
        </span>
        <LanguageSwitcher />
      </div>

      <section className="w-full max-w-2xl rounded-lg border border-border bg-card p-6 shadow-medium sm:p-8">
        <Badge tone="success" dot>
          {t("statusReady")}
        </Badge>

        <h1 className="mt-4 text-xl font-bold tracking-tight text-foreground sm:text-2xl">
          {t("title")}
        </h1>
        <p className="mt-1 text-base font-medium text-secondary-foreground sm:text-lg">
          {t("subtitle")}
        </p>
        <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
          {t("description")}
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/login"
            className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-subtle transition-colors duration-150 hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <span>{t("openLogin")}</span>
            <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
          </Link>
          <Link
            href="/kiosk"
            className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md border border-border bg-card px-5 py-2.5 text-sm font-semibold text-foreground shadow-subtle transition-colors duration-150 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <ClipboardCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("openKiosk")}</span>
          </Link>
        </div>
      </section>
    </main>
  );
}
