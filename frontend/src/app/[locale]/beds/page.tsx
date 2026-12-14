"use client";

import { AppShell } from "@/components/AppShell";
import { BedBoardConsole } from "@/features/beds/BedBoardConsole";

export default function BedsPage() {
  return (
    <AppShell allowedRoles={["admin", "bed_manager", "icu_nurse", "doctor"]}>
      <BedBoardConsole />
    </AppShell>
  );
}
