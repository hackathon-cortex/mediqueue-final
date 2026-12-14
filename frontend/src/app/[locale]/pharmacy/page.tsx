import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function PharmacyPage() {
  return <ModulePlaceholder moduleKey="pharmacy" allowedRoles={["admin", "pharmacist"]} />;
}
