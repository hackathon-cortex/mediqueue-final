"use client";

import { AppShell } from "@/components/AppShell";
import { PrintableDowntimeForms } from "@/features/downtime/PrintableDowntimeForms";

export default function DowntimePage() {
  return (
    <AppShell
      allowedRoles={[
        "admin",
        "front_desk",
        "opd_nurse",
        "icu_nurse",
        "doctor",
        "pharmacist",
        "lab_staff",
        "radiology_staff",
        "bed_manager",
        "billing"
      ]}
    >
      <PrintableDowntimeForms />
    </AppShell>
  );
}
