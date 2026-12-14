import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function HousekeepingPage() {
  return <ModulePlaceholder moduleKey="housekeeping" allowedRoles={["admin", "housekeeping", "bed_manager"]} />;
}
