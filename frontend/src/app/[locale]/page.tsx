import { useTranslations } from "next-intl";

export default function HomePage() {
  const t = useTranslations("app");

  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-6">
      <div className="w-full max-w-2xl rounded-xl border border-border bg-card p-8 shadow-sm">
        <span className="inline-flex items-center rounded-full bg-primary/10 px-3 py-1 text-xs font-medium text-primary">
          {t("statusReady")}
        </span>
        <h1 className="mt-4 text-3xl font-bold tracking-tight text-foreground">
          {t("title")}
        </h1>
        <p className="mt-1 text-lg font-medium text-muted-foreground">
          {t("subtitle")}
        </p>
        <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
          {t("description")}
        </p>
      </div>
    </main>
  );
}
