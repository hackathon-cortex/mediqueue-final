"use client";

import { useState, type ReactNode } from "react";

import { BRAND } from "@/config/brand";
import { RouteGuard } from "@/lib/auth";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { NotificationBell } from "./NotificationBell";
import { TopNav } from "./Sidebar";

export function AppShell({
  children,
  allowedRoles,
  requiredPermission
}: {
  children: ReactNode;
  allowedRoles?: string[];
  requiredPermission?: string;
}) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <RouteGuard allowedRoles={allowedRoles} requiredPermission={requiredPermission}>
      <div className="flex min-h-screen flex-col bg-surface-subtle">
        <TopNav
          mobileOpen={mobileNavOpen}
          onMobileOpen={() => setMobileNavOpen(true)}
          onMobileClose={() => setMobileNavOpen(false)}
          rightControls={
            <>
              <LanguageSwitcher />
              <NotificationBell />
            </>
          }
        />
        <main className="mx-auto w-full max-w-[1600px] flex-1 p-4 sm:p-6 lg:p-8">
          {children}
        </main>
        <footer className="border-t border-border-muted px-4 py-4 text-center text-xs text-text-tertiary sm:px-6 print:hidden">
          {BRAND.productName} — {BRAND.tagline}
        </footer>
      </div>
    </RouteGuard>
  );
}
