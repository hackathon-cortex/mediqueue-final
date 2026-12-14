"use client";

import { AppShell } from "@/components/AppShell";
import { BillingConsole } from "@/features/billing/BillingConsole";

export default function BillingPage() {
  return (
    <AppShell allowedRoles={["admin", "billing", "front_desk"]}>
      <BillingConsole />
    </AppShell>
  );
}
