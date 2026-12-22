"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { DataTable, type ColumnDef } from "@/components/DataTable";
import { FormField } from "@/components/FormField";
import { Input, Textarea } from "@/components/Input";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { ReviewQueuePanel } from "@/features/clinical/ReviewQueuePanel";
import { ReportedUpdatesPanel } from "@/features/patients/ReportedUpdatesPanel";
import { PrescriptionBuilder } from "@/features/pharmacy/PrescriptionBuilder";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type QueueTokenRead = components["schemas"]["QueueTokenRead"];
type VisitSummaryResponse = components["schemas"]["VisitSummaryResponse"];
type StaffRead = components["schemas"]["StaffRead"];
type MedicineStockSummary = components["schemas"]["MedicineStockSummary"];
type BedRead = components["schemas"]["BedRead"];
type PrescriptionRead = components["schemas"]["PrescriptionRead"];

export function DoctorConsole() {
  const t = useTranslations("clinical");
  const tDoc = useTranslations("doctor");
  const tMod = useTranslations("modules.doctor");
  const tRec = useTranslations("reception");
  const tPharm = useTranslations("pharmacy");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const { user, hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canWriteClinical = hasPermission("clinical:write");
  const canWriteRx = hasPermission("prescriptions:write");
  const canReadRx = hasPermission("prescriptions:read");
  const canReadBeds = hasPermission("beds:read");

  const [doctors, setDoctors] = useState<StaffRead[]>([]);
  const [doctorId, setDoctorId] = useState("");
  const [dutyStatus, setDutyStatus] = useState("on_duty");
  const [queueItems, setQueueItems] = useState<QueueTokenRead[]>([]);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [summary, setSummary] = useState<VisitSummaryResponse | null>(null);
  const [visitPrescriptions, setVisitPrescriptions] = useState<PrescriptionRead[]>([]);

  // Action loading states
  const [callingNext, setCallingNext] = useState(false);
  const [togglingDuty, setTogglingDuty] = useState<string | null>(null);
  const [savingConsult, setSavingConsult] = useState(false);
  const [submittingReturn, setSubmittingReturn] = useState(false);
  const [submittingRefer, setSubmittingRefer] = useState(false);

  // Consultation form
  const [diagnosis, setDiagnosis] = useState("");
  const [clinicalNotes, setClinicalNotes] = useState("");
  const [rxNotes, setRxNotes] = useState("");
  const [labTests, setLabTests] = useState("");
  const [radStudies, setRadStudies] = useState("");
  const [admitRequested, setAdmitRequested] = useState(false);
  const [disposition, setDisposition] = useState<
    "completed" | "admit" | "follow_up" | "discharge"
  >("completed");
  const [followUpDate, setFollowUpDate] = useState("");

  // Return & referral controls
  const [returnTargetDoctorId, setReturnTargetDoctorId] = useState("");
  const [returnReason, setReturnReason] = useState("");
  const [referDoctorId, setReferDoctorId] = useState("");
  const [referUrgency, setReferUrgency] = useState<"routine" | "urgent" | "critical">(
    "routine"
  );
  const [referReason, setReferReason] = useState("");

  // Ward medication order state
  const [medicines, setMedicines] = useState<MedicineStockSummary[]>([]);
  const [beds, setBeds] = useState<BedRead[]>([]);
  const [wardMedId, setWardMedId] = useState("");
  const [wardDose, setWardDose] = useState("500mg");
  const [wardFreq, setWardFreq] = useState("BD");
  const [wardBedId, setWardBedId] = useState("");
  const [creatingWardOrder, setCreatingWardOrder] = useState(false);

  // Prescription substitute & revision state
  const [approvingItemId, setApprovingItemId] = useState<string | null>(null);
  const [reviseTarget, setReviseTarget] = useState<PrescriptionRead | null>(null);
  const [reviseMedName, setReviseMedName] = useState("");
  const [reviseMedId, setReviseMedId] = useState<string | null>(null);
  const [reviseGeneric, setReviseGeneric] = useState("");
  const [reviseDose, setReviseDose] = useState("");
  const [reviseDailyDoseMg, setReviseDailyDoseMg] = useState("");
  const [reviseFreq, setReviseFreq] = useState("");
  const [reviseDays, setReviseDays] = useState(5);
  const [reviseQty, setReviseQty] = useState(10);
  const [reviseReason, setReviseReason] = useState("");
  const [revisingRx, setRevisingRx] = useState(false);

  useEffect(() => {
    const init = async () => {
      const { data, error } = await apiClient.GET("/api/v1/staff", {
        params: { query: { role: "doctor" } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      if (data && data.length > 0) {
        setDoctors(data);
        const preferred =
          user?.staff_id && data.some((d) => d.id === user.staff_id)
            ? user.staff_id
            : data[0].id;
        setDoctorId(preferred);
      }
    };
    void init();
  }, [pushToast, tCommon, user?.staff_id]);

  useEffect(() => {
    if (!canWriteRx) return;
    const loadWardRefs = async () => {
      const stockRes = await apiClient.GET("/api/v1/inventory/stock");
      if (stockRes.error) {
        pushToast({
          title: extractApiError(stockRes.error, tCommon("errorGeneric")),
          variant: "error"
        });
      } else {
        const rows = stockRes.data ?? [];
        setMedicines(rows);
        if (rows.length > 0) {
          setWardMedId((prev) => prev || rows[0].medicine.id);
        }
      }
      if (canReadBeds) {
        const bedsRes = await apiClient.GET("/api/v1/beds");
        if (bedsRes.error) {
          pushToast({
            title: extractApiError(bedsRes.error, tCommon("errorGeneric")),
            variant: "error"
          });
        } else {
          setBeds(bedsRes.data ?? []);
        }
      }
    };
    void loadWardRefs();
  }, [canReadBeds, canWriteRx, pushToast, tCommon]);

  const loadQueueAndStatus = useCallback(
    async (docId: string) => {
      if (!docId) return;
      const [qRes, sRes] = await Promise.all([
        apiClient.GET("/api/v1/queue", { params: { query: { doctor: docId } } }),
        apiClient.GET("/api/v1/doctors/{doctor_id}/schedule", {
          params: { path: { doctor_id: docId } }
        })
      ]);
      if (qRes.error) {
        pushToast({
          title: extractApiError(qRes.error, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      if (sRes.error) {
        pushToast({
          title: extractApiError(sRes.error, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      const items = qRes.data?.items ?? [];
      setQueueItems(items);
      if (sRes.data) {
        setDutyStatus(sRes.data.profile.duty_status);
      }
      setSelectedVisitId((prev) =>
        prev && items.some((it) => it.visit_id === prev)
          ? prev
          : (items[0]?.visit_id ?? prev)
      );
    },
    [pushToast, tCommon]
  );

  const loadSummary = useCallback(
    async (visitId: string) => {
      if (!visitId) return;
      const { data, error } = await apiClient.GET("/api/v1/visits/{visit_id}/summary", {
        params: { path: { visit_id: visitId } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
      }
      setSummary(data ?? null);
    },
    [pushToast, tCommon]
  );

  const loadVisitPrescriptions = useCallback(
    async (visitId: string) => {
      if (!visitId || (!canReadRx && !canWriteRx)) {
        setVisitPrescriptions([]);
        return;
      }
      const { data, error } = await apiClient.GET("/api/v1/prescriptions", {
        params: { query: { visit_id: visitId } }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setVisitPrescriptions(data ?? []);
    },
    [canReadRx, canWriteRx, pushToast, tCommon]
  );

  useEffect(() => {
    if (doctorId) void loadQueueAndStatus(doctorId);
  }, [doctorId, loadQueueAndStatus]);

  useEffect(() => {
    if (selectedVisitId) {
      void loadSummary(selectedVisitId);
      void loadVisitPrescriptions(selectedVisitId);
    } else {
      setSummary(null);
      setVisitPrescriptions([]);
    }
  }, [selectedVisitId, loadSummary, loadVisitPrescriptions]);

  const { status: wsStatus } = useWebSocket("/ws/queue", {
    enabled: Boolean(doctorId),
    onMessage: () => {
      if (doctorId) void loadQueueAndStatus(doctorId);
    },
    onReconnect: () => {
      if (doctorId) void loadQueueAndStatus(doctorId);
    }
  });

  const handleCallNext = async () => {
    if (!doctorId || callingNext || !canWriteClinical) return;
    setCallingNext(true);
    const { data, error } = await apiClient.POST("/api/v1/doctors/{doctor_id}/next-patient", {
      params: { path: { doctor_id: doctorId } }
    });
    setCallingNext(false);
    if (error || !data) {
      pushToast({
        title: extractApiError(error, tRec("noQueue")),
        variant: "info"
      });
      return;
    }
    setSelectedVisitId(data.visit_id);
    pushToast({
      title: tRec("calledNextToast"),
      description: data.token_display,
      variant: "success"
    });
    await Promise.all([
      loadQueueAndStatus(doctorId),
      loadSummary(data.visit_id),
      loadVisitPrescriptions(data.visit_id)
    ]);
  };

  const handleToggleDuty = async (nextStatus: "on_duty" | "off_duty" | "on_call") => {
    if (!doctorId || togglingDuty || !canWriteClinical) return;
    setTogglingDuty(nextStatus);
    const { error } = await apiClient.PUT("/api/v1/doctors/{doctor_id}/duty-status", {
      params: { path: { doctor_id: doctorId } },
      body: { duty_status: nextStatus }
    });
    setTogglingDuty(null);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setDutyStatus(nextStatus);
  };

  const handleConsultSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId || savingConsult || !canWriteClinical) return;
    setSavingConsult(true);
    const splitList = (raw: string) =>
      raw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);

    const { error } = await apiClient.POST("/api/v1/consultations", {
      body: {
        visit_id: selectedVisitId,
        diagnosis: diagnosis.trim(),
        clinical_notes: clinicalNotes.trim() || null,
        orders: {
          prescription_notes: splitList(rxNotes),
          lab_tests: splitList(labTests),
          radiology_studies: splitList(radStudies),
          admission_requested: admitRequested
        },
        follow_up_date: followUpDate || null,
        disposition
      }
    });
    setSavingConsult(false);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: t("consultSaved"), variant: "success" });
    setDiagnosis("");
    setClinicalNotes("");
    setRxNotes("");
    setLabTests("");
    setRadStudies("");
    await Promise.all([loadSummary(selectedVisitId), loadQueueAndStatus(doctorId)]);
  };

  const selectedToken =
    queueItems.find((item) => item.visit_id === selectedVisitId) ?? null;

  const alternateDoctors = doctors.filter((d) => d.id !== doctorId);

  useEffect(() => {
    if (alternateDoctors.length > 0 && !referDoctorId) {
      setReferDoctorId(alternateDoctors[0].id);
    } else if (doctors.length > 0 && !referDoctorId) {
      setReferDoctorId(doctors[0].id);
    }
  }, [alternateDoctors, doctors, referDoctorId]);

  const handleReturnSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedToken || !returnReason.trim() || submittingReturn || !canWriteClinical) {
      return;
    }
    setSubmittingReturn(true);
    const targetDoc = doctors.find((d) => d.id === returnTargetDoctorId);
    const { error } = await apiClient.POST("/api/v1/queue/{token_id}/return", {
      params: { path: { token_id: selectedToken.id } },
      body: {
        reason: returnReason.trim(),
        target_doctor_id: returnTargetDoctorId || null,
        target_department: targetDoc?.department ?? null
      }
    });
    setSubmittingReturn(false);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: tDoc("returnSubmitted"), variant: "success" });
    setReturnReason("");
    setReturnTargetDoctorId("");
    setSelectedVisitId("");
    setSummary(null);
    await loadQueueAndStatus(doctorId);
  };

  const handleReferSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (
      !selectedVisitId ||
      !referDoctorId ||
      !referReason.trim() ||
      submittingRefer ||
      !canWriteClinical
    ) {
      return;
    }
    setSubmittingRefer(true);
    const targetDoc = doctors.find((d) => d.id === referDoctorId);
    const { error } = await apiClient.POST("/api/v1/visits/{visit_id}/refer", {
      params: { path: { visit_id: selectedVisitId } },
      body: {
        to_doctor_id: referDoctorId,
        to_department: targetDoc?.department ?? null,
        urgency: referUrgency,
        reason: referReason.trim()
      }
    });
    setSubmittingRefer(false);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: tDoc("referSubmitted"), variant: "success" });
    setReferReason("");
    setReferUrgency("routine");
    await Promise.all([loadQueueAndStatus(doctorId), loadSummary(selectedVisitId)]);
  };

  const handleCreateWardOrder = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId || !wardMedId || !canWriteRx || creatingWardOrder) return;
    setCreatingWardOrder(true);
    const { error } = await apiClient.POST("/api/v1/pharmacy/ward-orders", {
      body: {
        visit_id: selectedVisitId,
        bed_id: wardBedId.trim() || null,
        medicine_id: wardMedId,
        dose: wardDose.trim(),
        frequency: wardFreq.trim()
      }
    });
    setCreatingWardOrder(false);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: t("wardOrderCreated"), variant: "success" });
  };

  const handleApproveSubstitute = async (rxId: string, itemId: string) => {
    if (!canWriteRx || approvingItemId) return;
    setApprovingItemId(itemId);
    const { error } = await apiClient.POST(
      "/api/v1/prescriptions/{prescription_id}/items/{item_id}/approve-substitute",
      {
        params: { path: { prescription_id: rxId, item_id: itemId } }
      }
    );
    setApprovingItemId(null);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    pushToast({ title: tPharm("subApprovedToast"), variant: "success" });
    await loadVisitPrescriptions(selectedVisitId);
  };

  const openReviseModal = (rx: PrescriptionRead) => {
    const first = (rx.items ?? [])[0];
    setReviseTarget(rx);
    setReviseMedId(first?.medicine_id ?? null);
    setReviseMedName(first?.medicine_name ?? "");
    setReviseGeneric(first?.generic_name ?? "");
    setReviseDose(first?.dose ?? "500mg");
    setReviseDailyDoseMg(
      first?.daily_dose_mg !== null && first?.daily_dose_mg !== undefined
        ? String(first.daily_dose_mg)
        : ""
    );
    setReviseFreq(first?.frequency ?? "BD");
    setReviseDays(first?.duration_days ?? 5);
    setReviseQty(first?.quantity_prescribed ?? 10);
    setReviseReason(rx.notes ?? "");
  };

  const handleReviseRx = async (e: FormEvent) => {
    e.preventDefault();
    if (!reviseTarget || !canWriteRx || !reviseMedName.trim() || revisingRx) return;
    setRevisingRx(true);
    const parsedDailyDose = reviseDailyDoseMg.trim()
      ? Number(reviseDailyDoseMg)
      : null;
    const { error } = await apiClient.POST(
      "/api/v1/prescriptions/{prescription_id}/revise",
      {
        params: { path: { prescription_id: reviseTarget.id } },
        body: {
          notes: reviseReason.trim() || null,
          items: [
            {
              medicine_id: reviseMedId,
              medicine_name: reviseMedName.trim(),
              generic_name: reviseGeneric.trim() || null,
              dose: reviseDose.trim(),
              daily_dose_mg:
                parsedDailyDose !== null && !Number.isNaN(parsedDailyDose)
                  ? parsedDailyDose
                  : null,
              frequency: reviseFreq.trim(),
              duration_days: Number(reviseDays),
              quantity_prescribed: Number(reviseQty)
            }
          ]
        }
      }
    );
    setRevisingRx(false);
    if (error) {
      pushToast({
        title: extractApiError(error, tCommon("errorGeneric")),
        variant: "error"
      });
      return;
    }
    setReviseTarget(null);
    pushToast({ title: tPharm("rxRevisedToast"), variant: "success" });
    await loadVisitPrescriptions(selectedVisitId);
  };

  const cols: ColumnDef<QueueTokenRead>[] = [
    {
      key: "token",
      header: tRec("tokenNumber"),
      render: (r) => (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setSelectedVisitId(r.visit_id)}
          className="px-2 font-mono font-bold text-primary"
        >
          {r.token_display}
        </Button>
      )
    },
    {
      key: "urgency",
      header: tRec("urgencyLabel"),
      render: (r) => (
        <StatusBadge
          label={tStatus(r.urgency)}
          tone={
            (r.urgency === "critical"
              ? "danger"
              : r.urgency === "urgent"
                ? "warning"
                : "info") as StatusTone
          }
        />
      )
    },
    {
      key: "status",
      header: tCommon("actions"),
      render: (r) => <StatusBadge label={tStatus(r.status)} tone="success" />
    }
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {doctors.length > 1 && (
              <div className="min-w-[180px]">
                <Select
                  aria-label={tMod("title")}
                  value={doctorId}
                  onChange={(e) => setDoctorId(e.target.value)}
                >
                  {doctors.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name}
                    </option>
                  ))}
                </Select>
              </div>
            )}
            {(["on_duty", "on_call", "off_duty"] as const).map((st) => (
              <Button
                key={st}
                size="sm"
                variant={dutyStatus === st ? "primary" : "outline"}
                loading={togglingDuty === st}
                disabled={Boolean(togglingDuty) || !canWriteClinical}
                onClick={() => void handleToggleDuty(st)}
              >
                {tStatus(st)}
              </Button>
            ))}
          </div>
        }
      />

      <WsStatusBanner status={wsStatus} />

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-foreground">
              {t("liveQueue")}
            </h2>
            {canWriteClinical && (
              <Button
                size="sm"
                loading={callingNext}
                disabled={!doctorId}
                onClick={() => void handleCallNext()}
              >
                {t("callNextBtn")}
              </Button>
            )}
          </div>
          <DataTable rows={queueItems} columns={cols} rowKey={(r) => r.id} />

          {summary && (
            <div className="rounded-lg border border-border bg-card p-5 shadow-subtle">
              <h3 className="text-sm font-semibold text-foreground">
                {t("visitSummary")}
              </h3>
              <p className="mt-1 text-sm font-bold text-primary">
                {String(summary.patient.full_name ?? "")} (
                {String(summary.patient.patient_code ?? "")})
              </p>
              {(summary.vitals ?? []).length > 0 && (
                <div className="mt-3 rounded-lg bg-surface-subtle p-3 text-xs text-foreground">
                  {(() => {
                    const latest = summary.vitals![0];
                    return (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span>
                          BP {latest.bp_systolic}/{latest.bp_diastolic} · HR{" "}
                          {latest.pulse_bpm} · SpO2 {latest.spo2_pct}% ·{" "}
                          {latest.temperature_c}°C
                        </span>
                        {latest.is_critical && (
                          <StatusBadge label={tStatus("critical")} tone="danger" />
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}
            </div>
          )}
        </section>

        {canWriteClinical && (
          <form
            onSubmit={(e) => void handleConsultSubmit(e)}
            className="min-w-0 space-y-4 rounded-lg border border-border bg-card p-5 shadow-subtle"
          >
            <h2 className="text-base font-semibold text-foreground">
              {tMod("title")}
            </h2>
            <FormField id="consDiag" label={t("diagnosis")} required>
              <Input
                id="consDiag"
                required
                value={diagnosis}
                onChange={(e) => setDiagnosis(e.target.value)}
              />
            </FormField>
            <FormField id="consNotes" label={t("clinicalNotes")}>
              <Textarea
                id="consNotes"
                rows={3}
                value={clinicalNotes}
                onChange={(e) => setClinicalNotes(e.target.value)}
              />
            </FormField>
            <FormField id="consRx" label={t("rxOrders")}>
              <Input
                id="consRx"
                value={rxNotes}
                onChange={(e) => setRxNotes(e.target.value)}
              />
            </FormField>
            <FormField id="consLab" label={t("labOrders")}>
              <Input
                id="consLab"
                value={labTests}
                onChange={(e) => setLabTests(e.target.value)}
              />
            </FormField>
            <FormField id="consRad" label={t("radOrders")}>
              <Input
                id="consRad"
                value={radStudies}
                onChange={(e) => setRadStudies(e.target.value)}
              />
            </FormField>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField id="consDisp" label={t("disposition")} className="min-w-0">
                <Select
                  id="consDisp"
                  value={disposition}
                  onChange={(e) =>
                    setDisposition(e.target.value as typeof disposition)
                  }
                >
                  <option value="completed">completed</option>
                  <option value="follow_up">follow_up</option>
                  <option value="admit">admit</option>
                  <option value="discharge">discharge</option>
                </Select>
              </FormField>
              <FormField id="consFollow" label={t("followUpDate")} className="min-w-0">
                <Input
                  id="consFollow"
                  type="date"
                  value={followUpDate}
                  onChange={(e) => setFollowUpDate(e.target.value)}
                />
              </FormField>
            </div>
            <label className="flex min-h-[44px] cursor-pointer items-center gap-2 text-xs text-foreground">
              <input
                type="checkbox"
                checked={admitRequested}
                onChange={(e) => setAdmitRequested(e.target.checked)}
                className="h-4 w-4 rounded border-input text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              />
              <span>{t("admitRequest")}</span>
            </label>
            <Button
              type="submit"
              fullWidth
              loading={savingConsult}
              disabled={!selectedVisitId}
            >
              {t("saveConsult")}
            </Button>
          </form>
        )}
      </div>

      {selectedVisitId && canWriteClinical && (
        <div className="grid gap-6 lg:grid-cols-2">
          <form
            onSubmit={(e) => void handleReturnSubmit(e)}
            className="min-w-0 space-y-3 rounded-lg border border-status-warning-border bg-card p-5 shadow-subtle"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-foreground">
                {tDoc("returnTitle")}
              </h3>
              {selectedToken && (
                <StatusBadge label={selectedToken.token_display} tone="warning" />
              )}
            </div>
            <FormField id="ret-doc" label={tDoc("returnTargetDoctorLabel")}>
              <Select
                id="ret-doc"
                value={returnTargetDoctorId}
                onChange={(e) => setReturnTargetDoctorId(e.target.value)}
              >
                <option value="">{tDoc("returnAutoAssign")}</option>
                {alternateDoctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} ({d.department})
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField id="ret-reason" label={tDoc("returnReasonLabel")} required>
              <Textarea
                id="ret-reason"
                rows={2}
                required
                value={returnReason}
                onChange={(e) => setReturnReason(e.target.value)}
              />
            </FormField>
            <Button
              type="submit"
              variant="warning"
              fullWidth
              loading={submittingReturn}
              disabled={!selectedToken || !returnReason.trim()}
            >
              {tDoc("returnBtn")}
            </Button>
          </form>

          <form
            onSubmit={(e) => void handleReferSubmit(e)}
            className="min-w-0 space-y-3 rounded-lg border border-border bg-card p-5 shadow-subtle"
          >
            <h3 className="text-sm font-semibold text-foreground">
              {tDoc("referTitle")}
            </h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField
                id="ref-doc"
                label={tDoc("referToDoctorLabel")}
                required
                className="min-w-0"
              >
                <Select
                  id="ref-doc"
                  value={referDoctorId}
                  onChange={(e) => setReferDoctorId(e.target.value)}
                >
                  {(alternateDoctors.length > 0 ? alternateDoctors : doctors).map(
                    (d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.department})
                      </option>
                    )
                  )}
                </Select>
              </FormField>
              <FormField
                id="ref-urg"
                label={tDoc("referUrgencyLabel")}
                className="min-w-0"
              >
                <Select
                  id="ref-urg"
                  value={referUrgency}
                  onChange={(e) =>
                    setReferUrgency(
                      e.target.value as "routine" | "urgent" | "critical"
                    )
                  }
                >
                  <option value="routine">{tStatus("routine")}</option>
                  <option value="urgent">{tStatus("urgent")}</option>
                  <option value="critical">{tStatus("critical")}</option>
                </Select>
              </FormField>
            </div>
            <FormField id="ref-reason" label={tDoc("referReasonLabel")} required>
              <Textarea
                id="ref-reason"
                rows={2}
                required
                value={referReason}
                onChange={(e) => setReferReason(e.target.value)}
              />
            </FormField>
            <Button
              type="submit"
              variant="secondary"
              fullWidth
              loading={submittingRefer}
              disabled={!referDoctorId || !referReason.trim()}
            >
              {tDoc("referBtn")}
            </Button>
          </form>
        </div>
      )}

      {selectedVisitId && canWriteRx && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="min-w-0">
            <PrescriptionBuilder
              visitId={selectedVisitId}
              onPrescriptionChange={() => {
                void loadVisitPrescriptions(selectedVisitId);
              }}
            />
          </div>

          <form
            onSubmit={(e) => void handleCreateWardOrder(e)}
            className="min-w-0 space-y-3 rounded-lg border border-border bg-card p-5 shadow-subtle"
          >
            <h3 className="text-base font-semibold text-foreground">
              {t("wardOrderTitle")}
            </h3>
            <FormField id="wardMed" label={t("wardOrderMedicine")} required>
              <Select
                id="wardMed"
                value={wardMedId}
                onChange={(e) => setWardMedId(e.target.value)}
              >
                {medicines.map((m) => (
                  <option key={m.medicine.id} value={m.medicine.id}>
                    {m.medicine.name} ({m.medicine.code})
                  </option>
                ))}
              </Select>
            </FormField>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField
                id="wardDose"
                label={t("wardOrderDose")}
                required
                className="min-w-0"
              >
                <Input
                  id="wardDose"
                  required
                  value={wardDose}
                  onChange={(e) => setWardDose(e.target.value)}
                />
              </FormField>
              <FormField
                id="wardFreq"
                label={t("wardOrderFreq")}
                required
                className="min-w-0"
              >
                <Input
                  id="wardFreq"
                  required
                  value={wardFreq}
                  onChange={(e) => setWardFreq(e.target.value)}
                />
              </FormField>
            </div>
            <FormField id="wardBed" label={t("wardOrderBed")}>
              {beds.length > 0 ? (
                <Select
                  id="wardBed"
                  value={wardBedId}
                  onChange={(e) => setWardBedId(e.target.value)}
                >
                  <option value="">—</option>
                  {beds.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.bed_code} ({b.ward_name})
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  id="wardBed"
                  value={wardBedId}
                  onChange={(e) => setWardBedId(e.target.value)}
                />
              )}
            </FormField>
            <Button
              type="submit"
              fullWidth
              loading={creatingWardOrder}
              disabled={!wardMedId || !wardDose.trim() || !wardFreq.trim()}
            >
              {t("wardOrderBtn")}
            </Button>
          </form>
        </div>
      )}

      {selectedVisitId && visitPrescriptions.length > 0 && (
        <section className="space-y-3 rounded-lg border border-border bg-card p-5 shadow-subtle">
          <h3 className="text-base font-semibold text-foreground">
            {tPharm("rxBuilderTitle")}
          </h3>
          <div className="space-y-3">
            {visitPrescriptions.map((rx) => (
              <div
                key={rx.id}
                className="rounded-lg border border-border bg-surface-subtle p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-primary">
                      {rx.prescription_code} (v{rx.version})
                    </span>
                    <StatusBadge label={tStatus(rx.status)} tone="info" />
                    {rx.safety_override_by && (
                      <StatusBadge label={tPharm("overriddenBadge")} tone="warning" />
                    )}
                  </div>
                  {rx.status !== "superseded" && canWriteRx && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => openReviseModal(rx)}
                    >
                      {tPharm("reviseRxBtn")}
                    </Button>
                  )}
                </div>
                <ul className="mt-2 space-y-1.5">
                  {(rx.items ?? []).map((it) => (
                    <li
                      key={it.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-2.5 py-2"
                    >
                      <span>
                        {it.medicine_name} · {it.dose} · {it.frequency} (
                        {it.quantity_dispensed}/{it.quantity_prescribed})
                      </span>
                      {it.substitute_proposed && !it.substitute_approved_by && canWriteRx && (
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge label={it.substitute_proposed} tone="warning" />
                          <Button
                            size="sm"
                            variant="warning"
                            loading={approvingItemId === it.id}
                            disabled={Boolean(approvingItemId)}
                            onClick={() => void handleApproveSubstitute(rx.id, it.id)}
                          >
                            {tPharm("approveSubBtn")}
                          </Button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      <Modal
        open={Boolean(reviseTarget)}
        onClose={() => setReviseTarget(null)}
        title={tPharm("reviseRxBtn")}
      >
        <form onSubmit={(e) => void handleReviseRx(e)} className="grid gap-3 sm:grid-cols-2">
          <FormField
            id="docRevMed"
            label={tPharm("medName")}
            required
            className="sm:col-span-2"
          >
            <Input
              id="docRevMed"
              required
              value={reviseMedName}
              onChange={(e) => {
                setReviseMedName(e.target.value);
                setReviseMedId(null);
              }}
            />
          </FormField>
          <FormField id="docRevGen" label={tPharm("genericNameLabel")}>
            <Input
              id="docRevGen"
              value={reviseGeneric}
              onChange={(e) => setReviseGeneric(e.target.value)}
            />
          </FormField>
          <FormField id="docRevDailyDose" label={tPharm("dailyDoseMgLabel")}>
            <Input
              id="docRevDailyDose"
              type="number"
              min={0}
              step="any"
              value={reviseDailyDoseMg}
              onChange={(e) => setReviseDailyDoseMg(e.target.value)}
            />
          </FormField>
          <FormField id="docRevDose" label={tPharm("dose")} required>
            <Input
              id="docRevDose"
              required
              value={reviseDose}
              onChange={(e) => setReviseDose(e.target.value)}
            />
          </FormField>
          <FormField id="docRevFreq" label={tPharm("frequency")} required>
            <Input
              id="docRevFreq"
              required
              value={reviseFreq}
              onChange={(e) => setReviseFreq(e.target.value)}
            />
          </FormField>
          <FormField id="docRevDays" label={tPharm("days")}>
            <Input
              id="docRevDays"
              type="number"
              min={1}
              value={reviseDays}
              onChange={(e) => setReviseDays(Number(e.target.value))}
            />
          </FormField>
          <FormField id="docRevQty" label={tPharm("quantity")}>
            <Input
              id="docRevQty"
              type="number"
              min={1}
              value={reviseQty}
              onChange={(e) => setReviseQty(Number(e.target.value))}
            />
          </FormField>
          <FormField
            id="docRevReason"
            label={tPharm("reviseRxReason")}
            className="sm:col-span-2"
          >
            <Input
              id="docRevReason"
              value={reviseReason}
              onChange={(e) => setReviseReason(e.target.value)}
            />
          </FormField>
          <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
            <Button variant="outline" onClick={() => setReviseTarget(null)}>
              {tCommon("cancel")}
            </Button>
            <Button
              type="submit"
              loading={revisingRx}
              disabled={!reviseMedName.trim()}
            >
              {tCommon("save")}
            </Button>
          </div>
        </form>
      </Modal>

      <ReportedUpdatesPanel
        canDecide={canWriteClinical}
        onDecided={() => {
          if (selectedVisitId) void loadSummary(selectedVisitId);
        }}
      />

      <ReviewQueuePanel doctorId={doctorId} />
    </div>
  );
}
