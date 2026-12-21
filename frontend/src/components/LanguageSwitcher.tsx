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
    <div className="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-border bg-white px-2.5 font-sans text-foreground shadow-subtle">
      <Languages
        className="h-4 w-4 shrink-0 text-muted-foreground"
        aria-hidden="true"
      />
      <select
        aria-label={t(locale)}
        value={locale}
        onChange={(e) => {
          const nextLocale = e.target.value as Locale;
          router.replace(pathname, { locale: nextLocale });
        }}
        className="min-h-[44px] rounded-md bg-transparent pr-2 font-sans text-xs font-medium text-foreground transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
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
