"use client";

import { useTranslations } from "next-intl";

import { AppShell } from "./AppShell";
import { PageHeader } from "./PageHeader";
import { StatusBadge } from "./StatusBadge";

export function ModulePlaceholder({
  moduleKey,
  allowedRoles
}: {
  moduleKey: string;
  allowedRoles: string[];
}) {
  const tModule = useTranslations(`modules.${moduleKey}`);
  const tCommon = useTranslations("common");

  return (
    <AppShell allowedRoles={allowedRoles}>
      <PageHeader
        title={tModule("title")}
        description={tModule("description")}
        badge={<StatusBadge label={tCommon("modulePlaceholderBadge")} tone="info" />}
      />
      <div className="rounded-xl border border-dashed border-border bg-card p-8 text-center text-sm text-muted-foreground">
        {tModule("description")}
      </div>
    </AppShell>
  );
}
