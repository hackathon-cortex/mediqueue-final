import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function PortalPage() {
  return <ModulePlaceholder moduleKey="portal" allowedRoles={["admin", "patient"]} />;
}
