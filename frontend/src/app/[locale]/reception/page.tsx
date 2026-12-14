import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function ReceptionPage() {
  return <ModulePlaceholder moduleKey="reception" allowedRoles={["admin", "front_desk"]} />;
}
