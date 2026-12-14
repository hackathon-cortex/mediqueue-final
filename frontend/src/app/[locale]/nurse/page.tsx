import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function NursePage() {
  return <ModulePlaceholder moduleKey="nurse" allowedRoles={["admin", "opd_nurse"]} />;
}
