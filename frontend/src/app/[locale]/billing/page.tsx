import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function BillingPage() {
  return <ModulePlaceholder moduleKey="billing" allowedRoles={["admin", "billing", "front_desk"]} />;
}
