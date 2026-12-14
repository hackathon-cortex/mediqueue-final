"use client";

import { AppShell } from "@/components/AppShell";
import { NurseVitalsConsole } from "@/features/clinical/NurseVitalsConsole";

export default function NursePage() {
  return (
    <AppShell allowedRoles={["admin", "opd_nurse"]}>
      <NurseVitalsConsole />
    </AppShell>
  );
}
