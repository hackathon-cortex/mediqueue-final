"use client";

import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type StaffRead = components["schemas"]["StaffRead"];
type StaffRosterRead = components["schemas"]["StaffRosterRead"];
type StaffLeaveRead = components["schemas"]["StaffLeaveRead"];

interface AttendanceSummaryRow {
  staff_code: string;
  worked_minutes: number;
  overtime_minutes: number;
  punches: number;
}

function leaveTone(st: string): StatusTone {
  if (st === "approved") return "success";
  if (st === "rejected") return "danger";
  return "warning";
}

export function StaffOpsPanel() {
  const t = useTranslations("staffOps");
  const tCommon = useTranslations("common");
  const { pushToast } = useToast();

  const [staffList, setStaffList] = useState<StaffRead[]>([]);
  const [rosters, setRosters] = useState<StaffRosterRead[]>([]);
  const [leaves, setLeaves] = useState<StaffLeaveRead[]>([]);
  const [attSummary, setAttSummary] = useState<AttendanceSummaryRow[]>([]);
  const [subByLeave, setSubByLeave] = useState<Record<string, StaffRead[]>>({});
  const [chosenSub, setChosenSub] = useState<Record<string, string>>({});

  const [staffId, setStaffId] = useState("");
  const [shift, setShift] = useState<"morning" | "evening" | "night">("morning");
  const [rosterDate, setRosterDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [wardName, setWardName] = useState("ICU");

  const loadAll = useCallback(async () => {
    const [sRes, rRes, lRes, aRes] = await Promise.all([
      apiClient.GET("/api/v1/staff"),
      apiClient.GET("/api/v1/rosters"),
      apiClient.GET("/api/v1/staff/leaves"),
      apiClient.GET("/api/v1/attendance/reports")
    ]);
    const stRows = sRes.data ?? [];
    setStaffList(stRows);
    if (stRows.length > 0) {
      setStaffId((prev) => prev || stRows[0].id);
    }
    setRosters(rRes.data ?? []);
    const lvRows = lRes.data ?? [];
    setLeaves(lvRows);
    const reportObj = aRes.data as { summary_by_staff?: AttendanceSummaryRow[] } | undefined;
    setAttSummary(reportObj?.summary_by_staff ?? []);

    for (const lv of lvRows.filter((x) => x.status === "pending")) {
      const subRes = await apiClient.GET("/api/v1/staff/leaves/{leave_id}/substitutes", {
        params: { path: { leave_id: lv.id } }
      });
      if (subRes.data) {
        setSubByLeave((prev) => ({ ...prev, [lv.id]: subRes.data ?? [] }));
        if (subRes.data.length > 0) {
          setChosenSub((prev) => ({ ...prev, [lv.id]: prev[lv.id] || subRes.data![0].id }));
        }
      }
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleAssignRoster = async (e: FormEvent) => {
    e.preventDefault();
    if (!staffId) return;
    const { error } = await apiClient.POST("/api/v1/rosters", {
      body: {
        staff_id: staffId,
        shift,
        roster_date: rosterDate,
        ward_name: wardName.trim() || undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleLeaveDecision = async (leaveId: string, status: "approved" | "rejected") => {
    const { error } = await apiClient.PUT("/api/v1/staff/leaves/{leave_id}/decision", {
      params: { path: { leave_id: leaveId } },
      body: {
        status,
        substitute_staff_id: status === "approved" ? chosenSub[leaveId] || undefined : undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {tCommon("refresh")}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <form onSubmit={(e) => void handleAssignRoster(e)} className="space-y-3 rounded-lg border border-border p-4">
          <h3 className="text-sm font-semibold">{t("rosterTitle")}</h3>
          <FormField id="ops-staff" label={t("staffSelect")}>
            <select
              id="ops-staff"
              value={staffId}
              onChange={(e) => setStaffId(e.target.value)}
              className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs"
            >
              {staffList.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.staff_code} · {s.full_name} ({s.role_name})
                </option>
              ))}
            </select>
          </FormField>
          <div className="grid grid-cols-3 gap-2">
            <FormField id="ops-shift" label={t("shift")}>
              <select
                id="ops-shift"
                value={shift}
                onChange={(e) => setShift(e.target.value as typeof shift)}
                className="w-full rounded-lg border border-input bg-background px-2 py-1.5 text-xs"
              >
                <option value="morning">morning</option>
                <option value="evening">evening</option>
                <option value="night">night</option>
              </select>
            </FormField>
            <FormField id="ops-date" label={t("rosterDate")}>
              <input
                id="ops-date"
                type="date"
                value={rosterDate}
                onChange={(e) => setRosterDate(e.target.value)}
                className="w-full rounded-lg border border-input bg-background px-2 py-1.5 text-xs"
              />
            </FormField>
            <FormField id="ops-ward" label={t("wardName")}>
              <input
                id="ops-ward"
                value={wardName}
                onChange={(e) => setWardName(e.target.value)}
                className="w-full rounded-lg border border-input bg-background px-2 py-1.5 text-xs"
              />
            </FormField>
          </div>
          <button
            type="submit"
            className="w-full rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground"
          >
            {t("assignRosterBtn")}
          </button>
          <div className="space-y-1 text-xs text-muted-foreground">
            {rosters.slice(0, 4).map((r) => (
              <div key={r.id}>
                {r.roster_date} · {r.shift} · {r.ward_name ?? "—"} ({r.role_name})
              </div>
            ))}
          </div>
        </form>

        <div className="space-y-3 rounded-lg border border-border p-4">
          <h3 className="text-sm font-semibold">{t("attendanceTitle")}</h3>
          {attSummary.length === 0 ? (
            <p className="text-xs text-muted-foreground">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {attSummary.map((row) => (
                <li
                  key={row.staff_code}
                  className="flex items-center justify-between rounded border border-border px-3 py-2"
                >
                  <span className="font-mono font-semibold">{row.staff_code}</span>
                  <span>
                    {t("workedMin")}: {row.worked_minutes} · {t("overtimeMin")}:{" "}
                    {row.overtime_minutes}
                  </span>
                </li>
              ))}
            </ul>
          )}

          <h3 className="pt-2 text-sm font-semibold">{t("leavesTitle")}</h3>
          {leaves.length === 0 ? (
            <p className="text-xs text-muted-foreground">{tCommon("noData")}</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {leaves.map((lv) => (
                <li key={lv.id} className="space-y-1.5 rounded border border-border p-2.5">
                  <div className="flex items-center justify-between">
                    <span>
                      {lv.start_date} → {lv.end_date}: {lv.reason}
                    </span>
                    <StatusBadge label={lv.status} tone={leaveTone(lv.status)} />
                  </div>
                  {lv.status === "pending" ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={chosenSub[lv.id] ?? ""}
                        onChange={(e) =>
                          setChosenSub((prev) => ({ ...prev, [lv.id]: e.target.value }))
                        }
                        className="rounded border border-input bg-background px-2 py-1 text-xs"
                      >
                        {(subByLeave[lv.id] ?? []).map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.full_name}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => void handleLeaveDecision(lv.id, "approved")}
                        className="rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white"
                      >
                        {t("approveSubBtn")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleLeaveDecision(lv.id, "rejected")}
                        className="rounded bg-rose-600 px-2.5 py-1 font-semibold text-white"
                      >
                        {t("rejectBtn")}
                      </button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
