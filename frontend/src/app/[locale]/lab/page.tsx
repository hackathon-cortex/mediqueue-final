"use client";

import { AppShell } from "@/components/AppShell";
import { LabConsole } from "@/features/lab/LabConsole";

export default function LabPage() {
  return (
    <AppShell allowedRoles={["admin", "doctor", "lab_staff", "lab_doctor"]}>
      <LabConsole />
    </AppShell>
  );
}
