"use client";

import { AppShell } from "@/components/AppShell";
import { DoctorConsole } from "@/features/clinical/DoctorConsole";

export default function DoctorPage() {
  return (
    <AppShell allowedRoles={["admin", "doctor"]}>
      <DoctorConsole />
    </AppShell>
  );
}
