"use client";

import { AppShell } from "@/components/AppShell";
import { PharmacyConsole } from "@/features/pharmacy/PharmacyConsole";

export default function PharmacyPage() {
  return (
    <AppShell allowedRoles={["admin", "pharmacist"]}>
      <PharmacyConsole />
    </AppShell>
  );
}
