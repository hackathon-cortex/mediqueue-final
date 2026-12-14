"use client";

import { AppShell } from "@/components/AppShell";
import { ReceptionConsole } from "@/features/reception/ReceptionConsole";

export default function ReceptionPage() {
  return (
    <AppShell allowedRoles={["admin", "front_desk"]}>
      <ReceptionConsole />
    </AppShell>
  );
}
