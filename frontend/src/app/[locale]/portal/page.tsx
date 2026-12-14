"use client";

import { AppShell } from "@/components/AppShell";
import { PatientPortal } from "@/features/portal/PatientPortal";

export default function PortalPage() {
  return (
    <AppShell allowedRoles={["admin", "patient"]}>
      <PatientPortal />
    </AppShell>
  );
}
