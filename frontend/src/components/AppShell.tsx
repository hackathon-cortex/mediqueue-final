"use client";

import { Menu } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { RouteGuard } from "@/lib/auth";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { NotificationBell } from "./NotificationBell";
import { Sidebar } from "./Sidebar";

export function AppShell({
  children,
  allowedRoles,
  requiredPermission
}: {
  children: ReactNode;
  allowedRoles?: string[];
  requiredPermission?: string;
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const tCommon = useTranslations("common");
  const tApp = useTranslations("app");

  return (
    <RouteGuard allowedRoles={allowedRoles} requiredPermission={requiredPermission}>
      <div className="flex min-h-screen bg-background">
        <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-border bg-card/95 px-4 backdrop-blur sm:px-6">
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label={tCommon("menu")}
                onClick={() => setSidebarOpen(true)}
                className="inline-flex min-h-[40px] min-w-[40px] items-center justify-center rounded-lg border border-border lg:hidden"
              >
                <Menu className="h-5 w-5" />
              </button>
              <span className="text-sm font-semibold text-foreground lg:hidden">
                {tApp("title")}
              </span>
            </div>
            <div className="flex items-center gap-2 sm:gap-3">
              <LanguageSwitcher />
              <NotificationBell />
            </div>
          </header>
          <main className="flex-1 p-4 sm:p-6">{children}</main>
        </div>
      </div>
    </RouteGuard>
  );
}
