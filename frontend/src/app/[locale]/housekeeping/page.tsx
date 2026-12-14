"use client";

import { AppShell } from "@/components/AppShell";
import { HousekeepingConsole } from "@/features/beds/HousekeepingConsole";

export default function HousekeepingPage() {
  return (
    <AppShell allowedRoles={["admin", "housekeeping", "bed_manager"]}>
      <HousekeepingConsole />
    </AppShell>
  );
}
