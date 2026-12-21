"use client";

import { Eye, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { DataTable, type ColumnDef } from "@/components/Table";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type StaffRead = components["schemas"]["StaffRead"];
type StaffRosterRead = components["schemas"]["StaffRosterRead"];
type StaffLeaveRead = components["schemas"]["StaffLeaveRead"];

interface AttendanceSummaryRow {
  staff_code: string;
  worked_minutes: number;
  overtime_minutes: number;
  punches: number;
}

const STAFF_ROLES = [
  "front_desk",
  "opd_nurse",
  "icu_nurse",
  "doctor",
  "lab_staff",
  "lab_doctor",
  "radiology_staff",
  "radiologist",
  "pharmacist",
  "bed_manager",
  "housekeeping",
  "billing",
  "admin"
] as const;

const ADMIN_LEVELS = [
  "super_admin",
  "medical_director",
  "operations_manager",
  "finance_head",
  "department_head"
] as const;

function leaveTone(st: string): StatusTone {
  if (st === "approved") return "success";
  if (st === "rejected") return "danger";
  return "warning";
}

function staffTone(st: string): StatusTone {
  if (st === "active") return "success";
  if (st === "on_leave") return "warning";
  return "neutral";
}

export function StaffOpsPanel() {
  const t = useTranslations("staffOps");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const tAuth = useTranslations("auth");
  const tAdminSched = useTranslations("adminScheduling");
  const tReception = useTranslations("reception");
  const { pushToast } = useToast();
  const { hasPermission } = useAuth();

  const canWriteStaff = hasPermission("staff:write");
  const canDeleteStaff = hasPermission("staff:delete");
  const canManageOps = hasPermission("staff:write") || hasPermission("scheduling:write");
  const canReadStaff = hasPermission("staff:read");

  const [staffList, setStaffList] = useState<StaffRead[]>([]);
  const [rosters, setRosters] = useState<StaffRosterRead[]>([]);
  const [leaves, setLeaves] = useState<StaffLeaveRead[]>([]);
  const [attSummary, setAttSummary] = useState<AttendanceSummaryRow[]>([]);
  const [subByLeave, setSubByLeave] = useState<Record<string, StaffRead[]>>({});
  const [chosenSub, setChosenSub] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Roster form
  const [staffId, setStaffId] = useState("");
  const [shift, setShift] = useState<"morning" | "evening" | "night">("morning");
  const [rosterDate, setRosterDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [wardName, setWardName] = useState("ICU");
  const [assigningRoster, setAssigningRoster] = useState(false);

  // Submit leave form
  const [leaveStaffId, setLeaveStaffId] = useState("");
  const [leaveStart, setLeaveStart] = useState(() => new Date().toISOString().slice(0, 10));
  const [leaveEnd, setLeaveEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [leaveReason, setLeaveReason] = useState("");
  const [submittingLeave, setSubmittingLeave] = useState(false);
  const [decidingLeaveId, setDecidingLeaveId] = useState<string | null>(null);

  // Staff Detail Modal
  const [detailStaff, setDetailStaff] = useState<StaffRead | null>(null);
  const [loadingDetailId, setLoadingDetailId] = useState<string | null>(null);

  // Staff Create / Edit Modal
  const [staffModalOpen, setStaffModalOpen] = useState(false);
  const [editingStaffId, setEditingStaffId] = useState<string | null>(null);
  const [savingStaff, setSavingStaff] = useState(false);
  const [formFullName, setFormFullName] = useState("");
  const [formRoleName, setFormRoleName] = useState<string>("doctor");
  const [formDepartment, setFormDepartment] = useState("General");
  const [formSpecialization, setFormSpecialization] = useState("");
  const [formRegNumber, setFormRegNumber] = useState("");
  const [formPhone, setFormPhone] = useState("");
  const [formEmail, setFormEmail] = useState("");
  const [formJoiningDate, setFormJoiningDate] = useState("");
  const [formStatus, setFormStatus] = useState<"active" | "inactive" | "on_leave">("active");
  const [formUsername, setFormUsername] = useState("");
  const [formPassword, setFormPassword] = useState("");
  const [formAdminLevel, setFormAdminLevel] = useState("");

  // Deactivate ConfirmDialog
  const [deactivateTarget, setDeactivateTarget] = useState<StaffRead | null>(null);
  const [deactivatingStaff, setDeactivatingStaff] = useState(false);

  const loadAll = useCallback(
    async (options: { silent?: boolean } = {}) => {
      if (!options.silent) {
        setLoading(true);
      }
      setLoadError(null);

      const [sRes, rRes, lRes, aRes] = await Promise.all([
        apiClient.GET("/api/v1/staff"),
        apiClient.GET("/api/v1/rosters"),
        apiClient.GET("/api/v1/staff/leaves"),
        apiClient.GET("/api/v1/attendance/reports")
      ]);

      const firstError = sRes.error || rRes.error || lRes.error || aRes.error;
      if (firstError) {
        const msg = extractApiError(firstError, tCommon("errorGeneric"));
        setLoadError(msg);
        if (!options.silent) {
          pushToast({ title: msg, variant: "error" });
        }
      }

      const stRows = sRes.data ?? [];
      setStaffList(stRows);
      if (stRows.length > 0) {
        setStaffId((prev) => (prev && stRows.some((s) => s.id === prev) ? prev : stRows[0].id));
        setLeaveStaffId((prev) =>
          prev && stRows.some((s) => s.id === prev) ? prev : stRows[0].id
        );
      }
      setRosters(rRes.data ?? []);
      const lvRows = lRes.data ?? [];
      setLeaves(lvRows);
      const reportObj = aRes.data as { summary_by_staff?: AttendanceSummaryRow[] } | undefined;
      setAttSummary(reportObj?.summary_by_staff ?? []);

      const pendingLeaves = lvRows.filter((x) => x.status === "pending");
      if (pendingLeaves.length > 0) {
        const subEntries = await Promise.all(
          pendingLeaves.map(async (lv) => {
            const subRes = await apiClient.GET("/api/v1/staff/leaves/{leave_id}/substitutes", {
              params: { path: { leave_id: lv.id } }
            });
            return { leaveId: lv.id, subs: subRes.data ?? [] };
          })
        );
        const nextByLeave: Record<string, StaffRead[]> = {};
        const defaults: Record<string, string> = {};
        for (const item of subEntries) {
          nextByLeave[item.leaveId] = item.subs;
          if (item.subs.length > 0) {
            defaults[item.leaveId] = item.subs[0].id;
          }
        }
        setSubByLeave(nextByLeave);
        setChosenSub((prev) => {
          const merged = { ...prev };
          for (const [k, v] of Object.entries(defaults)) {
            if (!merged[k]) merged[k] = v;
          }
          return merged;
        });
      }

      setLoading(false);
    },
    [pushToast, tCommon]
  );

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const { status: wsStatus } = useWebSocket("/ws/admin", {
    onMessage: () => {
      void loadAll({ silent: true });
    },
    onReconnect: () => {
      void loadAll({ silent: true });
    }
  });

  const staffNameMap = useMemo(() => {
    const map = new Map<string, StaffRead>();
    for (const s of staffList) {
      map.set(s.id, s);
    }
    return map;
  }, [staffList]);

  const openAddStaffModal = () => {
    if (!canWriteStaff) return;
    setEditingStaffId(null);
    setFormFullName("");
    setFormRoleName("doctor");
    setFormDepartment("General");
    setFormSpecialization("");
    setFormRegNumber("");
    setFormPhone("");
    setFormEmail("");
    setFormJoiningDate("");
    setFormStatus("active");
    setFormUsername("");
    setFormPassword("");
    setFormAdminLevel("");
    setStaffModalOpen(true);
  };

  const handleViewStaffDetail = async (id: string) => {
    if (loadingDetailId) return;
    setLoadingDetailId(id);
    const { data, error } = await apiClient.GET("/api/v1/staff/{staff_id}", {
      params: { path: { staff_id: id } }
    });
    setLoadingDetailId(null);
    if (error || !data) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    setDetailStaff(data);
  };

  const openEditStaffModal = async (staff: StaffRead) => {
    if (!canWriteStaff || loadingDetailId) return;
    setLoadingDetailId(staff.id);
    const { data, error } = await apiClient.GET("/api/v1/staff/{staff_id}", {
      params: { path: { staff_id: staff.id } }
    });
    setLoadingDetailId(null);
    if (error || !data) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    setEditingStaffId(data.id);
    setFormFullName(data.full_name);
    setFormRoleName(data.role_name);
    setFormDepartment(data.department);
    setFormSpecialization(data.specialization ?? "");
    setFormRegNumber(data.registration_number ?? "");
    setFormPhone(data.phone);
    setFormEmail(data.email ?? "");
    setFormJoiningDate(data.joining_date ?? "");
    setFormStatus(
      data.status === "inactive" || data.status === "on_leave" ? data.status : "active"
    );
    setFormUsername("");
    setFormPassword("");
    setFormAdminLevel("");
    setStaffModalOpen(true);
  };

  const handleSaveStaff = async (e: FormEvent) => {
    e.preventDefault();
    if (!canWriteStaff || savingStaff) return;
    setSavingStaff(true);

    if (editingStaffId) {
      const { error } = await apiClient.PATCH("/api/v1/staff/{staff_id}", {
        params: { path: { staff_id: editingStaffId } },
        body: {
          full_name: formFullName.trim(),
          role_name: formRoleName,
          department: formDepartment.trim() || "General",
          specialization: formSpecialization.trim() || null,
          registration_number: formRegNumber.trim() || null,
          phone: formPhone.trim(),
          email: formEmail.trim() || null,
          joining_date: formJoiningDate || null,
          status: formStatus
        }
      });
      setSavingStaff(false);
      if (error) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
    } else {
      const { error } = await apiClient.POST("/api/v1/staff", {
        body: {
          full_name: formFullName.trim(),
          role_name: formRoleName,
          department: formDepartment.trim() || "General",
          specialization: formSpecialization.trim() || null,
          registration_number: formRegNumber.trim() || null,
          phone: formPhone.trim(),
          email: formEmail.trim() || null,
          joining_date: formJoiningDate || null,
          status: formStatus,
          username: formUsername.trim() || null,
          password: formPassword || null,
          admin_level: formRoleName === "admin" && formAdminLevel ? formAdminLevel : null
        }
      });
      setSavingStaff(false);
      if (error) {
        pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
        return;
      }
    }

    pushToast({ title: t("staffSavedToast"), variant: "success" });
    setStaffModalOpen(false);
    await loadAll();
  };

  const handleConfirmDeactivate = async () => {
    if (!deactivateTarget || !canDeleteStaff || deactivatingStaff) return;
    setDeactivatingStaff(true);
    const { error } = await apiClient.DELETE("/api/v1/staff/{staff_id}", {
      params: { path: { staff_id: deactivateTarget.id } }
    });
    setDeactivatingStaff(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("staffDeactivatedToast"), variant: "success" });
    setDeactivateTarget(null);
    await loadAll();
  };

  const handleAssignRoster = async (e: FormEvent) => {
    e.preventDefault();
    if (!staffId || !canManageOps || assigningRoster) return;
    setAssigningRoster(true);
    const { error } = await apiClient.POST("/api/v1/rosters", {
      body: {
        staff_id: staffId,
        shift,
        roster_date: rosterDate,
        ward_name: wardName.trim() || undefined
      }
    });
    setAssigningRoster(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const handleSubmitLeave = async (e: FormEvent) => {
    e.preventDefault();
    if (!leaveStaffId || !canReadStaff || submittingLeave) return;
    setSubmittingLeave(true);
    const { error } = await apiClient.POST("/api/v1/staff/leaves", {
      body: {
        staff_id: leaveStaffId,
        start_date: leaveStart,
        end_date: leaveEnd,
        reason: leaveReason.trim()
      }
    });
    setSubmittingLeave(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("leaveSubmittedToast"), variant: "success" });
    setLeaveReason("");
    await loadAll();
  };

  const handleLeaveDecision = async (leaveId: string, status: "approved" | "rejected") => {
    if (!canManageOps || decidingLeaveId) return;
    setDecidingLeaveId(leaveId);
    const { error } = await apiClient.PUT("/api/v1/staff/leaves/{leave_id}/decision", {
      params: { path: { leave_id: leaveId } },
      body: {
        status,
        substitute_staff_id: status === "approved" ? chosenSub[leaveId] || undefined : undefined
      }
    });
    setDecidingLeaveId(null);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadAll();
  };

  const formatStaffStatus = (status: string) =>
    status === "active" ? tStatus("active") : status.replace(/_/g, " ");

  const staffColumns: ColumnDef<StaffRead>[] = useMemo(
    () => [
      {
        key: "staff_code",
        header: "ID",
        sortValue: (row) => row.staff_code,
        render: (row) => <span className="font-mono text-xs font-semibold">{row.staff_code}</span>
      },
      {
        key: "full_name",
        header: tAuth("fullName"),
        sortValue: (row) => row.full_name,
        render: (row) => (
          <div className="min-w-0">
            <p className="font-medium text-foreground">{row.full_name}</p>
            {row.specialization ? (
              <p className="text-xs text-muted-foreground">{row.specialization}</p>
            ) : null}
          </div>
        )
      },
      {
        key: "role_name",
        header: t("staffRoleLabel"),
        sortValue: (row) => row.role_name,
        render: (row) => <Badge tone="info">{row.role_name.replace(/_/g, " ")}</Badge>
      },
      {
        key: "department",
        header: tAdminSched("department"),
        sortValue: (row) => row.department,
        render: (row) => <span className="text-sm text-foreground">{row.department}</span>
      },
      {
        key: "phone",
        header: t("staffPhoneLabel"),
        render: (row) => <span className="font-mono text-xs text-muted-foreground">{row.phone}</span>
      },
      {
        key: "status",
        header: "Status",
        sortValue: (row) => row.status,
        render: (row) => (
          <StatusBadge label={formatStaffStatus(row.status)} tone={staffTone(row.status)} />
        )
      },
      {
        key: "actions",
        header: tCommon("actions"),
        render: (row) => (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              loading={loadingDetailId === row.id}
              disabled={Boolean(loadingDetailId)}
              leftIcon={<Eye className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => void handleViewStaffDetail(row.id)}
              aria-label={`${row.full_name}`}
            >
              {row.staff_code}
            </Button>
            {canWriteStaff ? (
              <Button
                variant="outline"
                size="sm"
                loading={loadingDetailId === row.id}
                disabled={Boolean(loadingDetailId)}
                leftIcon={<Pencil className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={() => void openEditStaffModal(row)}
              >
                {t("editStaffBtn")}
              </Button>
            ) : null}
            {canDeleteStaff ? (
              <Button
                variant="danger"
                size="sm"
                disabled={row.status === "inactive" || deactivatingStaff}
                leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={() => setDeactivateTarget(row)}
              >
                {t("deactivateStaffBtn")}
              </Button>
            ) : null}
          </div>
        )
      }
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [canDeleteStaff, canWriteStaff, deactivatingStaff, loadingDetailId, t, tAdminSched, tAuth, tCommon]
  );

  return (
    <div className="space-y-6 rounded-xl border border-border bg-card p-5 shadow-subtle">
      <WsStatusBanner status={wsStatus} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-foreground">{t("title")}</h2>
        <div className="flex flex-wrap items-center gap-2">
          {canWriteStaff ? (
            <Button
              variant="primary"
              size="sm"
              leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={openAddStaffModal}
            >
              {t("addStaffBtn")}
            </Button>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            loading={loading}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
            onClick={() => void loadAll()}
          >
            {tCommon("refresh")}
          </Button>
        </div>
      </div>

      {loadError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          <span>{loadError}</span>
          <Button variant="outline" size="sm" loading={loading} onClick={() => void loadAll()}>
            {tCommon("refresh")}
          </Button>
        </div>
      ) : null}

      {/* Staff Directory CRUD */}
      <section className="space-y-3">
        <h3 className="text-sm font-semibold text-foreground">{t("directoryTitle")}</h3>
        <DataTable
          rows={staffList}
          columns={staffColumns}
          rowKey={(row) => row.id}
          searchFilter={(row, q) =>
            row.staff_code.toLowerCase().includes(q) ||
            row.full_name.toLowerCase().includes(q) ||
            row.role_name.toLowerCase().includes(q) ||
            row.department.toLowerCase().includes(q) ||
            row.phone.toLowerCase().includes(q)
          }
          pageSize={6}
        />
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Roster Assignment */}
        <form
          onSubmit={(e) => void handleAssignRoster(e)}
          className="min-w-0 space-y-3 rounded-lg border border-border bg-card p-4"
        >
          <h3 className="text-sm font-semibold text-foreground">{t("rosterTitle")}</h3>
          <FormField id="ops-staff" label={t("staffSelect")}>
            <Select
              id="ops-staff"
              value={staffId}
              disabled={!canManageOps}
              onChange={(e) => setStaffId(e.target.value)}
            >
              {staffList.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.staff_code} · {s.full_name} ({s.role_name})
                </option>
              ))}
            </Select>
          </FormField>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <FormField id="ops-shift" label={t("shift")} className="min-w-0">
              <Select
                id="ops-shift"
                value={shift}
                disabled={!canManageOps}
                onChange={(e) => setShift(e.target.value as typeof shift)}
              >
                <option value="morning">{tAdminSched("shifts.morning")}</option>
                <option value="evening">{tAdminSched("shifts.evening")}</option>
                <option value="night">{tAdminSched("shifts.night")}</option>
              </Select>
            </FormField>
            <FormField id="ops-date" label={t("rosterDate")} className="min-w-0">
              <Input
                id="ops-date"
                type="date"
                value={rosterDate}
                disabled={!canManageOps}
                onChange={(e) => setRosterDate(e.target.value)}
              />
            </FormField>
            <FormField id="ops-ward" label={t("wardName")} className="min-w-0">
              <Input
                id="ops-ward"
                value={wardName}
                disabled={!canManageOps}
                onChange={(e) => setWardName(e.target.value)}
              />
            </FormField>
          </div>
          <Button
            type="submit"
            fullWidth
            loading={assigningRoster}
            disabled={!canManageOps || !staffId || assigningRoster}
          >
            {t("assignRosterBtn")}
          </Button>
          {rosters.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="space-y-1.5 text-xs text-muted-foreground">
              {rosters.slice(0, 5).map((r) => {
                const member = staffNameMap.get(r.staff_id);
                return (
                  <li
                    key={r.id}
                    className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-foreground"
                  >
                    {r.roster_date} · {r.shift} · {r.ward_name ?? "—"} (
                    {member ? member.full_name : r.role_name})
                  </li>
                );
              })}
            </ul>
          )}

          {/* Submit Leave Request */}
          <div className="border-t border-border pt-4">
            <h3 className="mb-3 text-sm font-semibold text-foreground">{t("submitLeaveBtn")}</h3>
            <div className="space-y-3">
              <FormField id="ops-leave-staff" label={t("staffSelect")}>
                <Select
                  id="ops-leave-staff"
                  value={leaveStaffId}
                  disabled={!canReadStaff}
                  onChange={(e) => setLeaveStaffId(e.target.value)}
                >
                  {staffList.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.staff_code} · {s.full_name}
                    </option>
                  ))}
                </Select>
              </FormField>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <FormField id="ops-leave-start" label={t("leaveStartLabel")} className="min-w-0">
                  <Input
                    id="ops-leave-start"
                    type="date"
                    value={leaveStart}
                    disabled={!canReadStaff}
                    onChange={(e) => setLeaveStart(e.target.value)}
                  />
                </FormField>
                <FormField id="ops-leave-end" label={t("leaveEndLabel")} className="min-w-0">
                  <Input
                    id="ops-leave-end"
                    type="date"
                    value={leaveEnd}
                    disabled={!canReadStaff}
                    onChange={(e) => setLeaveEnd(e.target.value)}
                  />
                </FormField>
              </div>
              <FormField id="ops-leave-reason" label={t("leaveReasonLabel")} required>
                <Textarea
                  id="ops-leave-reason"
                  value={leaveReason}
                  disabled={!canReadStaff}
                  onChange={(e) => setLeaveReason(e.target.value)}
                />
              </FormField>
              <Button
                type="button"
                variant="secondary"
                fullWidth
                loading={submittingLeave}
                disabled={
                  !canReadStaff ||
                  !leaveStaffId ||
                  leaveReason.trim().length < 3 ||
                  submittingLeave
                }
                onClick={(e) => void handleSubmitLeave(e)}
              >
                {t("submitLeaveBtn")}
              </Button>
            </div>
          </div>
        </form>

        {/* Attendance & Leaves Approval */}
        <div className="min-w-0 space-y-3 rounded-lg border border-border bg-card p-4">
          <h3 className="text-sm font-semibold text-foreground">{t("attendanceTitle")}</h3>
          {attSummary.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="space-y-2 text-xs">
              {attSummary.map((row) => (
                <li
                  key={row.staff_code}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2"
                >
                  <span className="font-mono font-semibold text-foreground">{row.staff_code}</span>
                  <span className="text-muted-foreground">
                    {t("workedMin")}: {row.worked_minutes} · {t("overtimeMin")}:{" "}
                    {row.overtime_minutes}
                  </span>
                </li>
              ))}
            </ul>
          )}

          <h3 className="pt-2 text-sm font-semibold text-foreground">{t("leavesTitle")}</h3>
          {leaves.length === 0 ? (
            <EmptyState title={tCommon("noData")} className="py-4" />
          ) : (
            <ul className="space-y-2 text-xs">
              {leaves.map((lv) => {
                const member = staffNameMap.get(lv.staff_id);
                const statusLabel =
                  lv.status === "pending" || lv.status === "approved" || lv.status === "rejected"
                    ? tStatus(lv.status)
                    : lv.status;
                return (
                  <li key={lv.id} className="space-y-2 rounded-md border border-border p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        {member ? (
                          <p className="font-semibold text-foreground">
                            {member.full_name} ({member.staff_code})
                          </p>
                        ) : null}
                        <p className="text-muted-foreground">
                          {lv.start_date} → {lv.end_date}: {lv.reason}
                        </p>
                      </div>
                      <StatusBadge label={statusLabel} tone={leaveTone(lv.status)} />
                    </div>
                    {lv.status === "pending" ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <Select
                          value={chosenSub[lv.id] ?? ""}
                          disabled={!canManageOps || decidingLeaveId === lv.id}
                          onChange={(e) =>
                            setChosenSub((prev) => ({ ...prev, [lv.id]: e.target.value }))
                          }
                          className="min-w-[160px] flex-1"
                        >
                          <option value="">{tCommon("noData")}</option>
                          {(subByLeave[lv.id] ?? []).map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.full_name}
                            </option>
                          ))}
                        </Select>
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          loading={decidingLeaveId === lv.id}
                          disabled={!canManageOps || Boolean(decidingLeaveId)}
                          onClick={() => void handleLeaveDecision(lv.id, "approved")}
                        >
                          {t("approveSubBtn")}
                        </Button>
                        <Button
                          type="button"
                          variant="danger"
                          size="sm"
                          loading={decidingLeaveId === lv.id}
                          disabled={!canManageOps || Boolean(decidingLeaveId)}
                          onClick={() => void handleLeaveDecision(lv.id, "rejected")}
                        >
                          {t("rejectBtn")}
                        </Button>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      {/* Staff Detail Modal */}
      <Modal
        open={Boolean(detailStaff)}
        onClose={() => setDetailStaff(null)}
        title={detailStaff ? `${detailStaff.full_name} (${detailStaff.staff_code})` : ""}
        size="md"
        footer={
          <Button variant="outline" onClick={() => setDetailStaff(null)}>
            {tCommon("close")}
          </Button>
        }
      >
        {detailStaff ? (
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">{t("staffRoleLabel")}</dt>
              <dd className="font-medium text-foreground">
                {detailStaff.role_name.replace(/_/g, " ")}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">{tAdminSched("department")}</dt>
              <dd className="font-medium text-foreground">{detailStaff.department}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">{tAdminSched("specialty")}</dt>
              <dd className="font-medium text-foreground">
                {detailStaff.specialization ?? "—"}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">
                {tReception("registrationNumber")}
              </dt>
              <dd className="font-medium text-foreground">
                {detailStaff.registration_number ?? "—"}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">{t("staffPhoneLabel")}</dt>
              <dd className="font-mono text-foreground">{detailStaff.phone}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">{tAuth("email")}</dt>
              <dd className="break-all text-foreground">{detailStaff.email ?? "—"}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">Status</dt>
              <dd>
                <StatusBadge
                  label={formatStaffStatus(detailStaff.status)}
                  tone={staffTone(detailStaff.status)}
                />
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">Joining Date</dt>
              <dd className="text-foreground">{detailStaff.joining_date ?? "—"}</dd>
            </div>
          </dl>
        ) : null}
      </Modal>

      {/* Create / Edit Staff Modal */}
      <Modal
        open={staffModalOpen}
        onClose={() => {
          if (!savingStaff) setStaffModalOpen(false);
        }}
        closeOnBackdrop={!savingStaff}
        title={editingStaffId ? t("editStaffBtn") : t("addStaffBtn")}
        size="lg"
      >
        <form onSubmit={(e) => void handleSaveStaff(e)} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormField id="stf-name" label={tAuth("fullName")} required className="min-w-0">
            <Input
              id="stf-name"
              required
              minLength={2}
              value={formFullName}
              onChange={(e) => setFormFullName(e.target.value)}
            />
          </FormField>
          <FormField id="stf-role" label={t("staffRoleLabel")} required className="min-w-0">
            <Select
              id="stf-role"
              value={formRoleName}
              onChange={(e) => setFormRoleName(e.target.value)}
            >
              {STAFF_ROLES.map((r) => (
                <option key={r} value={r}>
                  {r.replace(/_/g, " ")}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField id="stf-dept" label={tAdminSched("department")} className="min-w-0">
            <Input
              id="stf-dept"
              value={formDepartment}
              onChange={(e) => setFormDepartment(e.target.value)}
            />
          </FormField>
          <FormField id="stf-spec" label={tAdminSched("specialty")} className="min-w-0">
            <Input
              id="stf-spec"
              value={formSpecialization}
              onChange={(e) => setFormSpecialization(e.target.value)}
            />
          </FormField>
          <FormField id="stf-reg" label={tReception("registrationNumber")} className="min-w-0">
            <Input
              id="stf-reg"
              value={formRegNumber}
              onChange={(e) => setFormRegNumber(e.target.value)}
            />
          </FormField>
          <FormField id="stf-phone" label={t("staffPhoneLabel")} required className="min-w-0">
            <Input
              id="stf-phone"
              required
              minLength={6}
              value={formPhone}
              onChange={(e) => setFormPhone(e.target.value)}
            />
          </FormField>
          <FormField id="stf-email" label={tAuth("email")} className="min-w-0">
            <Input
              id="stf-email"
              type="email"
              value={formEmail}
              onChange={(e) => setFormEmail(e.target.value)}
            />
          </FormField>
          <FormField id="stf-status" label="Status" className="min-w-0">
            <Select
              id="stf-status"
              value={formStatus}
              onChange={(e) => setFormStatus(e.target.value as typeof formStatus)}
            >
              <option value="active">{tStatus("active")}</option>
              <option value="on_leave">on leave</option>
              <option value="inactive">inactive</option>
            </Select>
          </FormField>
          <FormField id="stf-join" label="Joining Date" className="min-w-0">
            <Input
              id="stf-join"
              type="date"
              value={formJoiningDate}
              onChange={(e) => setFormJoiningDate(e.target.value)}
            />
          </FormField>

          {!editingStaffId ? (
            <>
              <FormField id="stf-user" label={tAuth("username")} className="min-w-0">
                <Input
                  id="stf-user"
                  value={formUsername}
                  onChange={(e) => setFormUsername(e.target.value)}
                />
              </FormField>
              <FormField id="stf-pass" label={tAuth("password")} className="min-w-0">
                <Input
                  id="stf-pass"
                  type="password"
                  minLength={6}
                  value={formPassword}
                  onChange={(e) => setFormPassword(e.target.value)}
                />
              </FormField>
              {formRoleName === "admin" ? (
                <FormField id="stf-adm-lvl" label="Admin Level" className="min-w-0">
                  <Select
                    id="stf-adm-lvl"
                    value={formAdminLevel}
                    onChange={(e) => setFormAdminLevel(e.target.value)}
                  >
                    <option value="">—</option>
                    {ADMIN_LEVELS.map((lvl) => (
                      <option key={lvl} value={lvl}>
                        {lvl.replace(/_/g, " ")}
                      </option>
                    ))}
                  </Select>
                </FormField>
              ) : null}
            </>
          ) : null}

          <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4 sm:col-span-2">
            <Button
              type="button"
              variant="outline"
              disabled={savingStaff}
              onClick={() => setStaffModalOpen(false)}
            >
              {tCommon("cancel")}
            </Button>
            <Button type="submit" loading={savingStaff} disabled={savingStaff}>
              {tCommon("save")}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Deactivate Staff Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(deactivateTarget)}
        title={t("deactivateStaffBtn")}
        description={
          deactivateTarget
            ? `${deactivateTarget.full_name} (${deactivateTarget.staff_code})`
            : ""
        }
        confirmLabel={t("deactivateStaffBtn")}
        destructive
        loading={deactivatingStaff}
        onCancel={() => {
          if (!deactivatingStaff) setDeactivateTarget(null);
        }}
        onConfirm={() => void handleConfirmDeactivate()}
      />
    </div>
  );
}
