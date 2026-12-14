"use client";

import { useTranslations } from "next-intl";

import { AppShell } from "@/components/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { DiscountApprovalsPanel } from "@/features/billing/DiscountApprovalsPanel";
import { AdminCommandCentre } from "@/features/admin/AdminCommandCentre";
import { AdminSchedulingPanel } from "@/features/scheduling/AdminSchedulingPanel";
import { StaffOpsPanel } from "@/features/staff/StaffOpsPanel";

export default function AdminPage() {
  const tMod = useTranslations("modules.admin");

  return (
    <AppShell allowedRoles={["admin"]}>
      <div className="space-y-8">
        <PageHeader title={tMod("title")} description={tMod("description")} />
        <AdminCommandCentre />
        <DiscountApprovalsPanel />
        <AdminSchedulingPanel />
        <StaffOpsPanel />
      </div>
    </AppShell>
  );
}
