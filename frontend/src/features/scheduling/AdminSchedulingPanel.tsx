"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";

type StaffRead = components["schemas"]["StaffRead"];
type DoctorScheduleResponse = components["schemas"]["DoctorScheduleResponse"];
type CoveringDoctorSuggestion = components["schemas"]["CoveringDoctorSuggestion"];

export function AdminSchedulingPanel() {
  const t = useTranslations("adminScheduling");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { pushToast } = useToast();

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [schedule, setSchedule] = useState<DoctorScheduleResponse | null>(null);
  const [covering, setCovering] = useState<CoveringDoctorSuggestion[]>([]);
  const [loading, setLoading] = useState(false);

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

  const loadDoctors = useCallback(async () => {
    const { data } = await apiClient.GET("/api/v1/staff", {
      params: { query: { role: "doctor" } }
    });
    if (data && data.length > 0) {
      setDoctors(data);
      setSelectedDoctorId((prev) => prev || data[0].id);
    }
  }, []);

  const loadSchedule = useCallback(async (doctorId: string) => {
    if (!doctorId) return;
    setLoading(true);
    const [schedRes, covRes] = await Promise.all([
      apiClient.GET("/api/v1/doctors/{doctor_id}/schedule", {
        params: { path: { doctor_id: doctorId } }
      }),
      apiClient.GET("/api/v1/doctors/{doctor_id}/covering-suggestion", {
        params: { path: { doctor_id: doctorId } }
      })
    ]);
    if (schedRes.data) {
      setSchedule(schedRes.data);
      setSpecialty(schedRes.data.profile.specialty);
      setDepartment(schedRes.data.profile.department);
      setFee(String(schedRes.data.profile.consultation_fee));
      setSlotMinutes(schedRes.data.profile.slot_duration_minutes);
      setAssignmentType(schedRes.data.profile.assignment_type);
    }
    setCovering(covRes.data ?? []);
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadDoctors();
  }, [loadDoctors]);

  useEffect(() => {
    if (selectedDoctorId) {
      void loadSchedule(selectedDoctorId);
    }
  }, [selectedDoctorId, loadSchedule]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId) return;
    const { error } = await apiClient.PUT("/api/v1/doctors/{doctor_id}/profile", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: {
        specialty,
        department,
        consultation_fee: fee,
        slot_duration_minutes: Number(slotMinutes),
        duty_status: schedule?.profile.duty_status ?? "on_duty",
        assignment_type: assignmentType
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("profileSaved"), variant: "success" });
    void loadSchedule(selectedDoctorId);
  };

  const handleDutyChange = async (dutyStatus: "on_duty" | "off_duty" | "on_call") => {
    if (!selectedDoctorId) return;
    const { data, error } = await apiClient.PUT(
      "/api/v1/doctors/{doctor_id}/duty-status",
      {
        params: { path: { doctor_id: selectedDoctorId } },
        body: { duty_status: dutyStatus }
      }
    );
    if (error || !data) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("dutyUpdated"), variant: "success" });
    const suggestions = data.covering_suggestions ?? [];
    if (suggestions.length > 0) {
      setCovering(suggestions);
    }
    void loadSchedule(selectedDoctorId);
  };

  const handleAddRoster = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId) return;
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
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("rosterAdded"), variant: "success" });
    void loadSchedule(selectedDoctorId);
  };

  const handleAddLeave = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDoctorId) return;
    const { error } = await apiClient.POST("/api/v1/doctors/{doctor_id}/leaves", {
      params: { path: { doctor_id: selectedDoctorId } },
      body: {
        start_date: leaveStart,
        end_date: leaveEnd,
        reason: leaveReason.trim(),
        status: "approved"
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("leaveAdded"), variant: "success" });
    setLeaveReason("");
    void loadSchedule(selectedDoctorId);
  };

  const dutyTone = (d: string): StatusTone =>
    d === "on_duty" ? "success" : d === "on_call" ? "info" : "warning";

  return (
    <div className="space-y-6">
      <PageHeader title={t("title")} description={t("subtitle")} />

      <div className="max-w-sm">
        <FormField id="adminDoctorSelect" label={t("selectDoctor")}>
          <select
            id="adminDoctorSelect"
            value={selectedDoctorId}
            onChange={(e) => setSelectedDoctorId(e.target.value)}
            className="min-h-[44px] w-full rounded-lg border border-input bg-card px-3 text-sm"
          >
            {doctors.map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name} ({d.staff_code})
              </option>
            ))}
          </select>
        </FormField>
      </div>

      {loading || !schedule ? (
        <p className="text-sm text-muted-foreground">{tCommon("loading")}</p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Doctor Profile & Duty Status */}
          <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{schedule.profile.full_name}</h2>
              <StatusBadge
                label={tStatus(schedule.profile.duty_status)}
                tone={dutyTone(schedule.profile.duty_status)}
              />
            </div>

            <div className="mt-3 flex flex-wrap gap-2">
              {(["on_duty", "on_call", "off_duty"] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => void handleDutyChange(st)}
                  className={`min-h-[40px] rounded-lg border px-3 text-xs font-semibold ${
                    schedule.profile.duty_status === st
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-background hover:bg-muted"
                  }`}
                >
                  {tStatus(st)}
                </button>
              ))}
            </div>

            <form onSubmit={handleSaveProfile} className="mt-5 grid gap-3 sm:grid-cols-2">
              <FormField id="docSpec" label={t("specialty")}>
                <input
                  id="docSpec"
                  value={specialty}
                  onChange={(e) => setSpecialty(e.target.value)}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="docDept" label={t("department")}>
                <input
                  id="docDept"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="docFee" label={t("fee")}>
                <input
                  id="docFee"
                  type="number"
                  step="0.01"
                  value={fee}
                  onChange={(e) => setFee(e.target.value)}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <FormField id="docSlotMin" label={t("slotMinutes")}>
                <input
                  id="docSlotMin"
                  type="number"
                  min={5}
                  max={120}
                  value={slotMinutes}
                  onChange={(e) => setSlotMinutes(Number(e.target.value))}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                />
              </FormField>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  className="min-h-[44px] rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground"
                >
                  {t("saveProfile")}
                </button>
              </div>
            </form>

            <div className="mt-5 border-t border-border pt-4">
              <p className="text-xs font-semibold uppercase text-muted-foreground">
                {t("coveringDoctors")}
              </p>
              {covering.length === 0 ? (
                <p className="mt-1 text-xs text-muted-foreground">{t("noCovering")}</p>
              ) : (
                <ul className="mt-2 space-y-1 text-sm">
                  {covering.map((c) => (
                    <li key={c.doctor_id} className="flex items-center justify-between">
                      <span>{c.full_name}</span>
                      <StatusBadge label={tStatus(c.duty_status)} tone={dutyTone(c.duty_status)} />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          {/* Weekly Rosters & Leaves */}
          <div className="space-y-6">
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-base font-semibold">{t("addRosterTitle")}</h2>
              <form onSubmit={handleAddRoster} className="mt-3 grid gap-3 sm:grid-cols-2">
                <FormField id="rosterDay" label={t("dayOfWeek")}>
                  <select
                    id="rosterDay"
                    value={dayOfWeek}
                    onChange={(e) => setDayOfWeek(Number(e.target.value))}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    {[0, 1, 2, 3, 4, 5, 6].map((d) => (
                      <option key={d} value={d}>
                        {t(`days.${d}`)}
                      </option>
                    ))}
                  </select>
                </FormField>
                <FormField id="rosterShift" label={t("shift")}>
                  <select
                    id="rosterShift"
                    value={shift}
                    onChange={(e) => setShift(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    <option value="morning">{t("shifts.morning")}</option>
                    <option value="evening">{t("shifts.evening")}</option>
                    <option value="night">{t("shifts.night")}</option>
                  </select>
                </FormField>
                <FormField id="rosterStart" label={t("startTime")}>
                  <input
                    id="rosterStart"
                    type="time"
                    value={startTime}
                    onChange={(e) => setStartTime(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
                <FormField id="rosterEnd" label={t("endTime")}>
                  <input
                    id="rosterEnd"
                    type="time"
                    value={endTime}
                    onChange={(e) => setEndTime(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
                <label className="flex items-center gap-2 text-sm sm:col-span-2">
                  <input
                    type="checkbox"
                    checked={isOnCall}
                    onChange={(e) => setIsOnCall(e.target.checked)}
                  />
                  <span>{t("onCall")}</span>
                </label>
                <div className="sm:col-span-2">
                  <button
                    type="submit"
                    className="min-h-[44px] rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground"
                  >
                    {t("addRosterBtn")}
                  </button>
                </div>
              </form>

              <h3 className="mt-4 text-xs font-semibold uppercase text-muted-foreground">
                {t("rostersList")}
              </h3>
              {schedule.rosters.length === 0 ? (
                <p className="mt-1 text-xs text-muted-foreground">{t("noRosters")}</p>
              ) : (
                <ul className="mt-2 space-y-1 text-xs">
                  {schedule.rosters.map((r) => (
                    <li key={r.id} className="rounded bg-muted/40 px-2.5 py-1.5">
                      {t(`days.${r.day_of_week}`)} · {t(`shifts.${r.shift}`)} ·{" "}
                      {r.start_time.slice(0, 5)}–{r.end_time.slice(0, 5)} ({r.assignment})
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-base font-semibold">{t("addLeaveTitle")}</h2>
              <form onSubmit={handleAddLeave} className="mt-3 grid gap-3 sm:grid-cols-2">
                <FormField id="leaveStart" label={t("leaveStart")}>
                  <input
                    id="leaveStart"
                    type="date"
                    value={leaveStart}
                    onChange={(e) => setLeaveStart(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
                <FormField id="leaveEnd" label={t("leaveEnd")}>
                  <input
                    id="leaveEnd"
                    type="date"
                    value={leaveEnd}
                    onChange={(e) => setLeaveEnd(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
                <FormField id="leaveReason" label={t("leaveReason")} className="sm:col-span-2" required>
                  <input
                    id="leaveReason"
                    required
                    value={leaveReason}
                    onChange={(e) => setLeaveReason(e.target.value)}
                    className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm"
                  />
                </FormField>
                <div className="sm:col-span-2">
                  <button
                    type="submit"
                    className="min-h-[44px] rounded-lg border border-border bg-secondary px-4 text-sm font-semibold"
                  >
                    {t("addLeaveBtn")}
                  </button>
                </div>
              </form>

              <h3 className="mt-4 text-xs font-semibold uppercase text-muted-foreground">
                {t("leavesList")}
              </h3>
              {schedule.leaves.length === 0 ? (
                <p className="mt-1 text-xs text-muted-foreground">{t("noLeaves")}</p>
              ) : (
                <ul className="mt-2 space-y-1 text-xs">
                  {schedule.leaves.map((lv) => (
                    <li key={lv.id} className="rounded bg-muted/40 px-2.5 py-1.5">
                      {lv.start_date} → {lv.end_date}: {lv.reason}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
