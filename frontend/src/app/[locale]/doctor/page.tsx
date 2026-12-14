import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function DoctorPage() {
  return <ModulePlaceholder moduleKey="doctor" allowedRoles={["admin", "doctor"]} />;
}
