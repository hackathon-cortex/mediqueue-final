"use client";

import {
  Activity,
  BedDouble,
  ClipboardCheck,
  CreditCard,
  FlaskConical,
  HeartPulse,
  LayoutDashboard,
  LogOut,
  Pill,
  Printer,
  ScanLine,
  Sparkles,
  Stethoscope,
  UserCheck,
  Users,
  X
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { ComponentType } from "react";

import { useAuth } from "@/lib/auth";
import { Link, usePathname, useRouter } from "@/lib/i18n";
import { cn } from "@/lib/utils";

interface NavItem {
  key: string;
  href: string;
  roles: string[];
  icon: ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { key: "reception", href: "/reception", roles: ["admin", "front_desk"], icon: Users },
  { key: "kiosk", href: "/kiosk", roles: ["admin", "front_desk"], icon: ClipboardCheck },
  { key: "nurse", href: "/nurse", roles: ["admin", "opd_nurse"], icon: Activity },
  { key: "doctor", href: "/doctor", roles: ["admin", "doctor"], icon: Stethoscope },
  { key: "icu", href: "/icu", roles: ["admin", "icu_nurse", "doctor"], icon: HeartPulse },
  { key: "pharmacy", href: "/pharmacy", roles: ["admin", "pharmacist"], icon: Pill },
  { key: "lab", href: "/lab", roles: ["admin", "lab_staff", "lab_doctor"], icon: FlaskConical },
  { key: "radiology", href: "/radiology", roles: ["admin", "radiology_staff", "radiologist"], icon: ScanLine },
  { key: "beds", href: "/beds", roles: ["admin", "bed_manager", "icu_nurse", "doctor"], icon: BedDouble },
  { key: "housekeeping", href: "/housekeeping", roles: ["admin", "housekeeping", "bed_manager"], icon: Sparkles },
  { key: "billing", href: "/billing", roles: ["admin", "billing", "front_desk"], icon: CreditCard },
  {
    key: "downtime",
    href: "/downtime",
    roles: [
      "admin",
      "front_desk",
      "opd_nurse",
      "icu_nurse",
      "doctor",
      "pharmacist",
      "lab_staff",
      "radiology_staff",
      "bed_manager",
      "billing"
    ],
    icon: Printer
  },
  { key: "admin", href: "/admin", roles: ["admin"], icon: LayoutDashboard },
  { key: "portal", href: "/portal", roles: ["admin", "patient"], icon: UserCheck }
];

export function Sidebar({
  open,
  onClose
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { user, logout } = useAuth();
  const tNav = useTranslations("nav");
  const tCommon = useTranslations("common");
  const tApp = useTranslations("app");
  const pathname = usePathname();
  const router = useRouter();

  const visibleItems = NAV_ITEMS.filter((item) => {
    if (!user) return false;
    if (user.role === "admin" && user.admin_level === "super_admin") return true;
    return item.roles.includes(user.role);
  });

  const content = (
    <div className="flex h-full flex-col justify-between bg-card p-4">
      <div>
        <div className="mb-6 flex items-center justify-between border-b border-border pb-4">
          <div>
            <p className="text-sm font-bold text-primary">{tApp("title")}</p>
            <p className="text-xs text-muted-foreground">{tApp("subtitle")}</p>
          </div>
          <button
            type="button"
            aria-label={tCommon("close")}
            onClick={onClose}
            className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="space-y-1">
          {visibleItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.key}
                href={item.href}
                onClick={onClose}
                className={cn(
                  "flex min-h-[44px] items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-primary text-primary-foreground"
                    : "text-foreground hover:bg-muted"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{tNav(item.key)}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      {user && (
        <div className="border-t border-border pt-4">
          <div className="mb-3 rounded-lg bg-muted/60 px-3 py-2">
            <p className="truncate text-xs font-semibold text-foreground">
              {user.username}
            </p>
            <p className="text-[11px] uppercase tracking-wide text-muted-foreground">
              {user.role}
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              logout();
              router.replace("/login");
            }}
            className="flex min-h-[44px] w-full items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-medium text-foreground hover:bg-muted"
          >
            <LogOut className="h-4 w-4" />
            <span>{tCommon("logout")}</span>
          </button>
        </div>
      )}
    </div>
  );

  return (
    <>
      <aside className="hidden w-64 shrink-0 border-r border-border lg:block print:hidden">
        {content}
      </aside>
      {open && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/40" onClick={onClose} />
          <aside className="relative z-10 w-72 max-w-[85vw] border-r border-border bg-card shadow-xl">
            {content}
          </aside>
        </div>
      )}
    </>
  );
}
