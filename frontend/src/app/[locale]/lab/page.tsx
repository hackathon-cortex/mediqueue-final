import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function LabPage() {
  return <ModulePlaceholder moduleKey="lab" allowedRoles={["admin", "lab_staff", "lab_doctor"]} />;
}
