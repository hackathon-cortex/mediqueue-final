"use client";

import { AppShell } from "@/components/AppShell";
import { RadiologyConsole } from "@/features/radiology/RadiologyConsole";

export default function RadiologyPage() {
  return (
    <AppShell allowedRoles={["admin", "doctor", "radiology_staff", "radiologist"]}>
      <RadiologyConsole />
    </AppShell>
  );
}
