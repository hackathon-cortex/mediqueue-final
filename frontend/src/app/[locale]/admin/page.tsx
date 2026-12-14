"use client";

import { useTranslations } from "next-intl";

import { AppShell } from "@/components/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { AdminSchedulingPanel } from "@/features/scheduling/AdminSchedulingPanel";

export default function AdminPage() {
  const tMod = useTranslations("modules.admin");

  return (
    <AppShell allowedRoles={["admin"]}>
      <PageHeader title={tMod("title")} description={tMod("description")} />
      <AdminSchedulingPanel />
    </AppShell>
  );
}
