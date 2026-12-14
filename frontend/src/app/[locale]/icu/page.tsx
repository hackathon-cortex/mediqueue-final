"use client";

import { AppShell } from "@/components/AppShell";
import { IcuMonitorConsole } from "@/features/icu/IcuMonitorConsole";

export default function IcuPage() {
  return (
    <AppShell allowedRoles={["admin", "icu_nurse", "doctor"]}>
      <IcuMonitorConsole />
    </AppShell>
  );
}
