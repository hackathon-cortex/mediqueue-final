"use client";

import {
  Activity,
  BedDouble,
  ChevronDown,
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
import { useEffect, useRef, useState, type ComponentType } from "react";

import { BRAND } from "@/config/brand";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Link, usePathname, useRouter } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { Badge } from "./Badge";

interface NavItem {
  key: string;
  href: string;
  roles: string[];
  icon: ComponentType<{ className?: string }>;
}

type HealthStatus = "checking" | "online" | "offline";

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

export function TopNav({
  mobileOpen,
  onMobileOpen,
  onMobileClose,
  rightControls
}: {
  mobileOpen: boolean;
  onMobileOpen: () => void;
  onMobileClose: () => void;
  rightControls?: React.ReactNode;
}) {
  const { user, logout } = useAuth();
  const tNav = useTranslations("nav");
  const tCommon = useTranslations("common");
  const tApp = useTranslations("app");
  const pathname = usePathname();
  const router = useRouter();
  const [healthStatus, setHealthStatus] = useState<HealthStatus>("checking");
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!moreOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMoreOpen(false);
    };
    const onClick = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) {
        setMoreOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [moreOpen]);

  useEffect(() => {
    let cancelled = false;
    const checkHealth = async () => {
      try {
        const { data, error } = await apiClient.GET("/api/v1/health");
        if (!cancelled) {
          setHealthStatus(!error && data ? "online" : "offline");
        }
      } catch {
        if (!cancelled) {
          setHealthStatus("offline");
        }
      }
    };
    void checkHealth();
    return () => {
      cancelled = true;
    };
  }, []);

  const visibleItems = NAV_ITEMS.filter((item) => {
    if (!user) return false;
    if (user.role === "admin" && user.admin_level === "super_admin") return true;
    return item.roles.includes(user.role);
  });

  const healthBadgeTone =
    healthStatus === "online"
      ? "success"
      : healthStatus === "offline"
        ? "danger"
        : "neutral";

  const healthBadgeLabel =
    healthStatus === "online"
      ? tCommon("wsConnected")
      : healthStatus === "offline"
        ? tCommon("wsOffline")
        : tCommon("loading");

  const mobileContent = (
    <div className="flex h-full flex-col justify-between bg-white p-4">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mb-6 flex items-center justify-between gap-2 border-b border-border-muted pb-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-teal-500 to-emerald-500 shadow-sm">
              <Activity className="h-4 w-4 text-white" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="truncate font-display text-lg font-bold leading-tight text-text-primary">
                {BRAND.productName}
              </p>
              <p className="truncate text-[11px] text-text-tertiary">
                {tApp("subtitle")}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label={tCommon("close")}
            onClick={onMobileClose}
            className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <nav className="space-y-1">
          {visibleItems.map((item) => {
            const Icon = item.icon;
            const active =
              pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.key}
                href={item.href}
                onClick={onMobileClose}
                className={cn(
                  "flex min-h-[44px] items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all duration-200 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                  active
                    ? "bg-teal-600 text-white shadow-md shadow-teal-200"
                    : "text-text-secondary hover:bg-teal-50 hover:text-teal-700"
                )}
              >
                <Icon
                  className={cn("h-4 w-4 shrink-0", active ? "text-white" : "text-text-tertiary")}
                  aria-hidden="true"
                />
                <span className="truncate">{tNav(item.key)}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="mt-4 space-y-3 border-t border-border-muted pt-4">
        <Badge tone={healthBadgeTone} dot>
          {healthBadgeLabel}
        </Badge>
        {user && (
          <>
            <div className="rounded-xl bg-surface-subtle px-3 py-2">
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
              className="flex min-h-[44px] w-full items-center gap-2 rounded-xl border border-border bg-white px-3 py-2 text-sm font-medium text-foreground transition-colors duration-150 hover:bg-red-50 hover:text-red-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{tCommon("logout")}</span>
            </button>
          </>
        )}
      </div>
    </div>
  );

  const MAX_PRIMARY_TABS = 5;
  const primaryTabs = visibleItems.slice(0, MAX_PRIMARY_TABS);
  const overflowTabs = visibleItems.slice(MAX_PRIMARY_TABS);
  const hasActiveOverflow = overflowTabs.some(
    (item) => pathname === item.href || pathname.startsWith(`${item.href}/`)
  );
  const userInitial = (user?.username?.[0] ?? "M").toUpperCase();

  return (
    <>
      <header className="sticky top-0 z-30 w-full px-3 pt-2.5 sm:px-6 sm:pt-3 print:hidden">
        <div className="mx-auto grid min-h-[60px] w-full max-w-[1600px] grid-cols-[1fr_auto] items-center gap-3 rounded-2xl border border-teal-100/80 bg-white/85 px-3 py-2 shadow-[0_8px_30px_-12px_rgba(13,148,136,0.18)] backdrop-blur-xl sm:px-4 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
          {/* Left Zone: Mobile toggle + Medique brand mark with integrated live dot */}
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              aria-label={tCommon("menu")}
              onClick={onMobileOpen}
              className="inline-flex min-h-[42px] min-w-[42px] shrink-0 items-center justify-center rounded-xl border border-border bg-white text-foreground transition-colors duration-150 hover:bg-teal-50 hover:text-teal-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
            >
              <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <line x1="4" x2="20" y1="6" y2="6" />
                <line x1="4" x2="20" y1="12" y2="12" />
                <line x1="4" x2="20" y1="18" y2="18" />
              </svg>
            </button>
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-teal-500 to-emerald-500 shadow-md shadow-teal-200/70">
                <Activity className="h-4 w-4 text-white" aria-hidden="true" />
                <span
                  title={healthBadgeLabel}
                  aria-label={healthBadgeLabel}
                  className={cn(
                    "absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full ring-2 ring-white",
                    healthStatus === "online"
                      ? "bg-emerald-500"
                      : healthStatus === "offline"
                        ? "bg-red-500"
                        : "bg-slate-400"
                  )}
                />
              </div>
              <div className="min-w-0">
                <p className="truncate font-display text-base font-bold leading-none tracking-tight text-text-primary sm:text-lg">
                  {BRAND.productName}
                </p>
                {user && (
                  <p className="mt-1 hidden truncate text-[10px] font-semibold uppercase tracking-[0.12em] text-teal-700/80 sm:block">
                    {user.role.replace(/_/g, " ")}
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* Center Zone: Floating Segmented Capsule Dock */}
          {visibleItems.length > 0 && (
            <nav
              aria-label="Primary navigation"
              className="hidden items-center justify-center lg:flex"
            >
              <div className="inline-flex items-center gap-1 rounded-2xl border border-teal-200/60 bg-teal-50/70 p-1 shadow-inner">
                {primaryTabs.map((item) => {
                  const Icon = item.icon;
                  const active =
                    pathname === item.href || pathname.startsWith(`${item.href}/`);
                  return (
                    <Link
                      key={item.key}
                      href={item.href}
                      className={cn(
                        "inline-flex min-h-[38px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl px-3.5 py-1.5 text-xs font-semibold transition-all duration-200 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500",
                        active
                          ? "bg-white text-teal-700 shadow-sm ring-1 ring-teal-200/90"
                          : "text-text-secondary/80 hover:bg-white/60 hover:text-teal-700"
                      )}
                    >
                      <Icon
                        className={cn(
                          "h-3.5 w-3.5 shrink-0",
                          active ? "text-teal-600" : "text-text-tertiary"
                        )}
                        aria-hidden="true"
                      />
                      <span>{tNav(item.key)}</span>
                    </Link>
                  );
                })}

                {overflowTabs.length > 0 && (
                  <div ref={moreRef} className="relative">
                    <button
                      type="button"
                      aria-expanded={moreOpen}
                      aria-haspopup="menu"
                      onClick={() => setMoreOpen((prev) => !prev)}
                      className={cn(
                        "inline-flex min-h-[38px] shrink-0 items-center gap-1 whitespace-nowrap rounded-xl px-3 py-1.5 text-xs font-semibold transition-all duration-200 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500",
                        hasActiveOverflow || moreOpen
                          ? "bg-white text-teal-700 shadow-sm ring-1 ring-teal-200/90"
                          : "text-text-secondary/80 hover:bg-white/60 hover:text-teal-700"
                      )}
                    >
                      <span>More</span>
                      <ChevronDown
                        className={cn(
                          "h-3.5 w-3.5 transition-transform duration-150",
                          moreOpen && "rotate-180"
                        )}
                        aria-hidden="true"
                      />
                    </button>

                    {moreOpen && (
                      <div
                        role="menu"
                        className="absolute right-0 top-[calc(100%+10px)] z-50 grid w-64 grid-cols-1 gap-1 rounded-2xl border border-teal-100 bg-white/95 p-2 shadow-xl backdrop-blur-xl"
                      >
                        {overflowTabs.map((item) => {
                          const Icon = item.icon;
                          const active =
                            pathname === item.href ||
                            pathname.startsWith(`${item.href}/`);
                          return (
                            <Link
                              key={item.key}
                              role="menuitem"
                              href={item.href}
                              onClick={() => setMoreOpen(false)}
                              className={cn(
                                "flex min-h-[40px] items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-semibold transition-colors",
                                active
                                  ? "bg-teal-600 text-white shadow-sm"
                                  : "text-text-secondary hover:bg-teal-50 hover:text-teal-700"
                              )}
                            >
                              <Icon
                                className={cn(
                                  "h-4 w-4 shrink-0",
                                  active ? "text-white" : "text-teal-600/70"
                                )}
                                aria-hidden="true"
                              />
                              <span className="truncate">{tNav(item.key)}</span>
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </nav>
          )}

          {/* Right Zone: Compact Utility Cluster */}
          <div className="flex shrink-0 items-center justify-end gap-1.5 sm:gap-2">
            {rightControls}
            {user && (
              <button
                type="button"
                aria-label={tCommon("logout")}
                title={`${user.username} (${user.role}) — ${tCommon("logout")}`}
                onClick={() => {
                  logout();
                  router.replace("/login");
                }}
                className="group hidden min-h-[44px] items-center gap-2 rounded-xl border border-border bg-white pl-1.5 pr-3 text-xs font-semibold text-text-secondary transition-all duration-150 hover:border-red-200 hover:bg-red-50 hover:text-red-700 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:inline-flex"
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-teal-500 to-emerald-500 text-[11px] font-bold text-white transition-colors group-hover:from-red-500 group-hover:to-rose-500">
                  {userInitial}
                </span>
                <LogOut className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            aria-hidden="true"
            className="fixed inset-0 bg-surface-dark/50 backdrop-blur-[1px]"
            onClick={onMobileClose}
          />
          <aside className="relative z-10 w-72 max-w-[85vw] border-r border-border bg-white shadow-large">
            {mobileContent}
          </aside>
        </div>
      )}
    </>
  );
}

export { TopNav as Sidebar };
