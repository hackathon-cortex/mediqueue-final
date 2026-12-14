import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function AdminPage() {
  return <ModulePlaceholder moduleKey="admin" allowedRoles={["admin"]} />;
}
