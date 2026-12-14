import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function RadiologyPage() {
  return <ModulePlaceholder moduleKey="radiology" allowedRoles={["admin", "radiology_staff", "radiologist"]} />;
}
