import { ModulePlaceholder } from "@/components/ModulePlaceholder";

export default function IcuPage() {
  return <ModulePlaceholder moduleKey="icu" allowedRoles={["admin", "icu_nurse", "doctor"]} />;
}
