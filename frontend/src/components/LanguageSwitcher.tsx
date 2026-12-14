"use client";

import { Languages } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";

import type { Locale } from "@/i18n/routing";
import { usePathname, useRouter } from "@/lib/i18n";

const LOCALES: Locale[] = ["en", "hi", "gu"];

export function LanguageSwitcher() {
  const locale = useLocale() as Locale;
  const pathname = usePathname();
  const router = useRouter();
  const t = useTranslations("app.languages");

  return (
    <div className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-2 py-1">
      <Languages className="h-4 w-4 text-muted-foreground" />
      <select
        aria-label={t(locale)}
        value={locale}
        onChange={(e) => {
          const nextLocale = e.target.value as Locale;
          router.replace(pathname, { locale: nextLocale });
        }}
        className="min-h-[34px] bg-transparent text-xs font-medium text-foreground focus:outline-none"
      >
        {LOCALES.map((loc) => (
          <option key={loc} value={loc}>
            {t(loc)}
          </option>
        ))}
      </select>
    </div>
  );
}
