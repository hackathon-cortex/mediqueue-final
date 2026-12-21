"use client";

import { Check, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type StaffRead = components["schemas"]["StaffRead"];
type DoctorScheduleResponse = components["schemas"]["DoctorScheduleResponse"];
type CoveringDoctorSuggestion = components["schemas"]["CoveringDoctorSuggestion"];

export function AdminSchedulingPanel() {
  const t = useTranslations("adminScheduling");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { pushToast } = useToast();
  const { hasPermission } = useAuth();

  const canWriteSchedule = hasPermission("scheduling:write");

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [schedule, setSchedule] = useState<DoctorScheduleResponse | null>(null);
  const [covering, setCovering] = useState<CoveringDoctorSuggestion[]>([]);

  const [doctorsLoading, setDoctorsLoading] = useState(true);
  const [scheduleLoading, setScheduleLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [scheduleError, setScheduleError] = useState<string | null>(null);

  const [savingProfile, setSavingProfile] = useState(false);
  const [updatingDuty, setUpdatingDuty] = useState<"on_duty" | "on_call" | "off_duty" | null>(null);
  const [addingRoster, setAddingRoster] = useState(false);
  const [addingLeave, setAddingLeave] = useState(false);

  const lastSyncedDoctorIdRef = useRef<string>("");

  // Profile form
  const [specialty, setSpecialty] = useState("");
  const [department, setDepartment] = useState("");
  const [fee, setFee] = useState("500.00");
  const [slotMinutes, setSlotMinutes] = useState(15);
  const [assignmentType, setAssignmentType] = useState("opd");

  // Roster form
  const [dayOfWeek, setDayOfWeek] = useState(0);
  const [shift, setShift] = useState("morning");
  const [startTime, setStartTime] = useState("09:00");
  const [endTime, setEndTime] = useState("13:00");
  const [isOnCall, setIsOnCall] = useState(false);

  // Leave form
  const [leaveStart, setLeaveStart] = useState(() => new Date().toISOString().slice(0, 10));
  const [leaveEnd, setLeaveEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [leaveReason, setLeaveReason] = useState("");

  const syncProfileForm = useCallback((data: DoctorScheduleResponse) => {
    setSpecialty(data.profile.specialty);
    setDepartment(data.profile.department);
    setFee(String(data.profile.consultation_fee));
    setSlotMinutes(data.profile.slot_duration_minutes);
    setAssignmentType(data.profile.assignment_type);
  }, []);

  const loadDoctors = useCallback(async () => {
    setDoctorsLoading(true);
    setLoadError(null);
    const { data, error } = await apiClient.GET("/api/v1/staff", {
      params: { query: { role: "doctor" } }
    });
    if (error) {
      const msg = extractApiError(error, tCommon("errorGeneric"));
      setLoadError(msg);
      pushToast({ title: msg, variant: "error" });
      setDoctorsLoading(false);
      return;
    }
    const list = data ?? [];
    setDoctors(list);
    if (list.length > 0) {
      setSelectedDoctorId((prev) => (prev && list.some((d) => d.id === prev) ? prev : list[0].id));
    } else {
      setSelectedDoctorId("");
    }
    setDoctorsLoading(false);
  }, [pushToast, tCommon]);

  const loadSchedule = useCallback(
    async (doctorId: string, options: { silent?: boolean; forceSyncForm?: boolean } = {}) => {
      if (!doctorId) return;
      if (!options.silent) {
        setScheduleLoading(true);
      }
      setScheduleError(null);

      const [schedRes, covRes] = await Promise.all([
        apiClient.GET("/api/v1/doctors/{doctor_id}/schedule", {
          params: { path: { doctor_id: doctorId } }
        }),
        apiClient.GET("/api/v1/doctors/{doctor_id}/covering-suggestion", {
          params: { path: { doctor_id: doctorId } }
        })
      ]);

      if (schedRes.error || !schedRes.data) {
        const msg = extractApiError(schedRes.error, tCommon("errorGeneric"));
        setScheduleError(msg);
        if (!options.silent) {
          setSchedule(null);
          pushToast({ title: msg, variant: "error" });
        }
        setScheduleLoading(false);
        return;
      }

      setSchedule(schedRes.data);
      if (options.forceSyncForm || lastSyncedDoctorIdRef.current !== doctorId) {
        syncProfileForm(schedRes.data);
        lastSyncedDoctorIdRef.current = doctorId;
      }

      if (covRes.error) {
        setCovering([]);
      } else {
        setCovering(covRes.data ?? []);
      }
      setScheduleLoading(false);
    },
    [pushToast, syncProfileForm, tCommon]
  );

  useEffect(() => {
    void loadDoctors();
  }, [loadDoctors]);

  useEffect(() => {
    if (selectedDoctorId) {
      void loadSchedule(selectedDoctorId);
    }
  }, [selectedDoctorId, loadSchedule]);

  const { status: wsStatus } = useWebSocket("/ws/slots", {
    onMessage: () => {
      if (selectedDoctorId) {
        void loadSchedule(selectedDoctorId, { silent: true });
      }
    },
    onReconnect: () => {
      void loadDoctors();
      if (selectedDoctorId) {
        void loadSchedule(selectedDoctorId, { silent: true });
      }
    }
  });

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId || !canWriteSchedule || savingProfile) return;
    setSavingProfile(true);
    const { error } = await apiClient.PUT("/api/v1/doctors/{doctor_id}/profile", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: {
        specialty: specialty.trim(),
        department: department.trim(),
        consultation_fee: fee,
        slot_duration_minutes: Number(slotMinutes),
        duty_status: schedule?.profile.duty_status ?? "on_duty",
        assignment_type: assignmentType
      }
    });
    setSavingProfile(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("profileSaved"), variant: "success" });
    await loadSchedule(selectedDoctorId, { forceSyncForm: true });
  };

  const handleDutyChange = async (dutyStatus: "on_duty" | "off_duty" | "on_call") => {
    if (!selectedDoctorId || !canWriteSchedule || updatingDuty) return;
    setUpdatingDuty(dutyStatus);
    const { data, error } = await apiClient.PUT("/api/v1/doctors/{doctor_id}/duty-status", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: { duty_status: dutyStatus }
    });
    setUpdatingDuty(null);
    if (error || !data) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("dutyUpdated"), variant: "success" });
    const suggestions = data.covering_suggestions ?? [];
    if (suggestions.length > 0) {
      setCovering(suggestions);
    }
    await loadSchedule(selectedDoctorId);
  };

  const handleAddRoster = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId || !canWriteSchedule || addingRoster) return;
    setAddingRoster(true);
    const { error } = await apiClient.POST("/api/v1/doctors/{doctor_id}/rosters", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: {
        day_of_week: Number(dayOfWeek),
        shift,
        start_time: `${startTime}:00`,
        end_time: `${endTime}:00`,
        assignment: assignmentType === "icu" ? "icu" : "opd",
        is_on_call: isOnCall
      }
    });
    setAddingRoster(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("rosterAdded"), variant: "success" });
    await loadSchedule(selectedDoctorId);
  };

  const handleAddLeave = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId || !canWriteSchedule || addingLeave) return;
    setAddingLeave(true);
    const { error } = await apiClient.POST("/api/v1/doctors/{doctor_id}/leaves", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: {
        start_date: leaveStart,
        end_date: leaveEnd,
        reason: leaveReason.trim(),
        status: "approved"
      }
    });
    setAddingLeave(false);
    if (error) {
      pushToast({ title: extractApiError(error, tCommon("errorGeneric")), variant: "error" });
      return;
    }
    pushToast({ title: t("leaveAdded"), variant: "success" });
    setLeaveReason("");
    await loadSchedule(selectedDoctorId);
  };

  const dutyTone = (d: string): StatusTone =>
    d === "on_duty" ? "success" : d === "on_call" ? "info" : "warning";

  return (
    <div className="space-y-6">
      <WsStatusBanner status={wsStatus} />

      <PageHeader
        title={t("title")}
        description={t("subtitle")}
        actions={
          <Button
            variant="outline"
            size="sm"
            loading={doctorsLoading || scheduleLoading}
            leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
            onClick={() => {
              void loadDoctors();
              if (selectedDoctorId) {
                void loadSchedule(selectedDoctorId);
              }
            }}
          >
            {tCommon("refresh")}
          </Button>
        }
      />

      {loadError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
        >
          <span>{loadError}</span>
          <Button
            variant="outline"
            size="sm"
            loading={doctorsLoading}
            onClick={() => void loadDoctors()}
          >
            {tCommon("refresh")}
          </Button>
        </div>
      ) : null}

      {doctorsLoading ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : doctors.length === 0 ? (
        <EmptyState
          title={tCommon("noData")}
          action={
            <Button variant="outline" size="sm" onClick={() => void loadDoctors()}>
              {tCommon("refresh")}
            </Button>
          }
        />
      ) : (
        <>
          <div className="max-w-sm">
            <FormField id="adminDoctorSelect" label={t("selectDoctor")}>
              <Select
                id="adminDoctorSelect"
                value={selectedDoctorId}
                onChange={(e) => setSelectedDoctorId(e.target.value)}
              >
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} ({d.staff_code})
                  </option>
                ))}
              </Select>
            </FormField>
          </div>

          {scheduleError && !schedule ? (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-danger-border bg-status-danger-bg px-4 py-3 text-sm text-status-danger-fg"
            >
              <span>{scheduleError}</span>
              <Button
                variant="outline"
                size="sm"
                loading={scheduleLoading}
                onClick={() => void loadSchedule(selectedDoctorId)}
              >
                {tCommon("refresh")}
              </Button>
            </div>
          ) : scheduleLoading && !schedule ? (
            <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
          ) : !schedule ? (
            <EmptyState title={tCommon("noData")} />
          ) : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Doctor Profile & Duty Status */}
              <section className="min-w-0 rounded-xl border border-border bg-card p-5 shadow-subtle">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold text-foreground">
                    {schedule.profile.full_name}
                  </h2>
                  <StatusBadge
                    label={tStatus(schedule.profile.duty_status)}
                    tone={dutyTone(schedule.profile.duty_status)}
                  />
                </div>

                <div className="mt-3 flex flex-wrap gap-2">
                  {(["on_duty", "on_call", "off_duty"] as const).map((st) => {
                    const active = schedule.profile.duty_status === st;
                    return (
                      <Button
                        key={st}
                        type="button"
                        size="sm"
                        variant={active ? "primary" : "outline"}
                        loading={updatingDuty === st}
                        disabled={!canWriteSchedule || Boolean(updatingDuty)}
                        onClick={() => void handleDutyChange(st)}
                      >
                        {tStatus(st)}
                      </Button>
                    );
                  })}
                </div>

                <form onSubmit={handleSaveProfile} className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <FormField id="docSpec" label={t("specialty")} className="min-w-0">
                    <Input
                      id="docSpec"
                      value={specialty}
                      disabled={!canWriteSchedule}
                      onChange={(e) => setSpecialty(e.target.value)}
                    />
                  </FormField>
                  <FormField id="docDept" label={t("department")} className="min-w-0">
                    <Input
                      id="docDept"
                      value={department}
                      disabled={!canWriteSchedule}
                      onChange={(e) => setDepartment(e.target.value)}
                    />
                  </FormField>
                  <FormField id="docFee" label={t("fee")} className="min-w-0">
                    <Input
                      id="docFee"
                      type="number"
                      step="0.01"
                      value={fee}
                      disabled={!canWriteSchedule}
                      onChange={(e) => setFee(e.target.value)}
                    />
                  </FormField>
                  <FormField id="docSlotMin" label={t("slotMinutes")} className="min-w-0">
                    <Input
                      id="docSlotMin"
                      type="number"
                      min={5}
                      max={120}
                      value={slotMinutes}
                      disabled={!canWriteSchedule}
                      onChange={(e) => setSlotMinutes(Number(e.target.value))}
                    />
                  </FormField>
                  <div className="min-w-0 sm:col-span-2">
                    <Button
                      type="submit"
                      loading={savingProfile}
                      disabled={!canWriteSchedule || savingProfile}
                    >
                      {t("saveProfile")}
                    </Button>
                  </div>
                </form>

                <div className="mt-5 border-t border-border pt-4">
                  <p className="text-xs font-semibold uppercase text-muted-foreground">
                    {t("coveringDoctors")}
                  </p>
                  {covering.length === 0 ? (
                    <EmptyState title={t("noCovering")} className="mt-2 py-4" />
                  ) : (
                    <ul className="mt-2 space-y-2 text-sm">
                      {covering.map((c) => (
                        <li
                          key={c.doctor_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-subtle px-3 py-2"
                        >
                          <span className="font-medium text-foreground">{c.full_name}</span>
                          <StatusBadge
                            label={tStatus(c.duty_status)}
                            tone={dutyTone(c.duty_status)}
                          />
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>

              {/* Weekly Rosters & Leaves */}
              <div className="min-w-0 space-y-6">
                <section className="min-w-0 rounded-xl border border-border bg-card p-5 shadow-subtle">
                  <h2 className="text-base font-semibold text-foreground">
                    {t("addRosterTitle")}
                  </h2>
                  <form onSubmit={handleAddRoster} className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <FormField id="rosterDay" label={t("dayOfWeek")} className="min-w-0">
                      <Select
                        id="rosterDay"
                        value={dayOfWeek}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setDayOfWeek(Number(e.target.value))}
                      >
                        {[0, 1, 2, 3, 4, 5, 6].map((d) => (
                          <option key={d} value={d}>
                            {t(`days.${d}`)}
                          </option>
                        ))}
                      </Select>
                    </FormField>
                    <FormField id="rosterShift" label={t("shift")} className="min-w-0">
                      <Select
                        id="rosterShift"
                        value={shift}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setShift(e.target.value)}
                      >
                        <option value="morning">{t("shifts.morning")}</option>
                        <option value="evening">{t("shifts.evening")}</option>
                        <option value="night">{t("shifts.night")}</option>
                      </Select>
                    </FormField>
                    <FormField id="rosterStart" label={t("startTime")} className="min-w-0">
                      <Input
                        id="rosterStart"
                        type="time"
                        value={startTime}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setStartTime(e.target.value)}
                      />
                    </FormField>
                    <FormField id="rosterEnd" label={t("endTime")} className="min-w-0">
                      <Input
                        id="rosterEnd"
                        type="time"
                        value={endTime}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setEndTime(e.target.value)}
                      />
                    </FormField>
                    <div className="min-w-0 sm:col-span-2">
                      <Button
                        type="button"
                        role="checkbox"
                        aria-checked={isOnCall}
                        variant={isOnCall ? "secondary" : "outline"}
                        size="sm"
                        disabled={!canWriteSchedule}
                        onClick={() => setIsOnCall((v) => !v)}
                        leftIcon={
                          <span
                            className={`flex h-4 w-4 items-center justify-center rounded border ${
                              isOnCall
                                ? "border-primary bg-primary text-primary-foreground"
                                : "border-input bg-card"
                            }`}
                          >
                            {isOnCall ? <Check className="h-3 w-3" aria-hidden="true" /> : null}
                          </span>
                        }
                      >
                        {t("onCall")}
                      </Button>
                    </div>
                    <div className="min-w-0 sm:col-span-2">
                      <Button
                        type="submit"
                        loading={addingRoster}
                        disabled={!canWriteSchedule || addingRoster}
                      >
                        {t("addRosterBtn")}
                      </Button>
                    </div>
                  </form>

                  <h3 className="mt-4 text-xs font-semibold uppercase text-muted-foreground">
                    {t("rostersList")}
                  </h3>
                  {schedule.rosters.length === 0 ? (
                    <EmptyState title={t("noRosters")} className="mt-2 py-4" />
                  ) : (
                    <ul className="mt-2 space-y-1.5 text-xs">
                      {schedule.rosters.map((r) => (
                        <li
                          key={r.id}
                          className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-foreground"
                        >
                          {t(`days.${r.day_of_week}`)} · {t(`shifts.${r.shift}`)} ·{" "}
                          {r.start_time.slice(0, 5)}–{r.end_time.slice(0, 5)} ({r.assignment})
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="min-w-0 rounded-xl border border-border bg-card p-5 shadow-subtle">
                  <h2 className="text-base font-semibold text-foreground">
                    {t("addLeaveTitle")}
                  </h2>
                  <form onSubmit={handleAddLeave} className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <FormField id="leaveStart" label={t("leaveStart")} className="min-w-0">
                      <Input
                        id="leaveStart"
                        type="date"
                        value={leaveStart}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setLeaveStart(e.target.value)}
                      />
                    </FormField>
                    <FormField id="leaveEnd" label={t("leaveEnd")} className="min-w-0">
                      <Input
                        id="leaveEnd"
                        type="date"
                        value={leaveEnd}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setLeaveEnd(e.target.value)}
                      />
                    </FormField>
                    <FormField
                      id="leaveReason"
                      label={t("leaveReason")}
                      className="min-w-0 sm:col-span-2"
                      required
                    >
                      <Input
                        id="leaveReason"
                        required
                        value={leaveReason}
                        disabled={!canWriteSchedule}
                        onChange={(e) => setLeaveReason(e.target.value)}
                      />
                    </FormField>
                    <div className="min-w-0 sm:col-span-2">
                      <Button
                        type="submit"
                        variant="secondary"
                        loading={addingLeave}
                        disabled={!canWriteSchedule || addingLeave || !leaveReason.trim()}
                      >
                        {t("addLeaveBtn")}
                      </Button>
                    </div>
                  </form>

                  <h3 className="mt-4 text-xs font-semibold uppercase text-muted-foreground">
                    {t("leavesList")}
                  </h3>
                  {schedule.leaves.length === 0 ? (
                    <EmptyState title={t("noLeaves")} className="mt-2 py-4" />
                  ) : (
                    <ul className="mt-2 space-y-1.5 text-xs">
                      {schedule.leaves.map((lv) => (
                        <li
                          key={lv.id}
                          className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-foreground"
                        >
                          {lv.start_date} → {lv.end_date}: {lv.reason}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
