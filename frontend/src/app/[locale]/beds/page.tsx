import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function BedsPage() {
  return <ModulePlaceholder moduleKey="beds" allowedRoles={["admin", "bed_manager", "icu_nurse", "doctor"]} />;
}
